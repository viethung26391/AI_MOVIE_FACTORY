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
        return pid
    monkeypatch.setattr(s,'wait_running',wait)
    with pytest.raises(RouteError,match='ROLLED_BACK'):s.apply(m,Client(),report,lambda files:None)
    assert s.current(d)==('BASE',old)
    assert m.calls==['stop','start','stop','start']
    assert link.load(report/'deployment.json')['state']=='ROLLED_BACK'

def test_unknown_source_and_unbound_candidate_rejected(release):
    d,report,old,new=release;m=Manager(d)
    name=next(iter(old));(d/name).write_bytes(b'unknown')
    with pytest.raises(RouteError,match='SOURCE_UNKNOWN'):s.apply(m,Client(),report,lambda files:None)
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


def test_authenticated_service_pid_may_differ_from_launcher(release):
    d,report,old,new=release
    class WindowsLauncher(Manager):
        def start(self):
            started=super().start()
            return {'pid':started['pid']+9000}
    m=WindowsLauncher(d)
    r=s.apply(m,Client(),report,lambda files:None)
    assert r['new_pid']==m.managed_pid() and r['launcher_pid']!=r['new_pid']
    assert m.calls==['stop','start']


def original_failed_journal(report,old,*,state='MANUAL_RECOVERY_REQUIRED'):
    backup=report/('backup_'+'a'*32)
    backup.mkdir()
    for n,v in old.items():(backup/n).write_bytes(v)
    manifest={'schema':s.SCHEMA,'state':'BACKUP_VERIFIED','before':s.BASE,'after':s.CANDIDATE,
              'old_pid':100,'backup_name':backup.name}
    link.save(backup/'manifest.json',manifest)
    link.save(report/'deployment.json',dict(manifest,state=state))
    return backup


@pytest.mark.parametrize('mode',['BASE','MIXED','CANDIDATE'])
@pytest.mark.parametrize('running',[True,False])
def test_resume_original_failed_release_from_known_bytes(release,mode,running):
    d,report,old,new=release
    backup=original_failed_journal(report,old)
    for i,n in enumerate(old):
        if mode=='CANDIDATE' or (mode=='MIXED' and i==0):(d/n).write_bytes(new[n])
    m=Manager(d)
    if not running:m.pid=None
    result=s.apply(m,Client(),report,lambda files:None)
    assert result['state']=='APPLIED'
    assert s.current(d)==('CANDIDATE',new)
    assert result['backup_name']==backup.name
    assert m.calls==(['stop','start'] if running else ['start'])
    for n,v in old.items():assert (backup/n).read_bytes()==v


def test_resume_bad_backup_never_stops_or_writes(release):
    d,report,old,new=release;m=Manager(d)
    backup=original_failed_journal(report,old)
    (backup/next(iter(old))).write_bytes(b'corrupt')
    with pytest.raises(RouteError,match='BACKUP_HASH'):
        s.apply(m,Client(),report,lambda files:None)
    assert s.current(d)==('BASE',old) and not m.calls


def test_resume_unknown_bytes_never_stops_or_writes(release):
    d,report,old,new=release;m=Manager(d)
    original_failed_journal(report,old)
    name=next(iter(old));(d/name).write_bytes(b'unknown')
    with pytest.raises(RouteError,match='SOURCE_UNKNOWN'):
        s.apply(m,Client(),report,lambda files:None)
    assert (d/name).read_bytes()==b'unknown' and not m.calls


def test_unowned_running_gateway_is_not_stopped_or_mutated(release,monkeypatch):
    d,report,old,new=release
    original_failed_journal(report,old)
    m=Manager(d);m.pid=None
    monkeypatch.setattr(m,'port_busy',lambda:True)
    ticks=iter([0,31])
    with pytest.raises(RouteError,match='STILL_RUNNING_OR_UNOWNED'):
        s.ensure_stopped(m,clock=lambda:next(ticks),sleep=lambda _:None)
    assert not m.calls and s.current(d)==('BASE',old)


def test_backup_verified_applied_after_gateway_pid_changed(release):
    d,report,old,new=release;m=Manager(d);c=Client()
    first=s.apply(m,c,report,lambda files:None)
    m.pid=999
    second=s.apply(m,c,report,lambda files:None)
    assert first['backup_name']==second['backup_name']
    assert m.calls==['stop','start','stop','start']


def test_rollback_records_phases_and_keeps_known_backup(release,monkeypatch):
    d,report,old,new=release;m=Manager(d)
    def fail(manager,client,pid):raise RouteError('SR01_GATEWAY_START_NOT_VERIFIED')
    monkeypatch.setattr(s,'wait_running',fail)
    with pytest.raises(RouteError,match='MANUAL_RECOVERY_REQUIRED'):
        s.apply(m,Client(),report,lambda files:None)
    saved=link.load(report/'deployment.json')
    assert saved['apply_error']['phase']=='VERIFY_RUNTIME'
    assert saved['rollback_error']['phase']=='ROLLBACK_START'
    assert saved['state']=='MANUAL_RECOVERY_REQUIRED'
    assert s.current(d)==('BASE',old)


