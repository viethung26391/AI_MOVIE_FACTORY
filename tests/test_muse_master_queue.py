"""Master diagnostics/queue: no live generation or credits used."""
import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch,DEFAULT
from app import muse_master_live as m, muse_master_queue as q, muse_direct_connection as d, muse_auto_production as auto
from app import muse_movie_pilot as pilot

class MasterQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p={"masterAssets":[{"name":"CHAR_001","category":"character","prompt":"Original prompt"},{"name":"PROP_001","category":"prop","prompt":"Object prompt"}]}
        self.aspect="16:9"
        self.root=Path(self.tmp.name).resolve()/("muse-direct-"+pilot.digest({"project":self.p,"aspect":self.aspect})[:24])
        self.root.mkdir()
        self.sdk=Mock();self.sdk.from_saved.return_value.discover.return_value={"providers":{"muse":{"state":"MODELS_REACHABLE"}}}
        self.send=Mock(return_value={"state":"started","job":"job1","account_id":"Muse1"})
        self.patcher=patch.object(pilot,"load_sdk",return_value=(self.sdk,Mock(return_value={}),self.send))
        self.patcher.start();self.addCleanup(self.patcher.stop)
    def add(self,name="CHAR_001",action="master_submit",**extra):
        return q.enqueue(self.root,self.p,self.aspect,{"asset":name,"action":action,"approve":True,**extra},pilot)
    def test_windows_replace_retries_without_new_provider_request(self):
        self.add()
        original=q.post.os.replace
        error=PermissionError("simulated sharing denial")
        error.winerror=5
        with patch.object(q.post.os,"replace",side_effect=[error,error,DEFAULT],wraps=original) as replace, patch("time.sleep") as sleep:
            q.control(self.root,"master_queue_pause")
        self.assertEqual(replace.call_count,3)
        self.assertEqual(sleep.call_count,2)
        self.assertFalse(q.read(self.root)["running"])
        self.send.assert_not_called()
    def test_persistent_windows_denial_keeps_old_checkpoint(self):
        self.add()
        before=(self.root/q.QUEUE).read_bytes()
        error=PermissionError("simulated sharing denial");error.winerror=5
        with patch.object(q.post.os,"replace",side_effect=error) as replace,patch("time.sleep"):
            with self.assertRaises(PermissionError):q.control(self.root,"master_queue_pause")
        self.assertEqual(replace.call_count,9)
        self.assertEqual((self.root/q.QUEUE).read_bytes(),before)
        self.send.assert_not_called()
    def test_queue_capacity_pause_and_duplicate(self):
        self.assertEqual(self.add()["state"],"QUEUED")
        self.add("PROP_001")
        self.send.assert_not_called()
        with self.assertRaises(ValueError):self.add()
        self.assertFalse(q.dispatch(self.root,pilot,0))
        q.control(self.root,"master_queue_pause")
        self.assertFalse(q.dispatch(self.root,pilot,2))
        self.send.assert_not_called()
        q.control(self.root,"master_queue_resume")
        self.assertTrue(q.dispatch(self.root,pilot,2))
        self.send.assert_called_once()
        self.assertEqual(q.overlay(self.root,m.jobs(self.root))["PROP_001"]["state"],"QUEUED")
        self.assertTrue(q.dispatch(self.root,pilot,1))
        self.assertEqual(self.send.call_count,2)
        self.assertFalse(q.dispatch(self.root,pilot,1))
    def test_unverified_never_resend(self):
        self.add()
        self.send.side_effect=d.DiagnosticError("TIMEOUT")
        q.dispatch(self.root,pilot,1)
        j=m.jobs(self.root)["CHAR_001"]
        self.assertEqual(j["state"],"SUBMISSION_UNVERIFIED")
        self.assertEqual(j["diagnostic_code"],"TIMEOUT")
        self.assertIn("started_at",j)
        with self.assertRaises(ValueError):self.add()
        with self.assertRaises(ValueError):self.add(action="master_regenerate",expected_task=j["task"])
        self.assertFalse(q.dispatch(self.root,pilot,1))
        self.send.assert_called_once()
    def test_crash_checkpoint_no_submit(self):
        self.add()
        saved=q.read(self.root);saved["items"]["CHAR_001"]["state"]="DISPATCHING";q.write(self.root,saved)
        self.assertFalse(q.dispatch(self.root,pilot,1))
        self.assertEqual(q.read(self.root)["items"]["CHAR_001"]["state"],"UNVERIFIED")
        with self.assertRaises(ValueError):self.add()
        self.send.assert_not_called()
    def test_failed_diagnostic_and_recheck(self):
        self.add();self.send.return_value={"state":"failed","job":"job1","diagnostic_code":"QUOTA_OR_CREDIT"}
        q.dispatch(self.root,pilot,1)
        j=m.jobs(self.root)["CHAR_001"]
        self.assertEqual(j["diagnostic_code"],"QUOTA_OR_CREDIT")
        self.assertIn("finished_at",j)
        (self.root/(j["task"]+".direct.receipt.json")).write_text(json.dumps({"task":j["task"],"kind":"image","job":"job1","manifest":{}}))
        with patch.object(d.Direct,"from_saved",return_value=Mock()),patch.object(d,"execute",return_value={"state":"failed","job":"job1","account_id":"Muse1","diagnostic_code":"CONTENT_POLICY"}) as check:
            m.observe(self.root,m.jobs(self.root),"CHAR_001",pilot,diagnose=True)
            self.assertEqual(check.call_args.args[-1],"status")
        self.assertEqual(m.jobs(self.root)["CHAR_001"]["diagnostic_code"],"CONTENT_POLICY")
        self.send.assert_called_once()
    def test_shared_limit_and_safe_codes(self):
        pool={"state":"OBSERVED","accounts":[{"busy":False,"state":"SESSION_OK_RECORDED","cooldown_remaining_sec":0,"job_id":None} for _ in range(15)]}
        self.assertEqual(auto.dispatch_capacity(pool,14)["capacity"],1)
        self.assertEqual(auto.dispatch_capacity(pool,15)["capacity"],0)
        self.assertEqual(d.diagnostic_code("HTTP 429: secret-token-data"),"HTTP_429")
        self.assertEqual(d.provider_diagnostic({"error":{"code":"quota_exceeded","message":"private"},"gateway_raw":{}}),"QUOTA_OR_CREDIT")
        self.assertEqual(d.diagnostic_code("arbitrary private data"),"PROVIDER_REASON_UNKNOWN")
        self.assertEqual(d.diagnostic_code("这条视频我这次做不出来"),"PROVIDER_DECLINED")
        self.assertFalse(auto.retryable({"state":"FAILED","diagnostic_code":"PROVIDER_DECLINED"}))
    def test_preflight_failure_retries_without_submission(self):
        self.add()
        self.sdk.from_saved.return_value.discover.return_value={"providers":{"muse":{"state":"UNREACHABLE"}}}
        q.dispatch(self.root,pilot,1)
        self.send.assert_not_called()
        self.assertFalse(m.jobs(self.root))
        self.assertEqual(q.read(self.root)["items"]["CHAR_001"]["state"],"BLOCKED")
        q.reconcile(self.root,pilot)
        item=q.read(self.root)["items"]["CHAR_001"]
        self.assertEqual((item["state"],item["retry_count"]),("QUEUED",1))
        self.assertFalse(q.dispatch(self.root,pilot,1))
        self.sdk.from_saved.return_value.discover.return_value={"providers":{"muse":{"state":"MODELS_REACHABLE"}}}
        with patch.object(q.time,"time",return_value=item["retry_at"]+1):q.dispatch(self.root,pilot,1)
        self.send.assert_called_once()
    def test_local_reservation_failure_retries_new_task(self):
        self.add()
        batch=Mock();batch.reserve.side_effect=RuntimeError("local reserve failed")
        q.dispatch(self.root,pilot,1,batch=batch)
        self.send.assert_not_called()
        j=m.jobs(self.root)["CHAR_001"]
        self.assertEqual(j["submission_state"],"NOT_SENT")
        self.assertEqual(j["state"],"FAILED")
        self.assertFalse((self.root/(j["task"]+".direct.receipt.json")).exists())
        q.reconcile(self.root,pilot)
        item=q.read(self.root)["items"]["CHAR_001"]
        self.assertEqual((item["action"],item["state"],item["retry_count"]),("master_regenerate","QUEUED",1))
        with patch.object(q.time,"time",return_value=item["retry_at"]+1):q.dispatch(self.root,pilot,1)
        self.send.assert_called_once()
        self.assertNotEqual(m.jobs(self.root)["CHAR_001"]["task"],j["task"])
        self.assertTrue((self.root/(j["task"]+".submit.json")).exists())
    def test_unverified_only_retries_after_confirmed_failure(self):
        self.add()
        self.send.side_effect=d.DiagnosticError("TIMEOUT")
        q.dispatch(self.root,pilot,1);q.reconcile(self.root,pilot)
        self.assertEqual(q.read(self.root)["items"]["CHAR_001"]["state"],"UNVERIFIED")
        q.reconcile(self.root,pilot)
        self.assertEqual(q.read(self.root)["items"]["CHAR_001"]["state"],"UNVERIFIED")
        j=m.jobs(self.root);j["CHAR_001"].update(state="FAILED",provider_state="failed",diagnostic_code="HTTP_503")
        m.save_jobs(self.root,j)
        q.reconcile(self.root,pilot)
        self.assertEqual(q.read(self.root)["items"]["CHAR_001"]["state"],"QUEUED")
        self.send.assert_called_once()
if __name__=="__main__":unittest.main()
