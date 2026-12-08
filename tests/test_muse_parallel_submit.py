"""No-credit tests: real thread overlap, bounded slots, retry policy and persistence."""
import threading, unittest, tempfile, time
from pathlib import Path
from unittest.mock import Mock, patch
from app import muse_parallel_submit as parallel, muse_direct_connection as direct
from app import muse_auto_production as auto, muse_shot_cards as cards, muse_movie_pilot as pilot, muse_master_queue as mq, muse_master_live as master

class ParallelTests(unittest.TestCase):
    def test_concurrent_requests_and_serial_commit(self):
        barrier=threading.Barrier(3)
        clients=[Mock() for _ in range(3)]
        parent=Mock();parent.fork.side_effect=clients
        batch=parallel.Batch(3);finished=[]
        owner=threading.get_ident()
        def send(center,root,manifest,task,**kwargs):
            barrier.wait(timeout=5)
            return {"state":"started","job":task}
        def finish(result,error):
            self.assertEqual(threading.get_ident(),owner);self.assertIsNone(error)
            finished.append(result["job"])
        for i in range(3):batch.reserve(direct.Direct(parent),None,{},str(i),send,finish)
        with self.assertRaises(ValueError):batch.reserve(direct.Direct(parent),None,{},"overflow",send,finish)
        self.assertEqual(batch.run(),3);self.assertEqual(finished,["0","1","2"])
        self.assertEqual(batch.run(),0)
        for c in clients:c.session.close.assert_called_once()
    def test_failed_request_not_replayed(self):
        parent=Mock();parent.fork.return_value=Mock()
        b=parallel.Batch(1);send=Mock(side_effect=TimeoutError());finish=Mock()
        b.reserve(direct.Direct(parent),None,{},"task",send,finish)
        b.run();b.run();send.assert_called_once();self.assertIsInstance(finish.call_args.args[1],TimeoutError)
    def test_retry_policy_and_limit(self):
        for code in ("TIMEOUT","CONNECTION","HTTP_503","PROVIDER_INTERNAL"):
            self.assertTrue(auto.retryable({"state":"FAILED","diagnostic_code":code}))
        for code in ("CONTENT_POLICY","ACCOUNT_AUTH","ASPECT_CONFLICT","QUOTA_OR_CREDIT","PROVIDER_REASON_UNKNOWN"):
            self.assertFalse(auto.retryable({"state":"FAILED","diagnostic_code":code}))
        self.assertFalse(auto.retryable({"state":"SUBMISSION_UNVERIFIED","diagnostic_code":"TIMEOUT"}))
        self.assertEqual(auto.RETRY_LIMIT,2)
    def test_retry_checkpoint_and_paused_queue(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td).resolve();p={"episodes":[]};aspect="9:16"
            root=base/("muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]);root.mkdir()
            d={"project":p,"aspect":aspect,"episodes":{"1":{"running":True,"items":{"1":{"state":"SENT","version":1}}}}}
            auto.write(root,d)
            row={"episode":1,"scene":1,"versions":[{"version":1,"state":"FAILED","diagnostic_code":"HTTP_503"}],"next_version":2,"can_create":True}
            with patch.object(cards,"snapshot",return_value={"scenes":[row]}):
                auto.reconcile(root,pilot)
                item=auto.read(root)["episodes"]["1"]["items"]["1"]
                self.assertEqual((item["state"],item["version"],item["retry_count"]),("QUEUED",2,1))
                self.assertGreater(item["retry_at"],time.time())
                d=auto.read(root);q=d["episodes"]["1"];q["running"]=False;q["items"]["1"].update(state="SENT",version=1)
                auto.write(root,d);auto.reconcile(root,pilot)
                self.assertEqual(auto.read(root)["episodes"]["1"]["items"]["1"]["state"],"SENT")
                q["running"]=True;q["items"]["1"]["retry_count"]=2;auto.write(root,d);auto.reconcile(root,pilot)
                self.assertEqual(auto.read(root)["episodes"]["1"]["items"]["1"]["state"],"FAILED")
    def test_master_retry_new_version_only_and_pause(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td).resolve();p={"masterAssets":[]};aspect="9:16"
            root=base/("muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]);root.mkdir()
            task="master-"+"a"*40
            master.save_jobs(root,{"CHAR":{"task":task,"state":"FAILED","diagnostic_code":"HTTP_503","version":1,"history":[]}})
            marker=root/(task+".submit.json");marker.write_text("{}")
            d={"project":p,"aspect":aspect,"running":True,"items":{"CHAR":{"state":"SENT","action":"master_submit","expected_task":None,"queued_at":master.now()}}}
            mq.write(root,d);mq.reconcile(root,pilot)
            q=mq.read(root)["items"]["CHAR"]
            self.assertEqual((q["action"],q["state"],q["expected_task"],q["retry_count"]),("master_regenerate","QUEUED",task,1))
            self.assertTrue(marker.exists())
            self.assertFalse(mq.dispatch(root,pilot,1))
            d=mq.read(root);d["items"]["CHAR"].update(state="SENT",expected_task=None,retry_count=2);mq.write(root,d)
            mq.reconcile(root,pilot);self.assertEqual(mq.read(root)["items"]["CHAR"]["state"],"FAILED")
            d["running"]=False;d["items"]["CHAR"].update(state="SENT",retry_count=0);mq.write(root,d);mq.reconcile(root,pilot)
            self.assertEqual(mq.read(root)["items"]["CHAR"]["state"],"SENT")
if __name__=="__main__":unittest.main()
