"""Structured HTTP error policy and real SQLite lease retry; no network."""
import pytest
from fixture_legacy_direct import legacy_fake_direct
import requests
from app.cp07_api_rejection import classify,ApiRejection
from app.cp07_api_pool import DirectApiPool
from app.cp07_unified_router import RouteError
from app.ai_provider_adapters import ClaudeHttpTransport,GeminiHttpTransport,ConfirmedApiRejection,AdapterError,UncertainAdapterError
from test_cp07_api_pool import pool,cfg,reserve

class Response:
    ok=False
    def __init__(self,status,body,headers=None):
        self.status_code=status;self.body=body;self.headers=headers or {}
    def json(self):return self.body

class Session:
    def __init__(self,response):self.response=response;self.calls=0
    def post(self,*a,**kw):
        self.calls+=1
        if isinstance(self.response,Exception):raise self.response
        return self.response

def claude(status,kind,headers=None):
    return Response(status,{'type':'error','error':{'type':kind,'message':'PRIVATE ERROR'}},headers)

def gemini(status,kind,details=None):
    return Response(status,{'error':{'code':status,'status':kind,'details':details or [],'message':'PRIVATE ERROR'}})

def evidence_auth():
    return classify('CLAUDE','https://api.anthropic.com',claude(401,'authentication_error'))

def test_actual_claude_transport_typed_rejection():
    s=Session(claude(401,'authentication_error'))
    with pytest.raises(ConfirmedApiRejection) as ex:ClaudeHttpTransport('fixture',session=s)('SCREENPLAY',{},'model')
    assert ex.value.evidence==ApiRejection('CLAUDE',401,'AUTH_REJECTED')
    assert 'PRIVATE' not in str(ex.value) and s.calls==1

def test_actual_gemini_transport_invalid_key():
    r=gemini(400,'INVALID_ARGUMENT',[{'@type':'type.googleapis.com/google.rpc.ErrorInfo','domain':'googleapis.com','reason':'API_KEY_INVALID'}])
    with pytest.raises(ConfirmedApiRejection) as ex:GeminiHttpTransport('fixture',session=Session(r))('SCREENPLAY',{},'model')
    assert ex.value.evidence==ApiRejection('GEMINI',400,'AUTH_REJECTED')

@pytest.mark.parametrize('status,kind',[(401,'authentication_error'),(429,'rate_limit_error')])
def test_compatible_proxy_never_infers_safe_rejection(status,kind):
    with pytest.raises(AdapterError) as ex:
        ClaudeHttpTransport('fixture',base_url='https://compatible.example',session=Session(claude(status,kind)))('SCREENPLAY',{},'model')
    assert not isinstance(ex.value,ConfirmedApiRejection)

@pytest.mark.parametrize('response',[claude(403,'permission_error'),claude(503,'overloaded_error'),claude(429,'unknown'),Response(429,{'type':'error','error':{'type':'rate_limit_error'},'content':[]}),requests.Timeout()])
def test_ambiguous_failure_never_safe(response):
    with pytest.raises(AdapterError) as ex:ClaudeHttpTransport('fixture',session=Session(response))('SCREENPLAY',{},'model')
    assert not isinstance(ex.value,ConfirmedApiRejection)

def test_auth_rejection_same_logical_task_different_key(tmp_path):
    p=pool(tmp_path);a=reserve(p,1)
    with pytest.raises(RouteError,match='BOUNDARY'):p.reject(a['lease_id'],evidence_auth())
    p.transition(a['lease_id'],'SEND_CLAIMED')
    p.reject(a['lease_id'],evidence_auth())
    q=DirectApiPool(tmp_path,cfg(),clock=lambda:100000)
    b=q.retry_rejected(a['lease_id'])
    assert b['connection_id']!=a['connection_id'] and b['lease_id']!=a['lease_id']
    assert all(b[k]==a[k] for k in ('task_id','project_id','provider','model_id','payload_sha256','plan_sha256'))
    assert q.snapshot()['connections'][a['connection_id']]['state']=='REVOKED'
    assert q.snapshot()['providers']['CLAUDE']['usage']['rpm']==2
    with pytest.raises(RouteError,match='NO_RESEND'):q.retry_rejected(a['lease_id'])
    q.transition(b['lease_id'],'SEND_CLAIMED')
    q.transition(b['lease_id'],'COMPLETED',actual_tokens=10)
    assert q.snapshot()['providers']['CLAUDE']['usage']['tpm']==110
    with pytest.raises(RouteError,match='NO_RESEND'):q.retry_rejected(b['lease_id'])

def test_group_quota_rejection_skips_shared_keys(tmp_path):
    p=pool(tmp_path);a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED')
    e=classify('CLAUDE','https://api.anthropic.com',claude(429,'rate_limit_error',{'Retry-After':'120'}))
    p.reject(a['lease_id'],e)
    b=p.retry_rejected(a['lease_id'])
    assert b['group_id']!=a['group_id'] and b['connection_id']=='K3'
    snap=p.snapshot()['connections']
    assert snap['K1']['state']==snap['K2']['state']=='COOLDOWN'
    assert snap['K2']['cooldown_remaining_sec']==120

def test_no_other_group_returns_none_and_no_reset_inferred(tmp_path):
    c=cfg();c['connections']['K3']['enabled']=False
    p=pool(tmp_path,c);a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED')
    p.reject(a['lease_id'],classify('CLAUDE','https://api.anthropic.com',claude(429,'rate_limit_error')))
    assert p.retry_rejected(a['lease_id']) is None
    assert p.snapshot()['connections']['K2']['state']=='QUOTA_EXHAUSTED'

def test_bounded_retries_and_unknown(tmp_path):
    p=pool(tmp_path);a=reserve(p,1)
    for i in range(3):
        p.transition(a['lease_id'],'SEND_CLAIMED');p.reject(a['lease_id'],evidence_auth())
        if i<2:a=p.retry_rejected(a['lease_id'])
    with pytest.raises(RouteError,match='RETRY_LIMIT'):p.retry_rejected(a['lease_id'])
    b=reserve(p,2,'GEMINI');p.transition(b['lease_id'],'SEND_CLAIMED');p.transition(b['lease_id'],'UNKNOWN')
    with pytest.raises(RouteError,match='NO_RESEND'):p.retry_rejected(b['lease_id'])

def test_long_running_hold_does_not_expire_quota(tmp_path):
    now=[100000];c=cfg();c['providers']['CLAUDE']['tpm']=100
    p=pool(tmp_path,c,lambda:now[0]);a=reserve(p,1,tokens=100)
    p.transition(a['lease_id'],'SEND_CLAIMED')
    now[0]+=120
    assert reserve(p,2,tokens=1) is None
    p.transition(a['lease_id'],'COMPLETED',actual_tokens=100)
    assert reserve(p,3,tokens=1) is None
    now[0]+=60
    assert reserve(p,4,tokens=1)

def test_mismatched_rejection_does_not_change_lease(tmp_path):
    p=pool(tmp_path);a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED')
    with pytest.raises(RouteError,match='BOUNDARY'):
        p.reject(a['lease_id'],ApiRejection('GEMINI',401,'AUTH_REJECTED'))
    assert p.snapshot()['providers']['CLAUDE']['usage']['concurrency']==1
