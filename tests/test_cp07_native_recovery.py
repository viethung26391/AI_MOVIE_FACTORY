"""A3B2: same-job pre-send recovery, no network in tests."""
import pytest,json
from app import cp07_native_output as n,gpt_gateway_link as link
from app.cp07_unified_router import UnifiedTextRouter,RouteError
from test_cp07_native_output import Client
from test_cp07_native_studio import Native,rt
from app.storage import Store
from app.cp07_studio_candidate import execute,current_path,read_owner

@pytest.fixture(autouse=True)
def prompt(monkeypatch):
    # Keep the real prompt for actual Studio/compiler tests.
    pass

class RetryClient(Client):
    def __init__(self,*,boundary=False,error='MuseProxyError',enabled=True,attempt=1,uncertain=False):
        super().__init__();self.attempt=attempt;self.boundary=boundary;self.error=error
        self.enabled=enabled;self.uncertain=uncertain;self.done=False
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):
            caps=super()._request(method,path,**kw)
            return dict(caps,safe_retry_v1=self.enabled,max_attempts=3,pre_send_proxy_retry=True)
        if method=='POST' and path.endswith('/retry'):
            self.calls.append((method,path))
            assert kw['json']==self.req
            if self.uncertain:raise TimeoutError('test ambiguous retry')
            self.attempt+=1;self.done=True
            return self.result()
        if method=='POST':return super()._request(method,path,**kw)
        self.calls.append((method,path))
        return self.result()
    def result(self):
        q=self.req;self.state='COMPLETED' if self.done else 'FAILED'
        # Base fake result; avoid emitting an artifact for FAILED.
        r=super()._request('GET','fixture')
        self.calls.pop()
        r.update(attempt=self.attempt,requested_account_id=None,cleanup_pending=False)
        if self.done:
            r.update(account_id='GOOD',send_boundary=True,safe_retry=False,stage='RECEIVED')
        else:
            for k in ('text','output_sha256','response_source','native_artifact'):r.pop(k,None)
            r.update(account_id='BAD',stage='SESSION_RENEW',error=self.error,send_boundary=self.boundary,safe_retry=True)
        return r

def posts(c):return [p for m,p in c.calls if m=='POST']

def test_auto_retry_same_id(tmp_path):
    c=RetryClient();a=n.NativeMuseJSON(c,tmp_path,'P')
    assert a.run('T','SCREENPLAY',{},'schema')=={'ok':True}
    assert posts(c)==['/v1/hf16/text/jobs','/v1/hf16/text/jobs/'+c.req['id']+'/retry']
    assert c.attempt==2 and (a.root/'T'/'retry_attempt_1.claim').is_file()
    s=link.load(a.root/'T'/'status.json')
    assert s['account_id']=='GOOD' and s['attempt']==2

def test_router_recovery_existing_claim(tmp_path):
    c=RetryClient(enabled=False);a=n.NativeMuseJSON(c,tmp_path,'P')
    router=UnifiedTextRouter(tmp_path,'P',{'MUSE':a.endpoint('M1','muse-spark',lambda:True)})
    with pytest.raises(RouteError,match='NO_RESEND'):router.run('T','SCREENPLAY',{},'schema',mode='MUSE ONLY')
    claim=(a.root/'T'/'request.json').read_bytes()
    c.enabled=True
    assert router.run('T','SCREENPLAY',{},'schema',mode='MUSE ONLY')=={'ok':True}
    assert (a.root/'T'/'request.json').read_bytes()==claim
    assert len(posts(c))==2
    assert link.load(router.root/'T.json')['state']=='COMPLETED'

@pytest.mark.parametrize('kw',[{'boundary':True},{'error':'RuntimeError'},{'attempt':3}])
def test_no_retry_unsafe(tmp_path,kw):
    c=RetryClient(**kw);a=n.NativeMuseJSON(c,tmp_path,'P')
    with pytest.raises(RouteError,match='NO_RESEND'):a.run('T','SCREENPLAY',{},'schema')
    assert len(posts(c))==1

def test_ambiguous_retry_not_repeated(tmp_path):
    c=RetryClient(uncertain=True);a=n.NativeMuseJSON(c,tmp_path,'P')
    with pytest.raises(TimeoutError):a.run('T','SCREENPLAY',{},'schema')
    with pytest.raises(RouteError,match='ALREADY_CLAIMED'):a.recover('T','SCREENPLAY',{},'schema')
    assert len(posts(c))==2

def test_missing_claim_never_submits(tmp_path):
    c=RetryClient();a=n.NativeMuseJSON(c,tmp_path,'P')
    with pytest.raises(RouteError,match='MISSING_CLAIM'):a.recover('T','SCREENPLAY',{},'schema')
    assert not c.calls

class StudioRetry(Native):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.allow=False;self.recovered=False;self.retries=[]
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):
            return dict(super()._request(method,path,**kw),safe_retry_v1=self.allow,max_attempts=3,pre_send_proxy_retry=True)
        if method=='POST' and path.endswith('/retry'):
            assert kw['json']==self.job and not self.recovered
            self.recovered=True;self.retries.append(path)
            return self._request('GET','/fixture')
        r=super()._request(method,path,**kw)
        if method=='GET' and len(self.calls)==1:
            r.update(attempt=2 if self.recovered else 1,requested_account_id=None,cleanup_pending=False)
            if not self.recovered:
                for k in ('text','output_sha256','response_source','native_artifact'):r.pop(k,None)
                r.update(state='FAILED',stage='SESSION_RENEW',account_id='BAD',error='MuseProxyError',safe_retry=True,send_boundary=False)
        return r

def test_resume_same_real_studio_request(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New native film','An original fictional garden story.',language='en-US')
        m=StudioRetry(tmp_path,pid);runtime=rt(tmp_path,pid,m,True)
        with pytest.raises(RouteError,match='NO_RESEND'):execute(db,pid,runtime)
        owner=read_owner(tmp_path,pid);rec=link.load(current_path(tmp_path,pid))
        m.allow=True
        out=execute(db,pid,runtime,resume=True)
        assert out['state']=='DRAFT_READY',out
        assert out['request_id']==rec['request_id'] and read_owner(tmp_path,pid)==owner
        assert len(m.requests)==2 and len(m.retries)==1
        assert m.retries[0].endswith(m.requests[0]['id']+'/retry')
    finally:db.close()
