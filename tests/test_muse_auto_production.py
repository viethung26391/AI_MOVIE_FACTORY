"""No-credit V2.5 dependency, queue and lineage tests."""
import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_auto_production as auto, muse_shot_cards as cards, muse_movie_pilot as pilot

class AutoProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.p={"episodes":[{"episodeNumber":1,"scenes":[
            {"sceneNumber":1,"sceneId":"EP0001_SC001","title":"A","durationSeconds":10},
            {"sceneNumber":2,"sceneId":"EP0001_SC002","title":"B","durationSeconds":10,
             "dependencies":["EP0001_SC001"],"continuityMode":"CONTINUOUS","startFrameReference":"EP0001_SC001.LAST_FRAME"}]}]}
        self.aspect="16:9"
        self.root=self.base/("muse-direct-"+pilot.digest({"project":self.p,"aspect":self.aspect})[:24]);self.root.mkdir()
        self.task="shot-"+"a"*40
        self.src={"id":"a"*64,"task":self.task,"path":"a.mp4","approved":True,"shot":{"episode":1,"scene":1,"version":1}}
    def test_recorded_session_pool_live_fixture(self):
        accounts=[{"account_id":str(i),"state":"SESSION_OK_RECORDED","busy":False,"cooldown_remaining_sec":0,"job_id":None} for i in range(10)]
        pool={"state":"OBSERVED","accounts":accounts}
        m=auto.dispatch_capacity(pool,0)
        self.assertEqual((m["free"],m["capacity"],m["reason"]),(10,10,"READY"))
        self.assertEqual(auto.dispatch_capacity(pool,14)["capacity"],1)
        self.assertEqual(auto.dispatch_capacity(pool,15)["capacity"],0)
    def test_pool_excludes_busy_cooldown_unknown_and_active_job(self):
        idle={"state":"SESSION_OK_RECORDED","busy":False,"cooldown_remaining_sec":0,"job_id":None}
        pool={"state":"OBSERVED","accounts":[idle,{**idle,"busy":True},{**idle,"busy":None},{**idle,"cooldown_remaining_sec":10},{**idle,"state":"UNKNOWN"},{**idle,"job_id":"task-1"},{**idle,"cooldown_remaining_sec":None}]}
        self.assertEqual(auto.dispatch_capacity(pool,0)["capacity"],1)
        pool["accounts"]=pool["accounts"][1:]
        self.assertEqual(auto.dispatch_capacity(pool,0)["reason"],"NO_ELIGIBLE_IDLE_ACCOUNT")
    def test_unknown_pool_conservative_limit(self):
        pool={"state":"UNAVAILABLE","accounts":[]}
        self.assertEqual(auto.dispatch_capacity(pool,0)["capacity"],1)
        self.assertEqual(auto.dispatch_capacity(pool,1)["capacity"],0)
    def test_wait_then_unlock(self):
        r=auto.readiness(self.root,self.p,1,2)
        self.assertEqual(r["wait"],["EP1 S01"])
        with patch.object(auto,"latest_sources",return_value={(1,1):self.src}):
            r=auto.readiness(self.root,self.p,1,2)
            self.assertFalse(r["wait"]);self.assertEqual(r["frames"],[((1,1),"last")])
            with patch.object(auto.post,"verify"),patch.object(auto,"frame",return_value="end.png") as frame:
                refs,proof=auto.references(self.root,self.p,self.aspect,1,2)
                self.assertEqual(list(refs.values()),["end.png"])
                self.assertEqual(proof[0]["id"],self.src["id"]);frame.assert_called_once()
    def test_strict_vs_auto(self):
        src={**self.src,"approved":False}
        with patch.object(auto,"latest_sources",return_value={(1,1):src}):
            self.assertFalse(auto.readiness(self.root,self.p,1,2)["wait"])
            self.assertTrue(auto.readiness(self.root,self.p,1,2,True)["wait"])
    def test_unknown_and_cycles_blocked(self):
        self.p["episodes"][0]["scenes"][0]["dependencies"]=["EP0001_SC002"]
        self.assertIn("Circular",auto.graph(self.p)[(1,2)]["error"])
        self.p["episodes"][0]["scenes"][0]["dependencies"]=["UNKNOWN"]
        self.assertIn("Unresolved",auto.graph(self.p)[(1,1)]["error"])
    def test_lineage_stale(self):
        child={"task":"shot-"+"b"*40,"id":"b"*64,"shot":{"episode":1,"scene":2,"version":1}}
        (self.root/(child["task"]+".lineage.json")).write_text(json.dumps([{"episode":1,"scene":1,"id":self.src["id"],"task":self.task}]))
        self.assertTrue(auto.current(self.root,child,{(1,1):self.src}))
        self.assertFalse(auto.current(self.root,child,{(1,1):{**self.src,"rejected":True}}))
    def rows(self):
        return [{"episode":1,"scene":1,"versions":[{"state":"APPROVED","version":1}],"next_version":1,"can_create":False},
                {"episode":1,"scene":2,"versions":[],"next_version":1,"can_create":True}]
    def test_queue_skip_approved_and_wait(self):
        rows=self.rows()
        data={"episode":1,"action":"queue_add","scenes":[1,2],"approve":True,"strict":True}
        auto.queue_action(self.root,self.p,self.aspect,data,pilot,rows)
        self.assertEqual(set(auto.queue_view(self.root,1)["items"]),{"2"})
        fake=Mock();fake.digest.side_effect=pilot.digest
        with patch.object(cards,"snapshot",return_value={"scenes":rows}),patch.object(auto,"latest_sources",return_value={}):
            auto.dispatch(self.root,self.base,fake,1)
            fake.run_action.assert_not_called()
        with patch.object(cards,"snapshot",return_value={"scenes":rows}),patch.object(auto,"latest_sources",return_value={(1,1):self.src}):
            auto.dispatch(self.root,self.base,fake,1)
            self.assertEqual(fake.run_action.call_count,1)
            auto.dispatch(self.root,self.base,fake,1)
            self.assertEqual(fake.run_action.call_count,1)
    def test_independent_graph_ignores_scheduling_hints_without_mutating_json(self):
        before=json.dumps(self.p,sort_keys=True)
        with patch.object(auto,"latest_sources",return_value={}):
            self.assertEqual(auto.readiness(self.root,self.p,1,2,connect=False),{"error":None,"wait":[],"lineage":[],"frames":[]})
        with patch.object(auto,"latest_sources",side_effect=AssertionError("No previous frame required")):
            self.assertEqual(auto.references(self.root,self.p,self.aspect,1,2,connect=False),({},[]))
        self.assertEqual(json.dumps(self.p,sort_keys=True),before)
    def test_unchecked_queue_dispatches_both_without_previous_scene(self):
        rows=[{"episode":1,"scene":n,"versions":[],"next_version":1,"can_create":True} for n in (1,2)]
        auto.queue_action(self.root,self.p,self.aspect,{"episode":1,"action":"queue_add","scenes":[1,2],"approve":True,"strict":False},pilot,rows)
        fake=Mock();fake.digest.side_effect=pilot.digest
        batch=Mock()
        with patch.object(cards,"snapshot",return_value={"scenes":rows}),patch.object(auto,"latest_sources",return_value={}):
            self.assertTrue(auto.dispatch(self.root,self.base,fake,1,batch=batch))
            self.assertTrue(auto.dispatch(self.root,self.base,fake,1,batch=batch))
            self.assertFalse(auto.dispatch(self.root,self.base,fake,1,batch=batch))
        self.assertEqual([call.args[0]["scene"] for call in fake.run_action.call_args_list],[1,2])
        self.assertTrue(all(call.args[0]["strict"] is False for call in fake.run_action.call_args_list))
    def test_ambiguous_dispatch_not_retried(self):
        rows=self.rows()
        auto.queue_action(self.root,self.p,self.aspect,{"episode":1,"action":"queue_add","scenes":[2],"approve":True},pilot,rows)
        fake=Mock();fake.digest.side_effect=pilot.digest;fake.run_action.side_effect=RuntimeError("ambiguous")
        with patch.object(cards,"snapshot",return_value={"scenes":rows}),patch.object(auto,"latest_sources",return_value={(1,1):self.src}):
            auto.dispatch(self.root,self.base,fake,1)
            auto.dispatch(self.root,self.base,fake,1)
        self.assertEqual(fake.run_action.call_count,1)
        self.assertEqual(auto.queue_view(self.root,1)["items"]["2"]["state"],"UNVERIFIED")
    def test_no_dispatch_when_paused_or_no_capacity(self):
        rows=self.rows()
        auto.queue_action(self.root,self.p,self.aspect,{"episode":1,"action":"queue_add","scenes":[2],"approve":True},pilot,rows)
        fake=Mock();fake.digest.side_effect=pilot.digest
        auto.dispatch(self.root,self.base,fake,0)
        auto.queue_action(self.root,self.p,self.aspect,{"episode":1,"action":"queue_pause"},pilot,rows)
        with patch.object(cards,"snapshot",return_value={"scenes":rows}):auto.dispatch(self.root,self.base,fake,1)
        fake.run_action.assert_not_called()
if __name__=="__main__":unittest.main()
