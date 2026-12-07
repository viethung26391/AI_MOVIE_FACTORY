import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_movie_pilot as pilot, muse_master_live as m

class MasterLiveTests(unittest.TestCase):
    def test_master_submit_once_and_lock(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            data={"project":{"masterAssets":[{"name":"CHAR_001","category":"character","prompt":"Original English prompt"}]},"asset":"CHAR_001"}
            center=Mock()
            center.from_saved.return_value.discover.return_value={"providers":{"muse":{"production":True,"state":"OBSERVED","available":1}}}
            manifest=Mock(return_value=root/"manifest.json")
            execute=Mock(return_value={"state":"QUEUED"})
            with patch.object(pilot,"load_sdk",return_value=(center,manifest,execute)):
                m.process(dict(data,action="master_prepare"),root,"p",pilot)
                self.assertEqual(manifest.call_args.args[4:7],("image","Original English prompt",[]))
                execute.assert_not_called()
                with self.assertRaises(ValueError):m.process(dict(data,action="master_submit"),root,"p",pilot)
                m.process(dict(data,action="master_submit",approve=True),root,"p",pilot)
                with self.assertRaises(FileExistsError):m.process(dict(data,action="master_submit",approve=True),root,"p",pilot)
                self.assertEqual(execute.call_count,1)
                execute.return_value={"kind":"image","decoded":True,"relative_path":"image.png","sha256":"a"*64}
                with patch.object(m,"checked_image"):
                    r=m.process(dict(data,action="master_collect"),root,"p",pilot)
                    self.assertEqual(r["state"],"MASTER_REVIEW_REQUIRED")
                    r=m.process(dict(data,action="master_approve",review=True),root,"p",pilot)
                    self.assertTrue(r["master"]["approved"])
                    self.assertEqual(m.approved_refs(root,["CHAR_001"]),{"CHAR_001":"image.png"})
    def test_audio_does_not_generate_image(self):
        with TemporaryDirectory() as tmp:
            data={"project":{"masterAssets":[{"name":"VOICE","category":"voice","prompt":"voice"}]},"asset":"VOICE","action":"master_submit","approve":True}
            with patch.object(pilot,"load_sdk") as sdk:
                with self.assertRaises(ValueError):m.process(data,Path(tmp).resolve(),"p",pilot)
                sdk.assert_not_called()
    def test_unverified_blocks_submit(self):
        with TemporaryDirectory() as tmp:
            data={"project":{"masterAssets":[{"name":"CHAR","category":"character","prompt":"Character"}]},"asset":"CHAR","action":"master_submit","approve":True}
            center=Mock();center.from_saved.return_value.discover.return_value={"providers":{"muse":{"production":False,"state":"UNVERIFIED"}}}
            execute=Mock()
            with patch.object(pilot,"load_sdk",return_value=(center,Mock(),execute)):
                with self.assertRaises(ValueError):m.process(data,Path(tmp).resolve(),"p",pilot)
                execute.assert_not_called()

if __name__=="__main__":unittest.main()
