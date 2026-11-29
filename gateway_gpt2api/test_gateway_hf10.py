"""Self-authored offline tests; no actual account or network upstream required."""
import unittest, tempfile, io, zipfile, json, threading, time, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
from gateway_core import Store, ProbeError, sha, dump, read_zip, verify_manifest, workflow, request_prompt, draft_zip, parse
from gateway import Engine, Server, Accounts, inference
ROOT=Path(__file__).parent

def zipbytes(files):
 b=io.BytesIO()
 with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
  for k,v in files.items():z.writestr(k,v)
 return b.getvalue()
def package(meta,files):
 files={k:v if isinstance(v,bytes) else dump(v).encode() for k,v in files.items()};return zipbytes({'manifest.json':dump(meta|{'files':[{'path':k,'bytes':len(v),'sha256':sha(v)} for k,v in files.items()]}),**files})
def req(repair=False):
 m={'contract':'HUNGPV_MOVIE_ZIP','schema_version':'1.0' if repair else '3.0','package_type':'REPAIR_REQUEST' if repair else 'REQUEST','task_type':'REPAIR_SHOT' if repair else 'PRODUCTION_PACKAGE','project_id':'P1','request_id':'R1','base_revision':2}
 t={k:m[k] for k in ('project_id','request_id','base_revision','task_type')}
 files={'context/project.json':{},'context/characters.json':[],'context/environments.json':[],'context/scenes.json':[],'context/shots.json':[]}
 if repair:
  t.update(shot_id='SH1',old_prompt_hash=sha(b'old prompt'),old_media_hash='a'*64);m.update({k:t[k] for k in ('shot_id','old_prompt_hash','old_media_hash')});files['context/shot.json']={'id':'SH1','prompt':'old prompt','production_json':dump({'r7_strict':True,'dialogue_lock':[{'text':'Xin chao'}]})}
 return package(m,files|{'task.json':t}),m,t

def job():return {'idem':'id1','account':'A1','project':'P1','model':'m1','prompt':'Hello'}
class StoreTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.s=Store(Path(self.tmp.name)/'db.sqlite')
 def tearDown(self):self.tmp.cleanup()
 def test_idempotency(self):self.assertEqual(self.s.submit(job()),self.s.submit(job()))
 def test_idempotency_conflict(self):
  self.s.submit(job());self.assertRaises(ProbeError,self.s.submit,job()|{'prompt':'Other'})
 def test_account_claim(self):
  k=self.s.submit(job());self.assertIsNone(self.s.claim(lambda _:False));self.assertEqual(self.s.claim(lambda x:x=='A1')['id'],k);self.assertIsNone(self.s.claim(lambda _:True))
 def test_restart_unknown(self):
  k=self.s.submit(job());self.s.claim(lambda _:True);s=Store(self.s.path);self.assertEqual(s.get(k)['state'],'UNKNOWN');self.assertIsNone(s.claim(lambda _:True))
 def test_cancel(self):
  k=self.s.submit(job());self.assertTrue(self.s.cancel(k));self.assertFalse(self.s.cancel(k));self.assertEqual(self.s.get(k)['state'],'CANCELLED')
 def test_finish(self):
  k=self.s.submit(job());self.s.claim(lambda _:True);self.s.finish(k,'COMPLETED','OK',{'http_status':200});self.assertEqual(self.s.get(k)['answer'],'OK');self.assertEqual(self.s.get(k)['state'],'COMPLETED')
 def test_invalid_job(self):self.assertRaises(ProbeError,self.s.submit,job()|{'project':'../P'})
