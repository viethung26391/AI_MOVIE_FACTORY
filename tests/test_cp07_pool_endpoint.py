"""Actual unified router, HTTP adapter, exchange ledger and SQLite pool, fake HTTP."""
import json
from pathlib import Path
import pytest
from fixture_legacy_direct import legacy_fake_direct
import requests
from app.cp07_pool_endpoint import PoolEndpoint,actual_usage
from app.cp07_api_pool import DirectApiPool
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint,RouteError
from app.ai_provider_adapters import ClaudeHttpTransport,GeminiHttpTransport,AdapterError
from app.ai_exchange_ledger import Ledger
from app import gpt_gateway_link as link
from test_cp07_api_pool import cfg,pool
from test_cp07_api_failover import Response,claude,gemini

class HTTP:
    def __init__(self,response,calls,cid):self.response=response;self.calls=calls;self.cid=cid
    def post(self,url,**kw):
        self.calls.append((self.cid,kw['json']))
        if isinstance(self.response,Exception):raise self.response
        return self.response

def success(provider='CLAUDE',usage=True):
    if provider=='CLAUDE':
        body={'content':[{'type':'text','text':'{"ok":true,"_usage":{"input_tokens":0,"output_tokens":0}}'}],'stop_reason':'end_turn'}
        if usage:body['usage']={'input_tokens':12,'output_tokens':3}
    else:
        body={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'{"ok":true}'}]}}]}
        if usage:body['usageMetadata']={'totalTokenCount':15}
    r=Response(200,body);r.ok=True;return r

def build(home,responses,*,config=None,provider='CLAUDE',policy=None,usage=True,ready=True):
    p=pool(home,config) if ready else DirectApiPool(home,config or cfg(),clock=lambda:100000)
    mode=policy or {'mode':provider+' + MUSE'}
    calls=[];ts={}
    for cid,c in p.config['connections'].items():
        if c['provider']!=provider or not c['enabled']:continue
        s=HTTP(responses.get(cid,success(provider,usage)),calls,cid)
        ts[cid]=(ClaudeHttpTransport('fixture-secret-'+cid,session=s,max_tokens=100) if provider=='CLAUDE'
                 else GeminiHttpTransport('fixture-secret-'+cid,session=s,max_output_tokens=100))
    ep=PoolEndpoint(home,'P',p,provider,'model-'+provider,mode,ts)
    return p,ep,calls

def run(home,ep,other=None,idea='test'):
    endpoints={ep.provider:ep.endpoint()}
    if other is not None:endpoints['MUSE']=other
    return UnifiedTextRouter(home,'P',endpoints).run('T1','SCREENPLAY',{'idea':idea},'Write JSON',mode=ep.policy['mode'],
               enabled_providers=ep.policy['enabled_providers'],priority=ep.policy['priority'])

def records(home):return Ledger(home,'P').records()

def test_same_task_auto_auth_switch_and_cached_result(tmp_path):
    p,ep,calls=build(tmp_path,{'K1':claude(401,'authentication_error')})
    out=run(tmp_path,ep)
    assert out['ok'] and [x[0] for x in calls]==['K1','K2']
    assert calls[0][1]==calls[1][1]
    rows=records(tmp_path)
    assert len(rows)==2 and {r['request_id'] for r in rows}=={'T1'}
    assert {r['request']['connection_id'] for r in rows}=={'K1','K2'}
    assert len({r['request']['pool_attempt_id'] for r in rows})==2
    assert {r['state'] for r in rows}=={'FAILED','RECEIVED'}
    failed=next(r for r in rows if r['state']=='FAILED')
    assert failed['rejection']['code']=='AUTH_REJECTED'
    assert 'fixture-secret' not in str(rows) and 'PRIVATE ERROR' not in str(rows)
    assert p.snapshot()['connections']['K2']['usage']['tpm']==15
    assert run(tmp_path,ep)==out and len(calls)==2
    with pytest.raises(RouteError,match='PAYLOAD_MISMATCH'):run(tmp_path,ep,idea='changed')

