"""P2B2 integration: verified request facts and new-claim-only capability gate."""
import json
import zipfile
import pytest
from app import cp07_conversation_integration as c,cp07_native_output as n,gpt_gateway_link as link
from app import cp07_studio_candidate as owner
from app.cp07_unified_router import RouteError,digest
from app.cp07_smart_duration import policy
from test_cp07_native_output import Client,prompt

CAPS={'conversation_protocol':c.VERSION,'conversation_max_turns':3}
POLICY={'protocol':c.VERSION,'facts':{'language':'vi-VN','aspect':'9:16'},'max_turns':3}

def test_duration_is_not_implicitly_fixed():
    project={'target_sec':30,'language':'vi-VN','aspect':'9:16','style':'Cinema'}
    assert c.facts_from(project,{'smart_duration_policy':policy(30)})=={'language':'vi-VN','aspect':'9:16','style':'Cinema'}
    assert c.facts_from(project,{'smart_duration_policy':policy(30,'FIXED',tolerance_seconds=0)})['target_sec']==30

def test_capability_and_request_identity():
    ident,req=n.make_request('P','T','SCREENPLAY',{},'schema')
    assert c.decorate(req,ident,None,{})==req
    with pytest.raises(RouteError,match='CAPABILITY'):c.decorate(req,ident,POLICY,{})
    out=c.decorate(req,ident,POLICY,CAPS)
    assert out['id']!=req['id'] and out['output_contract']==req['output_contract']
    assert out['prompt'].count(req['output_contract']['marker'])==1
    assert out['conversation_policy']==POLICY

def test_verified_request(tmp_path,monkeypatch):
    rid='REQ_123';folder=tmp_path/'hf16'/'P'/'prepared_screenplay_pilot'/rid
    folder.mkdir(parents=True);p=folder/'REQUEST.zip'
    project={'id':'P','revision':0,'language':'vi-VN','target_sec':30}
    identity={'project_id':'P','request_id':rid,'base_revision':0}
    with zipfile.ZipFile(p,'w') as z:
        z.writestr('context/project.json',json.dumps(project))
        z.writestr('task.json',json.dumps({'smart_duration_policy':policy(30)}))
    own={'conversation_version':c.VERSION}
    rec=dict(identity,state='CP07_PENDING',request_path=str(p),request_sha256=link.sha(p.read_bytes()))
    marker=tmp_path/'owner.json';marker.touch()
    monkeypatch.setattr(owner,'owner_path',lambda *_:marker)
    monkeypatch.setattr(owner,'read_owner',lambda *_:own)
    monkeypatch.setattr(owner,'verified_checkpoint',lambda *_:(own,rec))
    monkeypatch.setattr(link,'inspect',lambda *_:identity)
    ctx={'request_identity':identity}
    assert c.verified_policy(tmp_path,'P','SCREENPLAY',ctx)['facts']=={'language':'vi-VN'}
    assert c.verified_policy(tmp_path,'P','SCREENPLAY',{}) is None
    assert c.verified_policy(tmp_path,'P','SCENE_CONSULTATION',{'project':ctx})['facts']=={'language':'vi-VN'}
    assert c.verified_policy(tmp_path,'P','SCENE_CONSULTATION',{'project':{'request_identity':dict(identity,project_id='OTHER')}}) is None
    rec['terminal_refusal']={'job_id':'old'}
    assert c.verified_policy(tmp_path,'P','SCREENPLAY',ctx) is None
    rec.pop('terminal_refusal')
    p.write_bytes(b'changed')
    with pytest.raises(RouteError,match='HASH'):c.verified_policy(tmp_path,'P','SCREENPLAY',ctx)

def entry(req):
    ident={'prior_marker':req['output_contract']['marker'],'turn':2,'question_id':'q1','question_sha256':'a'*64,'fields':['language'],'facts_sha256':digest({'language':'vi-VN'})}
    return dict(ident,marker='HF16_NATIVE_'+digest(ident)[:32],reply_sha256='b'*64)