class ZipTests(unittest.TestCase):
 def setUp(self):self.wf=workflow((ROOT/'workflow_v74.zip').read_bytes())
 def test_workflow(self):self.assertIn('AUTO_CINEMA_HF05.md',self.wf)
 def test_workflow_bad_hash(self):self.assertRaises(ProbeError,workflow,zipbytes({'a.md':'x','SHA256SUMS.txt':'0'*64+'  a.md'}))
 def test_zip_traversal(self):self.assertRaises(ProbeError,read_zip,zipbytes({'../evil.md':'bad'}))
 def test_zip_case_duplicate(self):self.assertRaises(ProbeError,read_zip,zipbytes({'A.md':'A','a.md':'B'}))
 def test_zip_executable(self):self.assertRaises(ProbeError,read_zip,zipbytes({'run.py':'pass'}))
 def test_bad_json(self):self.assertRaises(ValueError,parse,'{"x":1,"x":2}')
 def test_nan(self):self.assertRaises(ValueError,parse,'{"x":NaN}')
 def test_manifest(self):
  raw,m,t=req();self.assertEqual(verify_manifest(read_zip(raw))['request_id'],'R1')
 def test_manifest_tamper(self):
  raw,_,_=req();f=read_zip(raw);f['task.json']=b'{}';self.assertRaises(ProbeError,verify_manifest,f)
 def test_request_prompt(self):
  raw,m,t=req();meta,task,p=request_prompt(raw,self.wf);self.assertEqual(meta['project_id'],'P1');self.assertIn('AUTO_CINEMA_HF05',p)
 def test_repair_draft(self):
  raw,m,t=req(True);meta,task,p=request_prompt(raw,self.wf);r=t|{'new_prompt':'Continue: Xin chao','reason':'Fix action'};z=draft_zip(dump({'files':{'repair.json':r}}),meta,task);self.assertEqual(verify_manifest(read_zip(z))['package_type'],'REPAIR_RESULT')
 def test_repair_locked_dialogue(self):
  raw,m,t=req(True);meta,task,p=request_prompt(raw,self.wf);r=t|{'new_prompt':'Changed speech','reason':'Fix action'};self.assertRaises(ProbeError,draft_zip,dump({'files':{'repair.json':r}}),meta,task)
 def test_repair_identity(self):
  raw,m,t=req(True);meta,task,p=request_prompt(raw,self.wf);r=t|{'shot_id':'X','new_prompt':'Xin chao','reason':'Fix action'};self.assertRaises(ProbeError,draft_zip,dump({'files':{'repair.json':r}}),meta,task)
 def test_incomplete(self):
  raw,m,t=req();self.assertRaises(ProbeError,draft_zip,'{"incomplete":"missing"}',m,t)
 def test_result_file_map(self):
  raw,m,t=req();self.assertRaises(ProbeError,draft_zip,'{"files":{"evil.py":"x"}}',m,t)
class GatewayTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.e=Engine(Path(self.tmp.name));self.s=Server(self.e,0)
 def tearDown(self):self.s.close();self.e.stop.set();self.e.thread.join(2);self.tmp.cleanup()
 def call(self,path,body=None,key=True):
  h={'Authorization':'Bearer '+self.s.key} if key else {};d=None
  if body is not None:h['Content-Type']='application/json';d=dump(body).encode()
  r=urllib.request.Request('http://127.0.0.1:'+str(self.s.port)+path,data=d,headers=h)
  try:
   with urllib.request.urlopen(r,timeout=3) as x:return x.status,json.loads(x.read())
  except urllib.error.HTTPError as x:return x.code,json.loads(x.read())
 def test_api_auth(self):self.assertEqual(self.call('/health',key=False)[0],401);self.assertEqual(self.call('/health')[0],200)
 def test_api_opt_in(self):self.assertEqual(self.call('/jobs',job())[1]['error'],'API_SUBMISSION_NOT_ENABLED')
 def test_queue_paused(self):self.e.api_allowed=True;self.assertEqual(self.call('/jobs',job())[1]['error'],'QUEUE_PAUSED')
 def test_model_discovery(self):
  self.e.api_allowed=True;self.e.resume();self.assertEqual(self.call('/jobs',job())[1]['error'],'MODEL_NOT_DISCOVERED')
 def test_api_job(self):
  self.e.api_allowed=True;self.e.resume();
  with patch.object(self.e.accounts,'getmodels',return_value=[('m1','M1')]),patch.object(self.e.accounts,'connected',return_value=False):
   status,b=self.call('/jobs',job());self.assertEqual(status,202);self.assertEqual(self.call('/jobs/'+b['job_id'])[1]['state'],'QUEUED');self.assertEqual(self.call('/jobs/'+b['job_id']+'/cancel',{})[1],{'cancel_requested':True})
 def test_limit_pause(self):
  with patch.object(self.e.accounts,'getmodels',return_value=[('m1','M1')]),patch.object(self.e.accounts,'connected',return_value=True),patch.object(self.e.accounts,'reserve'),patch.object(self.e.accounts,'release'),patch.object(self.e.accounts,'token',return_value='fake'),patch('gateway.inference',side_effect=ProbeError('subscription_sharing_usage_limit_exceeded',429)):
   k=self.e.submit(job());self.e.resume();deadline=time.monotonic()+3
   while self.e.store.get(k)['state'] in ('QUEUED','RUNNING') and time.monotonic()<deadline:time.sleep(.02)
   self.assertEqual(self.e.store.get(k)['state'],'FAILED');self.assertTrue(self.e.pause.is_set());self.assertEqual(self.e.reason,'USAGE_LIMIT_REVIEW')
 def test_diagnostics_redacted(self):
  k=self.e.store.submit(job()|{'prompt':'SECRET_TEXT'});self.e.store.claim(lambda _:True);self.e.store.finish(k,'COMPLETED','PRIVATE_OUTPUT',{'http_status':200,'request_id':'private'});d=dump(self.e.diagnostics());self.assertNotIn('SECRET_TEXT',d);self.assertNotIn('PRIVATE_OUTPUT',d);self.assertNotIn('request_id',d)
 def test_credentials_scope(self):
  self.assertRaises(ProbeError,Accounts.creds,{'access_token':'x','token_type':'Bearer','expires_in':3600,'scope':'openid'})
 def test_credentials_refresh_replacement(self):
  self.assertRaises(ProbeError,Accounts.creds,{'access_token':'x','token_type':'Bearer','expires_in':3600},{'scope':'resource.invoke chatgpt.tokens.use.direct','refresh':'r'})