def test_group_quota_auto_skips_sibling(tmp_path):
    p,ep,calls=build(tmp_path,{'K1':claude(429,'rate_limit_error',{'Retry-After':'120'})})
    assert run(tmp_path,ep)['ok']
    assert [x[0] for x in calls]==['K1','K3']
    assert p.snapshot()['connections']['K2']['state']=='COOLDOWN'

@pytest.mark.parametrize('failure',[requests.Timeout(),claude(503,'overloaded_error'),claude(403,'permission_error')])
def test_unknown_no_key_or_provider_switch(tmp_path,failure):
    p,ep,calls=build(tmp_path,{'K1':failure});other=[]
    m=TextEndpoint('MUSE','M1','muse',lambda:True,lambda *a:other.append(a) or {'ok':True})
    with pytest.raises(AdapterError):run(tmp_path,ep,m)
    assert len(calls)==1 and not other
    assert p.snapshot()['connections']['K1']['usage']['concurrency']==1
    with pytest.raises(RouteError,match='NO_RESEND'):run(tmp_path,ep,m)
    assert len(calls)==1 and not other

def test_no_capacity_pre_send_falls_back_to_selected_muse(tmp_path):
    p,ep,calls=build(tmp_path,{},ready=False);other=[]
    m=TextEndpoint('MUSE','M1','muse',lambda:True,lambda *a:other.append(a) or {'ok':True})
    assert run(tmp_path,ep,m)=={'ok':True} and not calls and len(other)==1
    rec=link.load(tmp_path/'hf16'/'P'/'unified_text_v1'/'T1.json')
    assert rec['provider']=='MUSE' and rec['decisions'][0]['reason']=='POOL_NO_CAPACITY_PRE_SEND'
    assert not records(tmp_path)

def test_exhausted_rejections_stop_no_cross_provider(tmp_path):
    p,ep,calls=build(tmp_path,{cid:claude(401,'authentication_error') for cid in ('K1','K2','K3')})
    other=[];m=TextEndpoint('MUSE','M1','muse',lambda:True,lambda *a:other.append(a) or {'ok':True})
    with pytest.raises(RouteError,match='RETRY_LIMIT'):run(tmp_path,ep,m)
    assert len(calls)==3 and not other and len(records(tmp_path))==3
    assert p.snapshot()['providers']['CLAUDE']['usage']['concurrency']==0
    with pytest.raises(RouteError,match='NO_RESEND'):run(tmp_path,ep,m)

def test_gemini_usage_and_text_only(tmp_path):
    p,ep,calls=build(tmp_path,{},provider='GEMINI')
    with pytest.raises(AdapterError,match='TEXT ONLY'):
        UnifiedTextRouter(tmp_path,'P',{'GEMINI':ep.endpoint()}).run('BAD','SCREENPLAY',{'image':'x'},'write',mode='GEMINI + MUSE')
    assert not calls
    assert run(tmp_path,ep)['ok'] and p.snapshot()['connections']['K4']['usage']['tpm']==15

def test_missing_usage_does_not_trust_model_json(tmp_path):
    p,ep,calls=build(tmp_path,{},usage=False)
    out=run(tmp_path,ep)
    assert '_usage' not in out
    assert p.snapshot()['connections']['K1']['usage']['tpm']>100

def test_transport_drift_and_duplicate_keys(tmp_path):
    p,ep,calls=build(tmp_path,{})
    ep.transports['K1']._key='changed'
    with pytest.raises(RouteError,match='TRANSPORT_CHANGED'):run(tmp_path,ep)
    assert not calls
    ts=dict(ep.transports);ts['K2']._key=ts['K3']._key
    with pytest.raises(RouteError,match='DUPLICATE_API_KEY'):
        PoolEndpoint(tmp_path,'P',p,'CLAUDE','model-CLAUDE',{'mode':'CLAUDE + MUSE'},ts)

def test_prepared_closure_cannot_dispatch_twice(tmp_path):
    p,ep,calls=build(tmp_path,{})
    from app.cp07_unified_router import plan_route
    plan=plan_route('CLAUDE + MUSE','SCREENPLAY')
    prepared=ep.prepare('T1',plan,{},'test')
    assert prepared()['ok']
    with pytest.raises(RouteError,match='NO_RESEND'):prepared()
    assert len(calls)==1
