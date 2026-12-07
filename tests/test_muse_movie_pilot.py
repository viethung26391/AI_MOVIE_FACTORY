import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from app import muse_movie_pilot as p

def specimen():
    return {"project":{"title":"Pilot","masterAssets":[{"name":"Hero","category":"character"}],"episodes":[{"episodeNumber":1,"scenes":[{"sceneNumber":1,"videoPrompt":"A hero waves.","dialogue":"Hero: Hello!","durationSeconds":5,"assetNames":["Hero"]}]}]},"aspect":"9:16","episode":1,"scene":1}

class PilotTests(unittest.TestCase):
    def test_preserve_prompt(self):
        _,shot,_,names=p.prepare_spec(specimen())
        self.assertEqual(names,["Hero"])
        prompt=p.provider_prompt(shot,names)
        self.assertTrue(prompt.startswith(shot["videoPrompt"]))
        self.assertIn("Hero: Hello!",prompt)
        self.assertIn("Image 1: Hero",prompt)
    def test_duration(self):
        d=specimen();d["project"]["episodes"][0]["scenes"][0]["durationSeconds"]=7
        with self.assertRaises(ValueError):p.prepare_spec(d)
    def test_continuity_guard(self):
        d=specimen();d["project"]["episodes"][0]["scenes"][0]["dependencies"]=["S0"]
        with self.assertRaises(ValueError):p.prepare_spec(d)
    def test_marker_is_immutable(self):
        with TemporaryDirectory() as td:
            path=Path(td)/"marker.json"
            p.save_new(path,{"task":"one"})
            with self.assertRaises(FileExistsError):p.save_new(path,{"task":"two"})
    def test_reference_path(self):
        with TemporaryDirectory() as td:
            root=Path(td).resolve();(root/"hero.png").write_bytes(b"fixture")
            self.assertEqual(p.safe_project_path(root,"hero.png"),root/"hero.png")
            with self.assertRaises(ValueError):p.safe_project_path(root,str(root/"hero.png"))
    def test_project_has_no_sdk_calls(self):
        d=specimen();d["action"]="project"
        with TemporaryDirectory() as td:
            r=p.run_action(d,Path(td).resolve())
            self.assertEqual(r["state"],"PROJECT_READY")

if __name__=="__main__":
    unittest.main()