class RetryFixture(LiveFixture):
    def __init__(self):
        import json
        super().__init__(json.dumps(s.EXPECTED).encode(),source='CHAT_JSON')
        self.attempt=1
        self.fail_first=True
        self.retry_posts=0
    def _request(self,method,path,**kw):
        import json
        if method=='POST' and path.endswith('/retry'):
            self.calls.append((method,path))
            assert kw['json']==self.req
            self.retry_posts+=1
            self.attempt+=1
            self.fail_first=False
            return {'id':self.req['id'],'prompt_sha256':self.req['prompt_sha256'],
                    'fingerprint':link.sha(json.dumps(self.req,sort_keys=True,ensure_ascii=False).encode()),
                    'output_contract':self.req['output_contract'],'attempt':self.attempt}
        out=super()._request(method,path,**kw)
        if path.endswith('capabilities'):
            out.update(safe_retry_v1=True,max_attempts=3,pre_send_proxy_retry=True)
        elif method=='GET':
            out['attempt']=self.attempt
            if self.fail_first:
                for key in ('text','output_sha256','response_source','native_artifact'):out.pop(key,None)
                out.update(state='FAILED',send_boundary=False,safe_retry=True,cleanup_pending=False,
                           error='MuseProxyError',stage='SESSION_RENEW',requested_account_id=None,
                           account_id=s.LEGACY_BLOCKED_ACCOUNT)
        return out


def test_live_pre_send_retry_same_job_only(tmp_path):
    c=RetryFixture()
    out=s.live_probe(c,tmp_path,allow_new=True)
    assert out['state']=='LIVE_DELIVERY_AND_GET_ONLY_REUSE_PASS'
    assert out['verified_pre_send_retry_claims']==1
    assert c.retry_posts==1
    assert sum(m=='POST' and p=='/v1/hf16/text/jobs' for m,p in c.calls)==1


def test_resume_exact_legacy_blocked_retry(tmp_path,monkeypatch):
    c=RetryFixture()
    original=s.ProbeClient.retry_transport
    def blocked(*a,**kw):raise RouteError('SR01_PROBE_REQUEST_NOT_AUTHORIZED_NO_RESEND')
    with monkeypatch.context() as m:
        m.setattr(s.ProbeClient,'retry_transport',blocked)
        with pytest.raises(RouteError,match='NOT_AUTHORIZED_NO_RESEND'):
            s.live_probe(c,tmp_path,allow_new=True)
    # Represent the exact legacy wrapper's old immutable submit marker.
    # The newly written fixture marker differs only in this policy field.
    p=tmp_path/'submit_once.json';rec=link.load(p);rec['no_retry']=True;link.save(p,rec)
    monkeypatch.setattr(s,'LEGACY_BLOCKED_JOB_PREFIX',c.req['id'][:12])
    assert c.retry_posts==0
    out=s.live_probe(c,tmp_path,resume_authorized=True)
    assert out['state']=='LIVE_DELIVERY_AND_GET_ONLY_REUSE_PASS'
    assert s.live_probe(c,tmp_path,resume_authorized=True)==out
    assert c.retry_posts==1
    assert sum(m=='POST' and p=='/v1/hf16/text/jobs' for m,p in c.calls)==1


def test_resume_no_new_job_without_existing_claim(tmp_path):
    class NoSend:
        def _request(self,*a,**kw):pytest.fail('unexpected provider I/O')
    with pytest.raises(RouteError,match='AUTHORIZATION_REQUIRED'):
        s.live_probe(NoSend(),tmp_path,resume_authorized=True)


def test_retry_transport_failure_never_repeated(tmp_path,monkeypatch):
    c=RetryFixture()
    orig=c._request
    def failed(method,path,**kw):
        if method=='POST' and path.endswith('/retry'):
            c.retry_posts+=1
            raise TimeoutError()
        return orig(method,path,**kw)
    monkeypatch.setattr(c,'_request',failed)
    with pytest.raises(TimeoutError):s.live_probe(c,tmp_path,allow_new=True)
    monkeypatch.setattr(s,'LEGACY_BLOCKED_JOB_PREFIX',c.req['id'][:12])
    with pytest.raises(RouteError,match='NO_RESEND|GET_ONLY'):
        s.live_probe(c,tmp_path,resume_authorized=True)
    assert c.retry_posts==1


def test_legacy_unknown_is_never_retried(tmp_path,monkeypatch):
    c=RetryFixture()
    def blocked(*a,**kw):raise RouteError('SR01_PROBE_REQUEST_NOT_AUTHORIZED_NO_RESEND')
    with monkeypatch.context() as m:
        m.setattr(s.ProbeClient,'retry_transport',blocked)
        with pytest.raises(RouteError,match='NOT_AUTHORIZED_NO_RESEND'):
            s.live_probe(c,tmp_path,allow_new=True)
    p=tmp_path/'submit_once.json';rec=link.load(p);rec['no_retry']=True;link.save(p,rec)
    monkeypatch.setattr(s,'LEGACY_BLOCKED_JOB_PREFIX',c.req['id'][:12])
    orig=c._request
    def unknown(method,path,**kw):
        out=orig(method,path,**kw)
        if method=='GET' and '/jobs/' in path:
            out.update(state='UNKNOWN',send_boundary=True,safe_retry=False)
        return out
    monkeypatch.setattr(c,'_request',unknown)
    with pytest.raises(RouteError,match='NO_RESEND'):
        s.live_probe(c,tmp_path,resume_authorized=True)
    assert c.retry_posts==0
