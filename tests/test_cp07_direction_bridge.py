"""Real direction journal/validator with injected offline unified endpoints."""
import pytest
from app import hf16_direction as d, gpt_gateway_link as link
from app.cp07_direction_bridge import DirectionEndpointRouter
from app.cp07_unified_router import TextEndpoint, RouteError
from app.cp07_legacy_receipts import route_path
from app.hf16_ai_router import Router, MuseRefused
from test_hf16_direction import context,plan,FakeGPT

def bridge(home,calls,mode='MUSE ONLY',pass_at=0,fail=None):
    provider='GPT' if mode=='GPT + MUSE' else 'MUSE'
    def invoke(task,payload,instruction):
        calls.append((task,payload,instruction))
        if fail:raise fail
        return plan(payload['direction_input']) if payload['attempt']==pass_at else {'bad':True}
    return DirectionEndpointRouter(home,'P',{provider:TextEndpoint(provider,'TEST_1','test',lambda:True,invoke)},mode=mode)

def test_real_journal_and_five_repairs(tmp_path):
    calls=[];c=context()
    b=bridge(tmp_path,calls,pass_at=5)
    j=d.DirectionJournal(tmp_path)
    obj,prompt=j.run(c,b)
    assert obj==plan(c) and prompt and len(calls)==6
    assert calls[0][0]=='SHOT_DIRECTION' and calls[-1][0]=='DIRECTION_FIX'
    assert calls[-1][1]['attempt']==5 and calls[-1][1]['findings']
    assert all(x[1]['direction_input']['locked_dialogue']==c['locked_dialogue'] for x in calls)
    assert [x['state'] for x in j.rows(c['input_sha256'])]==['REJECTED']*5+['PASS']
    assert j.run(c,bridge(tmp_path,calls,pass_at=5))[0]==obj
    assert len(calls)==6

def test_unknown_no_resend_or_legacy_switch(tmp_path):
    calls=[];c=context();j=d.DirectionJournal(tmp_path)
    with pytest.raises(TimeoutError):
        j.run(c,bridge(tmp_path,calls,fail=TimeoutError()))
    assert j.rows(c['input_sha256'])[0]['state']=='REQUESTED'
    with pytest.raises(RouteError,match='NO_RESEND'):
        j.run(c,bridge(tmp_path,calls))
    legacy=FakeGPT(0)
    with pytest.raises(RouteError,match='NO_LEGACY_SEND'):
        j.run(c,legacy)
    assert len(calls)==1 and legacy.calls==[]

def test_mode_cannot_change_on_resume(tmp_path):
    c=context();calls=[];j=d.DirectionJournal(tmp_path)
    with pytest.raises(TimeoutError):
        j.run(c,bridge(tmp_path,calls,mode='GPT + MUSE',fail=TimeoutError()))
    with pytest.raises(RouteError,match='POLICY_CHANGED'):
        j.run(c,bridge(tmp_path,calls))
    assert len(calls)==1

def test_legacy_requested_not_taken_over(tmp_path):
    j=d.DirectionJournal(tmp_path);c=context();g=FakeGPT(interrupt_at=0);calls=[]
    with pytest.raises(RuntimeError):
        j.run(c,g)
    with pytest.raises(RouteError,match='LEGACY_DIRECTION_HISTORY'):
        j.run(c,bridge(tmp_path,calls))
    assert calls==[] and len(g.calls)==1

def test_shared_legacy_route_lock_and_owner(tmp_path):
    calls=[];c=context();j=d.DirectionJournal(tmp_path)
    j.run(c,bridge(tmp_path,calls))
    task,payload,instruction=calls[0]
    old=route_path(tmp_path,'P',task,payload,instruction)
    class Fake:
        pid='P'
        folder=old.parent
        def run(self,*args):raise AssertionError('duplicate send')
    with pytest.raises(ValueError,match='UNIFIED_DIRECTION_OWNER'):
        Router(Fake(),Fake(),'GPT + MUSE').run(task,payload,instruction)
    assert len(calls)==1

def test_owner_without_receipt_never_resends(tmp_path):
    calls=[];c=context();j=d.DirectionJournal(tmp_path)
    b=bridge(tmp_path,calls,fail=TimeoutError())
    with pytest.raises(TimeoutError):
        j.run(c,b)
    (b.core.root/('DIR_'+c['input_sha256']+'_0.json')).unlink()
    with pytest.raises(RouteError,match='CLAIM_INCOMPLETE'):
        j.run(c,bridge(tmp_path,calls))
    assert len(calls)==1

def test_refusal_journal_terminal(tmp_path):
    calls=[];c=context();j=d.DirectionJournal(tmp_path)
    with pytest.raises(MuseRefused):
        j.run(c,bridge(tmp_path,calls,fail=MuseRefused('a'*64,'declined')))
    assert j.rows(c['input_sha256'])[0]['state']=='REFUSED'
    with pytest.raises(ValueError,match='MUSE_REFUSED'):
        j.run(c,bridge(tmp_path,calls))
    assert len(calls)==1

def test_exact_input_hash_required(tmp_path):
    calls=[];c=context();c['locked_dialogue'][0]['text']='changed'
    with pytest.raises(RouteError,match='INPUT_HASH_MISMATCH'):
        d.DirectionJournal(tmp_path).run(c,bridge(tmp_path,calls))
    assert calls==[]

def test_old_route_pending_blocks_fresh_attempt(tmp_path):
    c=context();calls=[];j=d.DirectionJournal(tmp_path)
    payload={'direction_input':c,'attempt':0,'max_corrections':5}
    instruction=d.INSTRUCTION+'\n'+d.continuity.INSTRUCTION
    p=route_path(tmp_path,'P','SHOT_DIRECTION',payload,instruction)
    link.save(p,{'provider':'GPT','state':'GPT_PENDING'})
    with pytest.raises(RouteError,match='LEGACY_DIRECTION_PENDING'):
        j.run(c,bridge(tmp_path,calls))
    assert calls==[]
