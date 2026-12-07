"""Contract tests for the Obsidian pilot: mocked SDK only; no live generation."""
import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_movie_pilot as p

def sample():
    return {"project":{"title":"Obsidian smoke","episodes":[{"episodeNumber":1,"scenes":[{"sceneNumber":1,"videoPrompt":"A blue sphere slowly rotates.","durationSeconds":5}]}]},"aspect":"16:9","episode":1,"scene":1,"references":{}}

class ObsidianTests(unittest.TestCase):
    def test_reject_non_numeric_shot_id(self):
        data=sample();data["episode"]="../outside"
        with self.assertRaises(ValueError):p.prepare_spec(data)
    def test_prepare_and_submit_only_once(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            center=Mock()
            center.from_saved.return_value.discover.return_value={"providers":{"muse":{"production":True,"state":"OBSERVED","available":1,"video_options":{"duration":[5],"size":["16:9"]}}}}
            manifest=Mock(return_value=root/"manifest.json")
            execute=Mock(return_value={"state":"QUEUED"})
            with patch.object(p,"load_sdk",return_value=(center,manifest,execute)):
                data=sample();data["action"]="prepare"
                prepared=p.run_action(data,root)
                self.assertEqual(prepared["state"],"MANIFEST_READY")
                self.assertEqual(execute.call_count,0)
                project=p.run_action(dict(data,action="project"),root)
                self.assertEqual(project["task"],prepared["task"])
                with self.assertRaises(ValueError):p.run_action(dict(data,action="submit",approve=False),root)
                self.assertEqual(execute.call_count,0)
                p.run_action(dict(data,action="submit",approve=True),root)
                self.assertEqual(execute.call_count,1)
                with self.assertRaises(FileExistsError):p.run_action(dict(data,action="submit",approve=True),root)
                self.assertEqual(execute.call_count,1)
                p.run_action(dict(data,action="status"),root)
                self.assertEqual(execute.call_args.kwargs["action"],"status")
    def test_capability_gate_no_submit(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();center=Mock()
            center.from_saved.return_value.discover.return_value={"providers":{"muse":{"production":True,"state":"OBSERVED","available":1,"video_options":{"duration":[10],"size":["16:9"]}}}}
            execute=Mock()
            with patch.object(p,"load_sdk",return_value=(center,Mock(return_value=root/"manifest.json"),execute)):
                with self.assertRaises(ValueError):p.run_action(dict(sample(),action="submit",approve=True),root)
                execute.assert_not_called()

if __name__=="__main__":unittest.main()
