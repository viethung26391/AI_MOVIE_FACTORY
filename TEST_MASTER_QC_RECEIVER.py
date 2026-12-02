"""Isolated fixtures: use the exact staged collector; no browser or AI requests."""
import sys,json,unittest,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv.pop(1)).resolve()))
import hf15_response as c
SHA='a'*64
MARKER='HF15_FIX02_'+'b'*32
URL='https://muse.ai/thread/01234567-1234-4321-1234-0123456789ab'
CTX={'project_id':'MOV_X','slot_id':'SLOT_X','role':'master','candidate_sha256':SHA,'parent_asset_ids':{},'prompt':'image','description':'robot','name':'robot','negative_prompt':''}
PROMPT='Review actual attached image or labeled comparison. Return JSON only: candidate_sha256 (echo supplied candidate ID), decision USE, REPAIR or UNCERTAIN, reason. USE only if suitable for its actual role; REPAIR for concrete significant defect; UNCERTAIN if evidence insufficient. Do not claim human approval.\n'+json.dumps(CTX)
REPORT={'candidate_sha256':SHA,'decision':'REPAIR','reason':'Extra scratch visible on right shoulder.'}
class Clock:
    def __init__(self):self.n=0
    def __call__(self):return self.n
    def sleep(self,n):self.n+=n
class Engine:
    def __init__(self,texts,*,url=URL,approval='',stop=False,links=()):
        self.s={'users':1,'lastUser':MARKER,'thread':url,'texts':list(texts),'links':list(links),'audio':[],'stop':stop,'approval':approval};self.sent=[];self.claimed=[]
    def _composer_unsent(self):return ''
    def _send(self,prompt,single_attempt=False):
        assert single_attempt and self.claimed
        self.sent.append(prompt);self.s=dict(self.s,users=self.s['users']+1,lastUser=prompt,texts=[json.dumps(REPORT)],links=[])
class Tests(unittest.TestCase):
    def setUp(self):self.orig=c.snapshot;c.snapshot=lambda e:dict(e.s)
    def tearDown(self):c.snapshot=self.orig
    def run_collect(self,e,**kw):
        clk=Clock()
        def progress(**x):
            if x.get('stage')=='CORRECTING_JSON':e.claimed.extend(x['master_turn_claims'])
        return c.collect(e,PROMPT,'ANALYSIS',MARKER,0,progress,timeout=60,clock=clk,sleep=clk.sleep,**kw)
    def test_legacy_and_wrapped_contract(self):
        for p in (PROMPT,'ROLE: Review\nAPPROVED REQUEST:\n'+PROMPT+'\nUFS SOURCE REFERENCE:\n{}\nOUTPUT: direct'):
            exp=c.expected(p,'ANALYSIS');self.assertEqual(exp['kind'],'master');self.assertTrue(c.valid(REPORT,exp));self.assertFalse(c.valid(dict(REPORT,candidate_sha256='c'*64),exp));self.assertFalse(c.valid(dict(REPORT,approved=True),exp));self.assertIn('directly in the chat',c.instructions(p,'ANALYSIS',MARKER))
    def test_valid_existing_report_no_send(self):
        e=Engine([json.dumps(REPORT)]);text,arts=self.run_collect(e,expected_thread=URL,prior_corrections=1);self.assertEqual(json.loads(text),REPORT);self.assertEqual(json.loads(arts[0][0]),REPORT);self.assertEqual(e.sent,[])
    def test_confirmation_same_thread(self):
        e=Engine(['Please confirm before I return the complete JSON report.']);text,_=self.run_collect(e,expected_thread=URL,prior_corrections=1);self.assertEqual(json.loads(text),REPORT);self.assertEqual(len(e.sent),1);self.assertIn(MARKER,e.sent[0]);self.assertEqual(len(e.claimed),1)
    def test_vietnamese_confirmation(self):
        e=Engine(['Bạn xác nhận để tôi trả báo cáo JSON nhé?']);self.run_collect(e);self.assertEqual(len(e.sent),1)
    def test_chinese_confirmation(self):
        e=Engine(['请确认是否返回完整报告？']);self.run_collect(e);self.assertEqual(len(e.sent),1)
    def test_permission_never_approved(self):
        e=Engine(['Please confirm before I return the JSON report.'],approval='example.com');self.assertRaisesRegex(RuntimeError,'USER_APPROVAL_TIMEOUT',self.run_collect,e);self.assertFalse(e.sent)
    def test_refusal_never_sent(self):
        e=Engine(['I cannot return the JSON report. Please confirm?']);self.assertRaisesRegex(RuntimeError,'MASTER_REFUSAL',self.run_collect,e);self.assertFalse(e.sent)
    def test_wrong_thread_never_sent(self):
        e=Engine(['Return the report?'],url=URL+'a');self.assertRaisesRegex(RuntimeError,'TIMEOUT',self.run_collect,e,expected_thread=URL);self.assertFalse(e.sent)
    def test_conflicting_reports_never_choose(self):
        e=Engine([json.dumps(REPORT),json.dumps(dict(REPORT,decision='USE'))]);self.assertRaisesRegex(RuntimeError,'CONFLICTING_REPORTS',self.run_collect,e);self.assertFalse(e.sent)
    def test_budget_exhausted_no_send(self):
        e=Engine(['Please confirm JSON report?']);self.assertRaisesRegex(RuntimeError,'TIMEOUT',self.run_collect,e,prior_corrections=2);self.assertFalse(e.sent)
    def test_unknown_claim_not_replayed(self):
        e=Engine(['Please confirm report?']);claim={'response_sha256':'a'*64,'marker':'MASTER_FOLLOWUP_'+'c'*32};self.assertRaisesRegex(RuntimeError,'TIMEOUT',self.run_collect,e,prior_corrections=1,prior_claims=[claim]);self.assertFalse(e.sent)
    def test_non_master_legacy(self):
        exp=c.expected('plain','ANALYSIS');self.assertNotIn('kind',exp);self.assertFalse(c.valid(REPORT,exp))
    def test_durable_claim_failure_prevents_send(self):
        e=Engine(['Return JSON report?']);clk=Clock()
        def fail(**x):
            if x.get('stage')=='CORRECTING_JSON':raise RuntimeError('DISK')
        self.assertRaisesRegex(RuntimeError,'DISK',c.collect,e,PROMPT,'ANALYSIS',MARKER,0,fail,timeout=60,clock=clk,sleep=clk.sleep);self.assertFalse(e.sent)
    def test_json_file_existing(self):
        e=Engine([],links=['https://muse.ai/report.json']);orig=c.fetch
        c.fetch=lambda *_:(json.dumps(REPORT).encode(),'application/json')
        try:text,_=self.run_collect(e);self.assertEqual(json.loads(text),REPORT);self.assertFalse(e.sent)
        finally:c.fetch=orig
if __name__=='__main__':unittest.main(verbosity=2)
