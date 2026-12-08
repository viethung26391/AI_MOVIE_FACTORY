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
