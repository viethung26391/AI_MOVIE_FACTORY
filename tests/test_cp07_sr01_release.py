"""SR01 managed deployment tests. No real gateway, account or provider."""
from pathlib import Path
import pytest
from app import cp07_sr01_release as s,gpt_gateway_link as link
from app.cp07_unified_router import RouteError

class Manager:
    def __init__(self,d,busy=False):
        self.directory=d;self.pid=100;self.busy=busy;self.calls=[]
    def managed_pid(self):return self.pid
    def port_busy(self):return self.pid is not None
    def running_owned(self):return self.pid is not None
    def stop(self):
        self.calls.append('stop')
        if self.busy:raise RouteError('BUSY')
        self.pid=None
    def start(self):
        self.calls.append('start');self.pid=100+len(self.calls)
        return {'pid':self.pid}

class Client:
    def _request(self,method,path,**kw):
        assert method=='GET'
        return {'protocol':'HF16_TEXT_V1','native_artifact_protocol':'HF16_NATIVE_ARTIFACT_V1',
                'native_artifact_formats':['JSON_OBJECT'],'inline_json_receipt_v1':True}

@pytest.fixture
def release(tmp_path,monkeypatch):
    d=tmp_path/'gateway';d.mkdir();report=tmp_path/'report';report.mkdir()
    old={name:b'old '+name.encode() for name in s.BASE}
    new={name:b'new '+name.encode() for name in s.BASE}
    for name,raw in old.items():(d/name).write_bytes(raw)
    monkeypatch.setattr(s,'BASE',{k:s.sha(v) for k,v in old.items()})
    monkeypatch.setattr(s,'CANDIDATE',{k:s.sha(v) for k,v in new.items()})
    monkeypatch.setattr(s,'patch',lambda x:new if x==old else pytest.fail('wrong source'))
    return d,report,old,new

def test_apply_exact_backup_and_reuse(release):
    d,report,old,new=release;m=Manager(d);c=Client()
    def check(files):assert files==new
    r=s.apply(m,c,report,check)
    assert r['state']=='APPLIED' and m.calls==['stop','start']
    assert s.current(d)==('CANDIDATE',new)
    for name,raw in old.items():assert (report/r['backup_name']/name).read_bytes()==raw
    assert s.apply(m,c,report,check)==r and m.calls==['stop','start']

def test_busy_never_mutates(release):
    d,report,old,new=release;m=Manager(d,busy=True)
    with pytest.raises(RouteError,match='BUSY'):s.apply(m,Client(),report,lambda files:None)
    assert s.current(d)==('BASE',old) and m.calls==['stop']

def test_fixture_failure_never_stops_gateway(release):
    d,report,old,new=release;m=Manager(d)
    def fail(files):raise RouteError('FIXTURE')
    with pytest.raises(RouteError,match='FIXTURE'):s.apply(m,Client(),report,fail)
    assert s.current(d)==('BASE',old) and not m.calls

def test_failed_start_rolls_back(release,monkeypatch):
    d,report,old,new=release;m=Manager(d)
    def wait(manager,client,pid):
        if s.current(d)[0]=='CANDIDATE':raise RouteError('START_FAIL')
        assert manager.managed_pid()==pid
    monkeypatch.setattr(s,'wait_running',wait)
    with pytest.raises(RouteError,match='ROLLED_BACK'):s.apply(m,Client(),report,lambda files:None)
    assert s.current(d)==('BASE',old)
    assert m.calls==['stop','start','stop','start']
    assert link.load(report/'deployment.json')['state']=='ROLLED_BACK'

def test_unknown_source_and_unbound_candidate_rejected(release):
    d,report,old,new=release;m=Manager(d)
    name=next(iter(old));(d/name).write_bytes(b'unknown')
    with pytest.raises(RouteError,match='MIXED_OR_UNKNOWN'):s.apply(m,Client(),report,lambda files:None)
    for name,raw in new.items():(d/name).write_bytes(raw)
    with pytest.raises(RouteError,match='RUNTIME_UNVERIFIED'):s.apply(m,Client(),report,lambda files:None)
    assert not m.calls

def test_probe_guard_single_post_even_if_transport_fails(tmp_path):
    calls=[]
    class Broken:
        def _request(self,method,path,**kw):
            calls.append((method,path))
            if method=='POST':raise TimeoutError()
            return {}
    w=s.ProbeClient(Broken(),tmp_path,True)
    req={'id':'a'*64,'account_id':None}
    with pytest.raises(TimeoutError):w._request('POST','/v1/hf16/text/jobs',json=req)
    with pytest.raises(RouteError,match='NO_RESEND'):w._request('POST','/v1/hf16/text/jobs',json=req)
    with pytest.raises(RouteError,match='NO_RESEND'):w._request('POST','/v1/hf16/text/jobs/'+'a'*64+'/retry')
    w._request('GET','/v1/hf16/text/jobs/'+'a'*64)
    with pytest.raises(RouteError,match='GET_SCOPE'):w._request('GET','/v1/hf16/text/jobs/'+'b'*64)
    assert calls==[('POST','/v1/hf16/text/jobs'),('GET','/v1/hf16/text/jobs/'+'a'*64)]

def test_no_new_live_request_without_operator_authorization(tmp_path):
    class NoSend:
        def _request(self,*a,**kw):pytest.fail('no provider I/O')
    with pytest.raises(RouteError,match='AUTHORIZATION_REQUIRED'):s.live_probe(NoSend(),tmp_path)


from test_cp07_native_output import InlineCapableClient,prompt

class LiveFixture(InlineCapableClient):
    def accounts(self):return [{'id':'A','enabled':True}]
    def pool_health(self):
        return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[
            {'account_id':'A','state':'SESSION_OK_RECORDED','busy':False,'media_health':{}}]}
    def _request(self,method,path,**kw):
        out=super()._request(method,path,**kw)
        if method=='GET' and not path.endswith('capabilities'):
            out.update(cleanup_pending=False,attempt=1,send_boundary=True,safe_retry=False)
        return out

def test_live_probe_real_native_router_exact_get_only_reuse(tmp_path):
    import json
    c=LiveFixture(json.dumps(s.EXPECTED).encode(),source='CHAT_JSON')
    r=s.live_probe(c,tmp_path,allow_new=True)
    assert r['state']=='LIVE_DELIVERY_AND_GET_ONLY_REUSE_PASS'
    assert r['response_source']=='CHAT_JSON'
    assert s.live_probe(c,tmp_path,allow_new=False)==r
    assert sum(method=='POST' for method,path in c.calls)==1

def test_live_unknown_cannot_resend_even_if_authorized_again(tmp_path):
    c=LiveFixture(state='UNKNOWN',source='CHAT_JSON')
    for _ in range(2):
        with pytest.raises(RouteError,match='NO_RESEND'):
            s.live_probe(c,tmp_path,allow_new=True)
    assert sum(method=='POST' for method,path in c.calls)==1
