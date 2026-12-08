"""No-credit Master lifecycle tests; mocked Muse provider."""
import hashlib,json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from app import muse_master_live as m, muse_direct_connection as d
from app import muse_movie_pilot as pilot

class MasterLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.project="muse-direct-test"
        self.asset={"assetId":"char_001","name":"Pip","category":"character","prompt":"test image"}
        self.data={"project":{"masterAssets":[self.asset]},"asset":"Pip","approve":True}
        self.center=Mock()
        self.center.discover.return_value={"providers":{"muse":{"state":"MODELS_REACHABLE"}}}
        self.direct=Mock();self.direct.from_saved.return_value=self.center
        self.execute=Mock(return_value={"state":"started","job":"job-test","account_id":"muse01"})
        self.manifest=Mock(return_value={})
        self.sdk=patch.object(pilot,"load_sdk",return_value=(self.direct,self.manifest,self.execute))
        self.sdk.start();self.addCleanup(self.sdk.stop)
    def call(self,action,**extra):
        return m.process({**self.data,"action":action,**extra},self.root,self.project,pilot)
    def test_master_uses_project_aspect_without_rewriting_prompt(self):
        self.call("master_submit",aspect="9:16")
        self.assertEqual(self.manifest.call_args.kwargs["size"],"9:16")
        self.assertEqual(self.manifest.call_args.args[5],"test image")
    def test_direct_image_submit_uses_manifest_aspect(self):
        task="master-"+"a"*40
        client=Mock()
        client.base="http://127.0.0.1:19610"
        client.image.return_value={"jobid":"job-vertical","status":"started"}
        manifest=d.make_manifest("movie",self.project,self.root,task,"image","Original prompt",[],size="9:16")
        d.execute(d.Direct(client),self.root,manifest,task,"submit",allow_generation=True)
        client.image.assert_called_once_with("Original prompt",references=[],size="9:16",idempotency_key=task)
        receipt=json.loads((self.root/(task+".direct.receipt.json")).read_text())
        self.assertEqual(receipt["manifest"]["size"],"9:16")
    def test_submit_once(self):
        a=self.call("master_submit")
        self.assertEqual(a["job"]["version"],1)
        self.assertEqual(a["state"],"PROCESSING")
        with self.assertRaises(ValueError):self.call("master_submit")
        with self.assertRaises(ValueError):self.call("master_regenerate")
        self.assertEqual(self.execute.call_count,1)
    def test_ambiguous_never_regenerate(self):
        self.execute.side_effect=RuntimeError()
        self.assertEqual(self.call("master_submit")["state"],"SUBMISSION_UNVERIFIED")
        with self.assertRaises(ValueError):self.call("master_regenerate")
        self.assertEqual(self.execute.call_count,1)
    def test_regenerate_failed(self):
        self.execute.return_value={"state":"failed","job":"job-1"}
        a=self.call("master_submit")
        b=self.call("master_regenerate")
        self.assertEqual(b["job"]["version"],2)
        self.assertNotEqual(a["job"]["task"],b["job"]["task"])
        self.assertTrue((self.root/(a["job"]["task"]+".submit.json")).is_file())
    def test_auto_collect_existing_receipt(self):
        a=self.call("master_submit")["job"]
        task=a["task"]
        (self.root/(task+".direct.receipt.json")).write_text(json.dumps({"task":task,"kind":"image","job":"job-test","manifest":{}}))
        image={"kind":"image","decoded":True,"relative_path":"test.png","sha256":"abc"}
        with patch.object(d.Direct,"from_saved",return_value=self.center),patch.object(d,"execute",side_effect=[{"state":"completed","job":"job-test","account_id":"muse01"},image]) as read_only,patch.object(m,"checked_image"):
            m.observe(self.root,m.jobs(self.root),"Pip",pilot)
            self.assertEqual([x.args[-1] for x in read_only.call_args_list],["status","collect"])
            self.assertEqual(m.read(self.root)["Pip"]["path"],"test.png")
            self.assertEqual(m.jobs(self.root)["Pip"]["state"],"MEDIA_VERIFIED")
            self.call("master_approve",review=True)
            with self.assertRaises(ValueError):self.call("master_regenerate")
        self.assertEqual(self.execute.call_count,1)
    def test_stale_batch_review_and_regeneration_blocked(self):
        self.execute.return_value={"state":"failed","job":"job-1"}
        j=self.call("master_submit")["job"]
        with self.assertRaisesRegex(ValueError,"version changed"):
            self.call("master_regenerate",expected_task="wrong-task")
        self.assertEqual(self.execute.call_count,1)
        self.call("master_regenerate",expected_task=j["task"])
        self.assertEqual(self.execute.call_count,2)
    def test_batch_review_hash_guard(self):
        j=self.call("master_submit")["job"]
        index=m.jobs(self.root)
        index["Pip"]["state"]="MEDIA_VERIFIED"
        m.save_jobs(self.root,index)
        m.write(self.root,{"Pip":{"task":j["task"],"sha256":"actual","approved":False}})
        with self.assertRaisesRegex(ValueError,"image changed"):
            self.call("master_approve",review=True,expected_task=j["task"],expected_sha256="old")
        self.assertFalse(m.read(self.root)["Pip"]["approved"])
    def test_legacy_task_stable(self):
        task=m.task_for(self.project,"Pip","test image",pilot)
        expected="master-"+pilot.digest({"project":self.project,"asset":"Pip","prompt":"test image"})[:40]
        self.assertEqual(task,expected)
    def test_pool_only_observed_values(self):
        fake=Mock();fake.pool_health.return_value={"accounts":[{"account_id":"muse01","busy":True,"state":"READY","job_id":"job-test","secret":"hidden"},{"account_id":"muse02","busy":"unknown","state":"UNKNOWN"}]}
        with patch.object(d,"_config",fake):
            r=d.pool_snapshot()
        self.assertEqual(r["state"],"OBSERVED")
        self.assertTrue(r["accounts"][0]["busy"])
        self.assertIsNone(r["accounts"][1]["busy"])
        self.assertNotIn("hidden",str(r))

if __name__=="__main__":unittest.main()