def test_turn_validation():
    ident,req=n.make_request('P','T','SCREENPLAY',{},'schema')
    req=c.decorate(req,ident,POLICY,CAPS);t=entry(req)
    assert c.turn_summary(req,{'conversation_turns':[t]})==[t]
    with pytest.raises(RouteError):c.turn_summary(req,{'conversation_turns':[dict(t,facts_sha256='c'*64)]})
    with pytest.raises(RouteError):c.turn_summary(req,{'conversation_turns':[t,t]})
    with pytest.raises(RouteError):c.turn_summary({}, {'conversation_turns':[t]})

class PilotClient(Client):
    def _request(self,method,path,**kw):
        r=super()._request(method,path,**kw)
        if path.endswith('capabilities'):return dict(r,**CAPS)
        if method=='GET' and self.req and 'conversation_policy' in self.req:r['conversation_turns']=[entry(self.req)]
        return r

def test_adapter_new_claim_only(tmp_path,monkeypatch):
    monkeypatch.setattr(c,'verified_policy',lambda *_:POLICY)
    client=PilotClient();a=n.NativeMuseJSON(client,tmp_path,'P')
    assert a.run('T','SCREENPLAY',{},'schema')=={'ok':True}
    status=link.load(a.root/'T'/'status.json')
    assert len(status['conversation_turns'])==1
    monkeypatch.setattr(c,'verified_policy',lambda *_:pytest.fail('existing claim must not change'))
    assert a.run('T','SCREENPLAY',{},'schema')=={'ok':True}
    assert sum(m=='POST' for m,p in client.calls)==1

def test_old_gateway_blocks_opt_in_before_claim(tmp_path,monkeypatch):
    monkeypatch.setattr(c,'verified_policy',lambda *_:POLICY)
    client=Client();a=n.NativeMuseJSON(client,tmp_path,'P')
    with pytest.raises(RouteError,match='CAPABILITY'):a.run('T','SCREENPLAY',{},'schema')
    assert not (a.root/'T'/'request.json').exists()
    assert not any(m=='POST' for m,p in client.calls)


def test_exact_capability_requires_all_fields():
    caps=dict(CAPS,conversation_exact_questions_v2=True,conversation_review_receipt_v1=True)
    assert c.supports_exact_conversation(caps)
    for key in caps:
        invalid=dict(caps);invalid.pop(key)
        assert not c.supports_exact_conversation(invalid)
    assert not c.supports_exact_conversation(dict(caps,conversation_max_turns=2))
    assert not c.supports_exact_conversation(dict(caps,conversation_exact_questions_v2=1))
    assert not c.supports_exact_conversation(None)


def test_exact_reply_hash_binds_facts_and_wire_template():
    ident,req=n.make_request('P','T','SCREENPLAY',{},'schema')
    policy=dict(POLICY,question_mode=c.EXACT_MODE)
    req=c.decorate(req,ident,policy,dict(CAPS,conversation_exact_questions_v2=True,conversation_review_receipt_v1=True))
    t=entry(req)
    t['reply_sha256']=c.expected_reply_sha256(req,t)
    assert c.turn_summary(req,{'conversation_turns':[t]})==[t]
    with pytest.raises(RouteError,match='REPLY_HASH'):
        c.turn_summary(req,{'conversation_turns':[dict(t,reply_sha256='b'*64)]})


def test_exact_second_fact_turn_and_limit():
    ident,req=n.make_request('P','T','SCREENPLAY',{},'schema')
    p=dict(POLICY,question_mode=c.EXACT_MODE)
    req=c.decorate(req,ident,p,dict(CAPS,conversation_exact_questions_v2=True,conversation_review_receipt_v1=True))
    first=entry(req)
    first['reply_sha256']=c.expected_reply_sha256(req,first)
    second={'prior_marker':req['output_contract']['marker'],'turn':3,'question_id':'q2',
            'question_sha256':'e'*64,'fields':['aspect'],'facts_sha256':digest({'aspect':'9:16'})}
    second['marker']='HF16_NATIVE_'+digest(second)[:32]
    second['reply_sha256']=c.expected_reply_sha256(req,second)
    assert c.turn_summary(req,{'conversation_turns':[first,second]})==[first,second]
    with pytest.raises(RouteError):c.turn_summary(req,{'conversation_turns':[first,second,second]})
    with pytest.raises(RouteError):c.turn_summary(req,{'conversation_turns':[second]})