class InferenceTests(unittest.TestCase):
 def run_events(self,events,mode='MISSING_OR_EMPTY'):
  from unittest.mock import MagicMock
  r=MagicMock(); r.__enter__.return_value=r
  diag={}
  def metadata(resp,d):d.update(http_status=200,content_type_mode=mode)
  with patch('gateway.auth.remote',return_value=r,create=True),patch('gateway.response_metadata',side_effect=metadata),patch('gateway.sse_events',return_value=iter(events)),patch('gateway.check_time'):
   out=inference('fake','m1','Hello','default',threading.Event(),diag)
  return out,diag
 def completed(self,answer='OK'):
  return {'type':'response.completed','response':{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':answer}]}]}}
 def test_missing_mime_completed(self):
  a,d=self.run_events([{'type':'response.output_text.delta','delta':'OK'},self.completed()]);self.assertEqual(a,'OK');self.assertTrue(d['response_completed'])
 def test_explicit_non_sse(self):self.assertRaises(ProbeError,self.run_events,[self.completed()],'NON_SSE_HEADER')
 def test_no_completion(self):self.assertRaises(ProbeError,self.run_events,[{'type':'response.output_text.delta','delta':'OK'}])
 def test_delta_mismatch(self):self.assertRaises(ProbeError,self.run_events,[{'type':'response.output_text.delta','delta':'WRONG'},self.completed()])
class HF10Tests(unittest.TestCase):
 def test_master_instruction(self):
  raw,_,_=req();_,_,p=request_prompt(raw,workflow((ROOT/'workflow_v75.zip').read_bytes()));self.assertIn('MASTER LOCK CONTRACT',p);self.assertIn('required_locked_asset_keys',p)
 def test_one_repair_child(self):
  with tempfile.TemporaryDirectory() as tmp:
   e=Engine(Path(tmp))
   try:
    _,meta,task=req();parent=e.store.submit(job()|{'kind':'MOVIE_DRAFT','meta':{'manifest':meta,'task':task}});e.store.claim(lambda _:True);e.store.finish(parent,'REVIEW_REQUIRED','draft',{})
    with patch.object(e.accounts,'getmodels',return_value=[('m1','M1')]):
     a=e.repair(parent,'Missing master');self.assertEqual(a,e.repair(parent,'Missing master'));self.assertEqual(parse(e.store.get(a)['meta'])['manifest'],meta);self.assertEqual(e.store.get(a)['account'],'A1');self.assertEqual(e.monitor(parent)['output'],'draft')
     e.store.claim(lambda _:True);e.store.finish(a,'REVIEW_REQUIRED','draft2',{});self.assertRaises(ProbeError,e.repair,a,'Still invalid')
   finally:e.stop.set();e.thread.join(2)
 def test_stream_only_output(self):
  from unittest.mock import MagicMock
  response=MagicMock();response.__enter__.return_value=response;seen=[];diag={}
  events=[{'type':'response.reasoning_summary_text.delta','delta':'PRIVATE_REASONING'},{'type':'response.output_text.delta','delta':'OK'},{'type':'response.completed','response':{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'OK'}]}]}}]
  with patch('gateway.auth.remote',return_value=response),patch('gateway.response_metadata',side_effect=lambda r,d:d.update(http_status=200,content_type_mode='MISSING_OR_EMPTY')),patch('gateway.sse_events',return_value=iter(events)),patch('gateway.check_time'):
   self.assertEqual(inference('fake','m1','Hello','default',threading.Event(),diag,live=lambda chunks,d:seen.append(''.join(chunks))),'OK')
  self.assertNotIn('PRIVATE_REASONING',''.join(seen));self.assertIn('OK',seen)
if __name__=='__main__':unittest.main()
