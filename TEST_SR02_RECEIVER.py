"""Offline fixture tests on the two exact patched modules. No browser/network."""
import importlib, json, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch

# Local imported dependencies are deliberately stubbed; no installed gateway is run.
if __name__!='__main__':raise RuntimeError('Run this fixture in a separate subprocess')
if len(sys.argv)!=2:raise SystemExit('Usage: TEST_STAGED_MUSE_RECEIVER.py STAGING_DIRECTORY')
staged=Path(sys.argv.pop()).resolve()
import hashlib
from STAGE_MUSE_RECEIVER_SR02 import CANDIDATE
for name,expected in CANDIDATE.items():
    if hashlib.sha256((staged/name).read_bytes()).hexdigest()!=expected:raise ValueError('STAGED_HASH_MISMATCH')
sys.path.insert(0,str(staged))
sys.modules['hf15_response']=types.SimpleNamespace(fetch=lambda *a: (_ for _ in ()).throw(AssertionError('network')))
sys.modules['hf16_conversation']=types.SimpleNamespace(VERSION='fixture',MAX_TURNS=3,validate=lambda c: None,exact_question=lambda *a: None,digest=lambda v:'a'*64)
n=importlib.import_module('hf16_native_artifacts')
j=importlib.import_module('hf16_text_jobs')
C={'protocol':n.VERSION,'format':'JSON_OBJECT','filename':'scene.json','marker':'HF16_NATIVE_'+'a'*32}
PROMPT='scene.json '+C['marker']
THREAD='https://muse.ai/thread/1234567890'

class Clock:
    def __init__(self):self.t=0
    def __call__(self):return self.t
    def sleep(self,t):self.t+=t

class Engine:
    def __init__(self):self.sends=0;self.closed=False
    def ensure_page(self,*a,**kw):pass
    def reset_thread(self,**kw):pass
    def _send(self,*a,**kw):self.sends+=1;return 'clicked'
    def start(self):pass
    def close_current_page(self):self.closed=True

