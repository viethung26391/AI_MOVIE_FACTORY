import io,json,threading,time,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import stream_probe as sp
from gateway import Engine,inference
from gateway_core import Store,ProbeError

def event(obj):return b'data: '+json.dumps(obj,separators=(',',':')).encode()+b'\n\n'
def complete(text):return {'type':'response.completed','response':{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':text}]}]}}
def read(raw,diag=None):return list(sp.sse_events(io.BytesIO(raw),threading.Event(),time.monotonic()+20,diag))
class StreamTests(unittest.TestCase):
 def test_large_legacy_total(self):
  raw=event({'type':'response.progress','padding':'a'*900000})*10+event(complete('OK'));d={};self.assertGreater(len(raw),8000000);self.assertEqual(read(raw,d)[-1]['type'],'response.completed');self.assertEqual(d['stream_bytes_read'],len(raw))
 def test_large_legacy_line(self):
  d={};self.assertEqual(len(read(event({'type':'response.progress','padding':'a'*2000000}),d)),1);self.assertGreater(d['stream_max_line_bytes'],1000000)
 def test_line_cap(self):
  d={}
  with patch.object(sp,'MAX_SSE_LINE',100):
   with self.assertRaisesRegex(ProbeError,'STREAM_TOO_LARGE'):read(event({'type':'x','text':'a'*200}),d)
  self.assertEqual(d['stream_limit_kind'],'LINE');self.assertEqual(d['stream_bytes_read'],101)
 def test_total_cap(self):
  d={}
  with patch.object(sp,'MAX_SSE_STREAM',100):
   with self.assertRaisesRegex(ProbeError,'STREAM_TOO_LARGE'):read(event({'type':'x','text':'a'*35})*3,d)
  self.assertEqual(d['stream_limit_kind'],'TOTAL')
 def test_event_cap(self):
  d={}
  with patch.object(sp,'MAX_SSE_EVENT',50):
   with self.assertRaisesRegex(ProbeError,'STREAM_TOO_LARGE'):read(b'data: '+b'x'*30+b'\ndata: '+b'y'*30+b'\n\n',d)
  self.assertEqual(d['stream_limit_kind'],'EVENT')
 def test_truncated(self):
  with self.assertRaisesRegex(ProbeError,'STREAM_TRUNCATED'):read(b'data: {"type":"response.completed"}\n')
 def test_malformed(self):
  with self.assertRaisesRegex(ProbeError,'INVALID_STREAM_JSON'):read(b'data: garbage\n\n')
 def run_stream(self,raw,spool,diag):
  with patch('gateway.auth.remote',return_value=io.BytesIO(raw)),patch('gateway.response_metadata',side_effect=lambda r,d:d.update(http_status=200,content_type_mode='MISSING_OR_EMPTY')):
   return inference('fake','m','p','high',threading.Event(),diag,partial=spool)
 def test_spool_public_only(self):
  spool=io.BytesIO();d={};raw=event({'type':'response.reasoning_summary_text.delta','delta':'INTERNAL'})+event({'type':'response.output_text.delta','delta':'café'})+event(complete('café'));self.assertEqual(self.run_stream(raw,spool,d),'café');self.assertEqual(spool.getvalue(),'café'.encode());self.assertTrue(d['response_completed'])
 def test_spool_partial_on_limit(self):
  spool=io.BytesIO();d={};raw=event({'type':'response.output_text.delta','delta':'draft text'})+event({'type':'response.progress','padding':'a'*1000})
  with patch.object(sp,'MAX_SSE_LINE',200):
   with self.assertRaisesRegex(ProbeError,'STREAM_TOO_LARGE'):self.run_stream(raw,spool,d)
  self.assertEqual(spool.getvalue(),b'draft text');self.assertNotIn('response_completed',d)
 def test_bound_public_text(self):
  spool=io.BytesIO();d={};raw=event({'type':'response.output_text.delta','delta':'1234'})+event({'type':'response.output_text.delta','delta':'5678'})
  with patch('gateway.MAX_PUBLIC_OUTPUT_BYTES',5):
   with self.assertRaisesRegex(ProbeError,'EMPTY_OR_OVERSIZE_RESPONSE'):self.run_stream(raw,spool,d)
  self.assertEqual(spool.getvalue(),b'1234')
 def test_failed_job_partial_never_draft(self):
  with tempfile.TemporaryDirectory() as tmp:
   e=Engine(Path(tmp))
   try:
    jid=e.store.submit({'idem':'test','account':'A','project':'P','model':'M','prompt':'P','kind':'MOVIE_DRAFT'});e.store.claim(lambda _:True);e.partial_path(jid).write_bytes(b'{"files":');e.store.finish(jid,'FAILED',None,{'stream_limit_kind':'TOTAL','stream_bytes_read':9000000},'STREAM_TOO_LARGE');view=e.monitor(jid);self.assertTrue(view['partial']);self.assertEqual(view['output'],'{"files":');self.assertEqual(view['state'],'FAILED');self.assertIsNone(e.store.get(jid)['artifact']);self.assertIsNone(e.store.claim(lambda _:True));self.assertNotIn('files',str(e.diagnostics()))
   finally:e.stop.set();e.thread.join(2)
   e=Engine(Path(tmp))
   try:self.assertEqual(e.monitor(jid)['output'],'{"files":');self.assertEqual(e.monitor(jid)['state'],'FAILED')
   finally:e.stop.set();e.thread.join(2)
 def test_list_metadata(self):
  with tempfile.TemporaryDirectory() as tmp:
   s=Store(Path(tmp)/'jobs.sqlite');base={'idem':'1','account':'A','project':'P','model':'M','prompt':'private content','effort':'high'};s.submit(base|{'kind':'MOVIE_DRAFT'});s.submit(base|{'idem':'2','prompt':'Start\nTASK: DIRECTION_FIX\nprivate content'});s.submit(base|{'idem':'3','kind':'MOVIE_DRAFT','meta':{'repair_parent':'x'}});rows=s.list();self.assertEqual({r['task'] for r in rows},{'SCREENPLAY','DIRECTION_FIX','SCRIPT_REPAIR'});self.assertTrue(all(r['effort']=='high' for r in rows));self.assertNotIn('private content',str(rows))
