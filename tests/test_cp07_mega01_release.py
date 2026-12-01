"""MEGA01 release gate: isolated filesystem, fake manager/client, no live jobs."""
import base64,hashlib,json
import pytest
from app import cp07_mega01_release as m,gpt_gateway_link as link
from app.cp07_unified_router import digest

def test_git_blob():
    assert m.git_blob(b'hello\n')=='ce013625030ba8dba906f756967f9e9ca394464a'

def fixture(tmp_path,monkeypatch):
    directory=tmp_path/'gateway';directory.mkdir()
    old={'a.py':b'old','b.py':b'unchanged'}
    for name,data in old.items():(directory/name).write_bytes(data)
    monkeypatch.setattr(m,'BASELINE',{k:link.sha(v) for k,v in old.items()})
    return directory,{'a.py':b'new','c.py':b'added'}

def test_preflight_rejects_mixed_or_wrong_source(tmp_path,monkeypatch):
    d,files=fixture(tmp_path,monkeypatch)
    assert m.preflight(d,files)==('OLD',{'a.py':b'old','c.py':None})
    (d/'a.py').write_bytes(b'new')
    with pytest.raises(ValueError,match='MIXED'):m.preflight(d,files)
    (d/'c.py').write_bytes(b'added')
    assert m.preflight(d,files)[0]=='NEW'
    (d/'b.py').write_bytes(b'wrong')
    with pytest.raises(ValueError,match='UNCHANGED'):m.preflight(d,files)

OLD={'protocol':'HF16_TEXT_V1','native_artifact_protocol':'HF16_NATIVE_ARTIFACT_V1'}
NEW=dict(OLD,conversation_protocol=m.VERSION,conversation_exact_questions_v2=True,
         conversation_review_receipt_v1=True,conversation_max_turns=3)

class Manager:
    def __init__(self,d,*,busy=False):
        self.directory=d;self.running=True;self.busy=busy;self.calls=[]
    def managed_pid(self):return 123 if self.running else None
    def port_busy(self):return self.running
    def stop(self):
        self.calls.append('stop')
        if self.busy:raise ValueError('BUSY')
        self.running=False
    def start(self):self.calls.append('start');self.running=True

class Client:
    def __init__(self,manager):
        self.manager=manager
    def _request(self,method,path,**kw):
        assert method=='GET'
        return NEW if (self.manager.directory/'c.py').exists() else OLD

def test_apply_and_backup(tmp_path,monkeypatch):
    d,files=fixture(tmp_path,monkeypatch);mgr=Manager(d);client=Client(mgr)
    backup=tmp_path/'backup'
    assert m.apply(mgr,client,files,backup)=='APPLIED'
    assert mgr.calls==['stop','start'] and (backup/'a.py').read_bytes()==b'old'
    assert link.load(backup/'manifest.json')['files']['c.py']['before_sha256'] is None
    assert m.apply(mgr,client,files,tmp_path/'backup2')=='ALREADY_APPLIED'

def test_busy_never_mutates(tmp_path,monkeypatch):
    d,files=fixture(tmp_path,monkeypatch);mgr=Manager(d,busy=True)
    with pytest.raises(ValueError,match='BUSY'):m.apply(mgr,Client(mgr),files,tmp_path/'backup')
    assert m.preflight(d,files)[0]=='OLD' and mgr.calls==['stop']

def test_failed_start_rolls_back(tmp_path,monkeypatch):
    d,files=fixture(tmp_path,monkeypatch);mgr=Manager(d);client=Client(mgr)
    original=m.wait_caps
    def wait(*a,**k):
        if k.get('expect_new',True):raise ValueError('BAD_START')
        return original(*a,**k)
    monkeypatch.setattr(m,'wait_caps',wait)
    with pytest.raises(ValueError,match='ROLLED_BACK'):m.apply(mgr,client,files,tmp_path/'backup')
    assert m.preflight(d,files)[0]=='OLD'
    assert mgr.running and mgr.calls==['stop','start','stop','start']

def receipt(req,with_turn=True):
    c=req['output_contract'];raw=b'{"language":"Vietnamese"}'
    r={'id':req['id'],'prompt_sha256':req['prompt_sha256'],'fingerprint':link.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode()),
       'output_contract':c,'state':'COMPLETED','cleanup_pending':False,'text':raw.decode(),'output_sha256':link.sha(raw),
       'response_source':'DIRECT_LINK','native_artifact':dict(c,bytes=len(raw),sha256=link.sha(raw),content_b64=base64.b64encode(raw).decode())}
    if with_turn:
        t={'prior_marker':c['marker'],'turn':2,'question_id':'q1','question_sha256':'a'*64,'fields':['language'],'facts_sha256':digest({'language':'Vietnamese'})}
        from app.cp07_conversation_integration import expected_reply_sha256
        entry=dict(t,marker='HF16_NATIVE_'+digest(t)[:32])
        r['conversation_turns']=[dict(entry,reply_sha256=expected_reply_sha256(req,entry))]
    return r

def test_probe_requires_followup_and_artifact():
    req=m.probe_request('sample')
    assert req['prompt'].count(req['output_contract']['marker'])==1
    assert m.classify_probe(req,receipt(req))=='SAME_THREAD_FOLLOWUP_ARTIFACT_PASS'
    assert m.classify_probe(req,receipt(req,False))=='ARTIFACT_RECEIVED_FOLLOWUP_NOT_VERIFIED'

class Probe:
    def __init__(self):self.posts=0;self.req=None
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):return NEW
        if method=='POST':self.posts+=1;self.req=kw['json'];return {}
        return receipt(self.req)

def test_probe_claim_no_duplicate(tmp_path):
    client=Probe()
    assert m.live_probe(client,tmp_path)['state']=='SAME_THREAD_FOLLOWUP_ARTIFACT_PASS'
    with pytest.raises(ValueError,match='ALREADY_CLAIMED'):m.live_probe(client,tmp_path)
    assert m.live_probe(client,tmp_path,resume=True)['state']=='SAME_THREAD_FOLLOWUP_ARTIFACT_PASS'
    assert client.posts==1