class Tests(unittest.TestCase):
    def collect(self,text='Ordinary response',*,conversation=None,change=False,stop=False,approval=False,timeout=6):
        e=Engine();clock=Clock();first=True;events=[]
        def snapshot(*a,**kw):
            nonlocal first
            if first:
                first=False
                return {'thread':'https://muse.ai/thread/new','users':0,'stop':False,'approval':False}
            return {'thread':THREAD,'bound':True,'users':1,'stop':stop,'approval':approval,'texts':[text if not change else str(clock.t)],'prior_texts':[],'cards':0,'links':[]}
        try:
            with patch.object(n,'snapshot',snapshot):
                return n.collect(e,{},None,'A',PROMPT,C,progress=lambda **kw:events.append(kw),timeout=timeout,clock=clock,sleep=clock.sleep,conversation=conversation)
        finally:self.assertEqual(e.sends,1)
    def test_nonconversation_evidence(self):
        with self.assertRaises(n.NativeReviewRequired) as cm:self.collect()
        o=cm.exception.observation
        self.assertTrue(n.verify_observation(o));self.assertEqual(o['text'],'Ordinary response')
        self.assertFalse(n.verify_observation(dict(o,text='changed')))
        self.assertFalse(n.verify_receipt({'state':'UNKNOWN','output_contract':C,'native_review':o}))
    def test_conversation_legacy_review(self):
        text,meta=self.collect(conversation={'facts':{}},timeout=8)
        self.assertEqual(text,'Ordinary response');self.assertEqual(meta['response_source'],'CHAT_REVIEW')
    def test_inline_valid(self):
        text,meta=self.collect('{"ok":true}',timeout=20)
        self.assertEqual(meta['response_source'],'CHAT_JSON');self.assertEqual(json.loads(text),{'ok':True})
    def test_refusal(self):
        text,meta=self.collect("i can't help with this request")
        self.assertEqual(meta,{'response_source':'CHAT_REFUSAL'})
    def test_unstable_not_preserved(self):
        with self.assertRaises(ValueError) as cm:self.collect(change=True)
        self.assertNotIsInstance(cm.exception,n.NativeReviewRequired)
    def test_active_not_preserved(self):
        with self.assertRaises(ValueError) as cm:self.collect(stop=True)
        self.assertNotIsInstance(cm.exception,n.NativeReviewRequired)
    def test_approval_not_bypassed(self):
        with self.assertRaisesRegex(ValueError,'APPROVAL_REQUIRED'):self.collect(approval=True)
    def test_empty_not_preserved(self):
        with self.assertRaises(ValueError) as cm:self.collect('')
        self.assertNotIsInstance(cm.exception,n.NativeReviewRequired)
    def test_worker_persists_unknown_not_completed(self):
        # Exercise the actual installed worker code with an in-memory route registry.
        class App:
            def __init__(self):self.routes={}
            def reg(self,path):
                def dec(fn):self.routes[path]=fn;return fn
                return dec
            get=post=reg
        class Thread:
            def __init__(self,target,**kw):self.target=target
            def start(self):self.target()
        with tempfile.TemporaryDirectory(dir=staged.parent) as d:
            app=App();engine=Engine();pool=types.SimpleNamespace(acquire=lambda **kw:{'id':'A','cookies':{}},release=lambda a:None)
            slots=types.SimpleNamespace(acquire=lambda **kw:True,release=lambda:None)
            def fail(*a,**kw):
                kw['progress'](stage='NATIVE_SEND_BOUNDARY',send_boundary=True)
                raise n.NativeReviewRequired('Bound response')
            fastapi=types.SimpleNamespace(Body=lambda *a:None,Depends=lambda *a:None,HTTPException=RuntimeError)
            with patch.dict(sys.modules,{'fastapi':fastapi}),patch.object(j.threading,'Thread',Thread),patch.object(n,'collect',fail):
                j.install(app,lambda:None,types.SimpleNamespace(data_dir=d),engine,pool,slots,lambda a:None,lambda:None,lambda *a,**kw:None,lambda a:None)
                jid='b'*64;req={'id':jid,'prompt':PROMPT,'prompt_sha256':j.sha(PROMPT),'account_id':None,'output_contract':C}
                app.routes['/v1/hf16/text/jobs'](req)
                status=app.routes['/v1/hf16/text/jobs/{jid}'](jid) # route registry overwritten by retry? distinct path
                self.assertEqual(status['state'],'UNKNOWN');self.assertTrue(status['send_boundary']);self.assertFalse(status['safe_retry'])
                self.assertEqual(status['native_error'],'ARTIFACT_EXPECTED_FILE_NOT_FOUND')
                obs=status['native_review'];self.assertEqual(obs['id'],jid);self.assertEqual(obs['prompt_sha256'],req['prompt_sha256']);self.assertEqual(obs['fingerprint'],status['fingerprint']);self.assertEqual(obs['attempt'],1)
                self.assertEqual(obs['text'],'Bound response');self.assertNotIn('text',status);self.assertNotIn('native_artifact',status)
                self.assertFalse((Path(d)/'hf16_text_jobs'/jid/'result_checkpoint.json').exists())
                self.assertTrue(engine.closed)
                again=app.routes['/v1/hf16/text/jobs/{jid}/retry'](jid,req)
                self.assertEqual(again['attempt'],1);self.assertEqual(again['state'],'UNKNOWN')

    def worker_case(self,mode):
        class App:
            def __init__(self):self.routes={}
            def reg(self,path):
                def dec(fn):self.routes[path]=fn;return fn
                return dec
            get=post=reg
        class Thread:
            def __init__(self,target,**kw):self.target=target
            def start(self):self.target()
        class MuseGenerationError(Exception):pass
        with tempfile.TemporaryDirectory(dir=staged.parent) as d:
            app=App();engine=Engine();pool=types.SimpleNamespace(acquire=lambda **kw:{'id':'A','cookies':{}},release=lambda a:None)
            slots=types.SimpleNamespace(acquire=lambda **kw:True,release=lambda:None)
            jid='c'*64;status_path=Path(d)/'hf16_text_jobs'/jid/'status.json'
            req={'id':jid,'prompt':PROMPT,'prompt_sha256':j.sha(PROMPT),'account_id':None,'output_contract':C}
            original_save=j.save
            def save(p,r):
                if mode=='disk_failure' and r.get('stage')=='NATIVE_SEND_BOUNDARY' and r.get('state')=='RUNNING':raise OSError('fixture')
                return original_save(p,r)
            def prepare(*a,**kw):
                self.assertFalse(j.read(status_path)['send_boundary'])
                if mode=='page_failure':raise MuseGenerationError('fixture')
            def send(*a,**kw):
                self.assertTrue(j.read(status_path)['send_boundary']);engine.sends+=1
                if mode=='send_failure':raise MuseGenerationError('fixture')
                return 'clicked'
            def snap(*a,**kw):
                return {'thread':'https://muse.ai/thread/new' if mode!='bad_thread' else THREAD,'users':0,'stop':False,'approval':False}
            engine.ensure_page=prepare;engine._send=send
            fastapi=types.SimpleNamespace(Body=lambda *a:None,Depends=lambda *a:None,HTTPException=RuntimeError)
            with patch.dict(sys.modules,{'fastapi':fastapi}),patch.object(j.threading,'Thread',Thread),patch.object(n,'snapshot',snap),patch.object(j,'save',save):
                j.install(app,lambda:None,types.SimpleNamespace(data_dir=d),engine,pool,slots,lambda a:None,lambda:None,lambda *a,**kw:None,lambda a:None)
                app.routes['/v1/hf16/text/jobs'](req)
                status=app.routes['/v1/hf16/text/jobs/{jid}'](jid)
                self.assertEqual(status['state'],'UNKNOWN' if mode=='send_failure' else 'FAILED')
                self.assertEqual(status['send_boundary'],mode=='send_failure')
                self.assertEqual(engine.sends,int(mode=='send_failure'))
                self.assertFalse(status['safe_retry']);self.assertTrue(engine.closed)
                again=app.routes['/v1/hf16/text/jobs/{jid}/retry'](jid,req)
                self.assertEqual(again['attempt'],1)
                self.assertEqual(engine.sends,int(mode=='send_failure'))
    def test_page_failure_before_boundary(self):self.worker_case('page_failure')
    def test_wrong_thread_before_boundary(self):self.worker_case('bad_thread')
    def test_durable_boundary_failure_prevents_send(self):self.worker_case('disk_failure')
    def test_send_failure_is_unknown(self):self.worker_case('send_failure')

if __name__=='__main__':unittest.main(testRunner=unittest.TextTestRunner(stream=sys.stdout,verbosity=2))
