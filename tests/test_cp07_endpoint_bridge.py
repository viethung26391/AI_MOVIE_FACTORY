"""Offline adapter bridge contract, policy isolation and media rejection."""
import pytest
from fixture_legacy_direct import legacy_fake_direct
from app.cp07_endpoint_bridge import gateway_endpoint, direct_endpoint
from app.cp07_unified_router import UnifiedTextRouter, RouteError, plan_route
from app.ai_provider_adapters import ClaudeTextAdapter, GeminiTextAdapter, AdapterError

@pytest.mark.parametrize('provider', ['GPT','MUSE'])
def test_gateway_exact_payload(tmp_path, provider):
    calls=[]
    class Fake:
        model='test-model'
        def run(self,*args):
            calls.append(args)
            return {'ok':True}
    e=gateway_endpoint(provider,'test_01',Fake(),ready=lambda:True)
    r=UnifiedTextRouter(tmp_path,'P',{provider:e})
    ctx={'idea':'Phim Việt','locked_dialogue':['Xin chào']}
    instruction='Preserve locked dialogue exactly.'
    mode='GPT + MUSE' if provider=='GPT' else 'MUSE ONLY'
    assert r.run('R1','SHOT_DIRECTION',ctx,instruction,mode=mode)=={'ok':True}
    assert calls==[('SHOT_DIRECTION',ctx,instruction)]

@pytest.mark.parametrize('cls,mode', [(ClaudeTextAdapter,'CLAUDE + MUSE'),(GeminiTextAdapter,'GEMINI + MUSE')])
def test_direct_complete_instruction_and_context(tmp_path,cls,mode):
    calls=[]
    a=cls(tmp_path,'P',policy=mode,transport=lambda *x:calls.append(x) or {'ok':True})
    e=direct_endpoint(a,'test_01',ready=lambda:True)
    r=UnifiedTextRouter(tmp_path,'P',{a.provider:e})
    ctx={'idea':'Phim Việt','dialogue':['Xin chào']}
    assert r.run('R1','SCREENPLAY',ctx,'Exact instruction',mode=mode)=={'ok':True}
    assert calls==[('SCREENPLAY',{'instruction':'Exact instruction','context':ctx},a.model)]
    assert len(a.ledger.records())==1
    assert r.run('R1','SCREENPLAY',ctx,'Exact instruction',mode=mode)=={'ok':True}
    assert len(calls)==1

def test_adapter_policy_mismatch_pre_send(tmp_path):
    calls=[]
    a=ClaudeTextAdapter(tmp_path,'P',policy='CLAUDE + MUSE',transport=lambda *x:calls.append(x) or {})
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':direct_endpoint(a,'C1',ready=lambda:True)})
    with pytest.raises(RouteError,match='ENDPOINT_POLICY_MISMATCH'):
        r.run('R1','SCREENPLAY',{},'JSON',mode='FULL MULTI-AI',priority=['CLAUDE','GPT','GEMINI','MUSE'])
    assert calls==[] and a.ledger.records()==[]

def test_explicit_policy_required(tmp_path):
    a=ClaudeTextAdapter(tmp_path,'P')
    with pytest.raises(RouteError,match='EXPLICIT_PRODUCTION_POLICY_REQUIRED'):
        direct_endpoint(a,'C1',ready=lambda:True)

def test_disabled_direct_endpoint_pre_send(tmp_path):
    a=ClaudeTextAdapter(tmp_path,'P',policy='CLAUDE + MUSE')
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':direct_endpoint(a,'C1',ready=lambda:True)})
    with pytest.raises(RouteError,match='NO_READY_PROVIDER'):
        r.run('R1','SCREENPLAY',{},'JSON',mode='CLAUDE + MUSE')
    assert a.ledger.records()==[]

@pytest.mark.parametrize('context',[{'nested':({'inlineData':{'data':'abc'}},)}, {'x':'data:image/png;base64,abc'}, {'x':b'a'}, {'x':{'fileUri':'https://example.invalid/a'}}, {'x':{'attachments':[]}}])
def test_gemini_known_media_input_rejected(tmp_path,context):
    calls=[]
    a=GeminiTextAdapter(tmp_path,'P',policy='GEMINI + MUSE',transport=lambda *x:calls.append(x) or {})
    with pytest.raises(AdapterError,match='TEXT ONLY'):
        a.generate_json('SCREENPLAY',context)
    assert calls==[] and a.ledger.records()==[]

@pytest.mark.parametrize('task',['FACT_REPAIR','MUSIC_SPOTTING','MIX_GAIN'])
def test_existing_text_task_plans(task):
    assert plan_route('GEMINI + MUSE',task)['kind']=='TEXT'
    assert plan_route('GEMINI + MUSE',task)['order']==['GEMINI','MUSE']

@pytest.mark.parametrize('task',['MEDIA_QC','FINAL_EDL','VIDEO_GENERATION'])
def test_media_stays_muse(task):
    assert plan_route('GEMINI + MUSE',task)['order']==['MUSE']
