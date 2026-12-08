"""V2.8.2 lifecycle tests. Dummy local media only; no Muse API calls."""
import hashlib,json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from app import muse_project_lifecycle as l, muse_movie_pilot as pilot
from app import muse_master_live as m, muse_master_queue as mq, muse_studio_post as post, muse_auto_production as auto, muse_shot_cards as shots

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.aspect="16:9"
        self.p={"title":"Two episodes","masterAssets":[{"name":"CHAR_001","category":"character","prompt":"Original prompt"}],"episodes":[{"episodeNumber":1,"title":"One","scenes":[{"sceneNumber":1,"title":"One"}]},{"episodeNumber":2,"title":"Two","scenes":[{"sceneNumber":1,"title":"Two"}]}]}
        self.project="muse-direct-"+pilot.digest({"project":self.p,"aspect":self.aspect})[:24]
        self.root=self.base/self.project;self.root.mkdir()
        self.master_task=m.task_for(self.project,"CHAR_001","Original prompt",pilot)
        (self.root/(self.master_task+".png")).write_bytes(b"master image")
        (self.root/(self.master_task+".submit.json")).write_text("{}")
        m.write(self.root,{"CHAR_001":{"task":self.master_task,"approved":True,"path":self.master_task+".png","sha256":"masterhash"}})
        m.save_jobs(self.root,{"CHAR_001":{"task":self.master_task,"state":"MEDIA_VERIFIED","version":1,"history":[]}})
        self.ids={};self.tasks={};self.exports={}
        sources={};exports=[]
        for ep in (1,2):
            task="shot-"+str(ep)*40;self.tasks[ep]=task
            rel=task+".mp4";(self.root/rel).write_bytes(("video"+str(ep)).encode())
            sha=hashlib.sha256((self.root/rel).read_bytes()).hexdigest();self.ids[ep]=sha
            sources[sha]={"id":sha,"task":task,"path":rel,"approved":True,"shot":{"episode":ep,"scene":1,"version":1}}
            (self.root/f"ep-{ep}-sc-1.binding.json").write_text(json.dumps({"task":task,"references":{}}))
            (self.root/(task+".submit.json")).write_text("{}")
            out=self.root/("EXPORT_"+str(ep));out.mkdir();(out/"picture_720p.mp4").write_bytes(b"draft")
            exp={"episode":ep,"path":out.name+"/picture_720p.mp4","sources":[sha],"resolution":"720p"};exports.append(exp);self.exports[ep]=exp
            analysis=self.root/("GEMINI_ANALYSIS_"+str(ep));analysis.mkdir()
            (analysis/"GLOBAL_ANALYSIS.json").write_text(json.dumps({"episode":ep,"analysis_id":"aid"+str(ep)}))
            prev=self.root/("FRAME_PREVIEW_"+str(ep));prev.mkdir()
            (prev/"FRAME_EDIT_PLAN.json").write_text(json.dumps({"plan":{"analysis_id":"aid"+str(ep)}}))
        post.save(self.root,{"sources":sources,"exports":exports})
        auto.write(self.root,{"project":self.p,"aspect":self.aspect,"episodes":{"1":{"running":True,"items":{"1":{"state":"QUEUED","version":2}}},"2":{"running":True,"items":{}}}})
    def reset(self,mode,episode=1):
        return l.reset(self.base,self.root,self.p,self.aspect,{"mode":mode,"episode":episode,"confirm":True},pilot)
    def restore(self,snapshot):
        return l.restore(self.base,{"project_id":self.project,"snapshot_id":snapshot,"confirm":True},pilot)
    def test_post_only_snapshot_and_other_episode(self):
        result=self.reset("post")
        self.assertEqual(set(post.state(self.root)["sources"]),set(self.ids.values()))
        self.assertEqual(post.state(self.root)["exports"],[self.exports[2]])
        self.assertFalse((self.root/"GEMINI_ANALYSIS_1").exists())
        self.assertFalse((self.root/"FRAME_PREVIEW_1").exists())
        self.assertTrue((self.root/"GEMINI_ANALYSIS_2").exists())
        self.assertTrue((self.root/"EXPORT_2"/"picture_720p.mp4").is_file())
        self.assertTrue(m.read(self.root)["CHAR_001"]["approved"])
        self.assertFalse(auto.read(self.root)["episodes"]["1"]["running"])
        archive=l.home(self.base,self.project)/result["snapshot_id"]/"WORKSPACE"
        self.assertTrue((archive/"EXPORT_1"/"picture_720p.mp4").exists())
        self.assertEqual(l.generation(self.root,"shot",1),"")
        self.assertTrue(l.generation(self.root,"post",1))
    def test_reset_one_episode(self):
        self.reset("episode")
        self.assertEqual(set(post.state(self.root)["sources"]),{self.ids[2]})
        self.assertFalse((self.root/"ep-1-sc-1.binding.json").exists())
        self.assertTrue((self.root/"ep-2-sc-1.binding.json").exists())
        self.assertFalse((self.root/(self.tasks[1]+".submit.json")).exists())
        self.assertTrue(l.archived_attempt(self.root,self.tasks[1]))
        self.assertTrue(l.generation(self.root,"shot",1))
        self.assertFalse(l.generation(self.root,"shot",2))
        self.assertTrue(m.read(self.root)["CHAR_001"]["approved"])
    def test_reset_all_video_keeps_master(self):
        self.reset("video")
        self.assertEqual(post.state(self.root),{"sources":{},"exports":[]})
        self.assertTrue((self.root/(self.master_task+".png")).is_file())
        self.assertTrue(m.read(self.root)["CHAR_001"]["approved"])
        self.assertTrue(l.generation(self.root,"shot",1))
        self.assertTrue(l.generation(self.root,"shot",2))
    def test_delete_restore_and_new_master_nonce(self):
        snap=self.reset("delete")["snapshot_id"]
        self.assertTrue(l.deleted(self.root))
        self.assertEqual(len(l.snapshot_list(self.base)),1)
        with self.assertRaisesRegex(ValueError,"thùng rác"):
            pilot.run_action({"action":"master_list","project":self.p,"aspect":self.aspect},self.base)
        self.restore(snap)
        self.assertFalse(l.deleted(self.root))
        self.assertEqual(set(post.state(self.root)["sources"]),set(self.ids.values()))
        self.assertEqual(m.task_for(self.project,"CHAR_001","Original prompt",pilot,root=self.root),self.master_task)
        self.reset("all")
        self.assertFalse(m.read(self.root))
        self.assertNotEqual(m.task_for(self.project,"CHAR_001","Original prompt",pilot,root=self.root),self.master_task)
        self.assertTrue(l.archived_attempt(self.root,self.master_task))
    def test_active_or_ambiguous_blocks_and_pauses(self):
        d=m.jobs(self.root);d["CHAR_001"]["state"]="SUBMISSION_UNVERIFIED";m.save_jobs(self.root,d)
        with self.assertRaisesRegex(ValueError,"Chờ xác minh"):
            self.reset("all")
        self.assertTrue((self.root/(self.master_task+".png")).is_file())
        self.assertFalse(auto.read(self.root)["episodes"]["1"]["running"])
        self.assertFalse(l.snapshot_list(self.base))
    def test_windows_transient_rename_retry(self):
        original=Path.rename
        calls=[]
        def rename(path,target):
            if path==self.root:
                calls.append(path)
                if len(calls)<=2:
                    exc=PermissionError("Simulated Windows sharing violation")
                    exc.winerror=5
                    raise exc
            return original(path,target)
        with patch.object(Path,"rename",rename),patch("time.sleep"):
            result=self.reset("episode")
        self.assertEqual(len(calls),3)
        self.assertEqual(set(post.state(self.root)["sources"]),{self.ids[2]})
        archive=l.home(self.base,self.project)/result["snapshot_id"]/"WORKSPACE"
        self.assertTrue((archive/(self.tasks[1]+".mp4")).is_file())
        self.assertFalse(l.pending(self.base,self.project))
    def test_windows_persistent_stage_lock_rolls_back(self):
        original=Path.rename
        def rename(path,target):
            if path.name=="STAGE":
                exc=PermissionError("Simulated persistent Windows lock")
                exc.winerror=32
                raise exc
            return original(path,target)
        with patch.object(Path,"rename",rename),patch("time.sleep"):
            with self.assertRaises(PermissionError):self.reset("episode")
        self.assertEqual(set(post.state(self.root)["sources"]),set(self.ids.values()))
        self.assertTrue((self.root/(self.tasks[1]+".mp4")).is_file())
        self.assertFalse(l.pending(self.base,self.project))
        self.assertFalse(l.snapshot_list(self.base))
    def test_interrupted_swap_repair(self):
        h=l.home(self.base,self.project);sid="a"*32;pack=h/sid;pack.mkdir(parents=True)
        l.write_json(h/"PENDING.json",{"snapshot_id":sid,"project_id":self.project})
        l.rename_workspace(self.root,pack/"WORKSPACE")
        self.assertTrue(l.pending(self.base,self.project))
        l.repair(self.base,self.root)
        self.assertFalse(l.pending(self.base,self.project))
        self.assertTrue((self.root/(self.master_task+".png")).is_file())
        self.assertFalse(auto.read(self.root)["episodes"]["1"]["running"])
if __name__=="__main__":unittest.main()
