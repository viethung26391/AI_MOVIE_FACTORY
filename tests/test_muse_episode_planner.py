import unittest
from app import muse_episode_planner as p

class EpisodePlannerTests(unittest.TestCase):
    def project(self,n=10):
        return {"masterPrompt":"Cinematic lighting","consistencyRules":"Same identity","exportSettings":{"episodeDurationSeconds":60},"masterAssets":[{"name":"Hero","category":"character","prompt":"Blue jacket"}],"episodes":[{"episodeNumber":1,"title":"Episode","scenes":[{"sceneNumber":i+1,"title":"Scene","durationSeconds":6,"videoPrompt":"0-6s: Original action","dialogue":"Xin chào","assetNames":["Hero"],"cut":"Hard cut"} for i in range(n)]}]}
    def test_full_episode_and_exact_prompt(self):
        x=p.plan(self.project(),1,"9:16")
        self.assertEqual((x["target_seconds"],x["planned_seconds"]),(60,60))
        self.assertEqual(x["timeline"][-1]["end"],60)
        self.assertIn("Cinematic lighting",x["prompt"])
        self.assertIn("Same identity",x["prompt"])
        self.assertEqual(x["prompt"].count("0-6s: Original action"),10)
        self.assertIn("Xin chào",x["prompt"])
        self.assertEqual(x["reference_names"],["Hero"])
        self.assertFalse(x["dispatch_enabled"])
    def test_whole_episode_unit_is_isolated(self):
        import copy
        p0=self.project();other=copy.deepcopy(p0["episodes"][0]);other["episodeNumber"]=2
        other["scenes"][0]["videoPrompt"]="OTHER EPISODE ONLY";p0["episodes"].append(other)
        original=copy.deepcopy(p0)
        a=p.episode_unit(p0,1,"9:16");b=p.episode_unit(p0,2,"9:16")
        self.assertEqual(a["durationSeconds"],60)
        self.assertNotIn("OTHER EPISODE ONLY",a["videoPrompt"])
        self.assertIn("OTHER EPISODE ONLY",b["videoPrompt"])
        self.assertNotIn(a["sceneNumber"],[s["sceneNumber"] for s in p0["episodes"][0]["scenes"]])
        self.assertEqual(p0,original)
    def test_full_queue_reserves_two_episodes_without_previous_frames(self):
        import copy
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock,patch
        from app import muse_auto_production as auto,muse_movie_pilot as pilot,muse_shot_cards as cards
        project=self.project();e=copy.deepcopy(project["episodes"][0]);e["episodeNumber"]=2;project["episodes"].append(e)
        aspect="9:16"
        with TemporaryDirectory() as td:
            base=Path(td).resolve();root=base/("muse-direct-"+pilot.digest({"project":project,"aspect":aspect})[:24]);root.mkdir()
            rows=[{"episode":n,"scene":p.episode_number(project,n),"versions":[],"next_version":1,"can_create":True,"blocked":None} for n in (1,2)]
            auto.write(root,{"project":project,"aspect":aspect,"episodes":{"1":{"running":True,"strict":True,"items":{"1":{"version":1,"state":"QUEUED"}}}}})
            auto.pause_legacy(root)
            self.assertFalse(auto.queue_view(root,1)["running"])
            data={"episode":1,"episodes":[1,2],"approve":True}
            self.assertEqual(auto.queue_episodes(root,project,aspect,data,rows)["added"],[1,2])
            self.assertEqual(auto.queue_episodes(root,project,aspect,data,rows)["added"],[])
            self.assertEqual(auto.read(root)["episodes"]["1"]["items"]["1"]["state"],"SKIPPED_LEGACY")
            fake=Mock();fake.digest.side_effect=pilot.digest
            with patch.object(cards,"snapshot",return_value={"scenes":rows}),patch.object(auto,"readiness",side_effect=AssertionError("No continuity")):
                self.assertTrue(auto.dispatch(root,base,fake,1,batch=Mock()))
                self.assertTrue(auto.dispatch(root,base,fake,1,batch=Mock()))
                self.assertFalse(auto.dispatch(root,base,fake,1,batch=Mock()))
            self.assertEqual([c.args[0]["episode"] for c in fake.run_action.call_args_list],[1,2])
            self.assertTrue(all(c.args[0]["whole_episode"] and not c.args[0]["strict"] for c in fake.run_action.call_args_list))
    def test_full_post_rejects_other_episode(self):
        import copy
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from app import muse_movie_pilot as pilot,muse_studio_post as post
        project=self.project();e=copy.deepcopy(project["episodes"][0]);e["episodeNumber"]=2;project["episodes"].append(e);aspect="9:16"
        with TemporaryDirectory() as td:
            base=Path(td).resolve();root=base/("muse-direct-"+pilot.digest({"project":project,"aspect":aspect})[:24]);root.mkdir()
            a={"shot":{"episode":1,"scene":p.episode_number(project,1)}}
            b={"shot":{"episode":2,"scene":p.episode_number(project,2)}}
            post.save(root,{"sources":{"a":a,"b":b,"legacy":{"shot":{"episode":1,"scene":1}}},"exports":[]})
            req={"project":project,"aspect":aspect,"episode":1,"whole_episode":True}
            self.assertEqual(set(pilot.run_action({**req,"action":"post_list"},base)["sources"]),{"a"})
            with self.assertRaises(ValueError):pilot.run_action({**req,"action":"post_approve","id":"b","review":True},base)
    def test_mismatch_not_stretched(self):
        x=p.plan(self.project(5),1,"9:16")
        self.assertEqual(x["planned_seconds"],30)
        self.assertIn("DURATION_MISMATCH",x["warnings"])
    def test_contract(self):
        doc={"paths":{"/v1/videos":{"post":{"requestBody":{"content":{"application/json":{"schema":{"$ref":"#/components/schemas/Video"}}}}}}},"components":{"schemas":{"Video":{"properties":{"duration":{"type":"integer","enum":[5,6,8,10]}}}}}}
        self.assertFalse(p.contract(doc)["schema_allows_60"])
        doc["components"]["schemas"]["Video"]["properties"]["duration"]={"type":"integer","maximum":60}
        self.assertTrue(p.contract(doc)["schema_allows_60"])
        self.assertIsNone(p.contract({})["schema_allows_60"])
if __name__=="__main__":unittest.main()
