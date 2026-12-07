import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_movie_pilot as pilot, muse_master_live as m, muse_direct_connection as direct

class MasterLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.data={"project":{"masterAssets":[{"name":"CHAR_001","category":"character","prompt":"Original English prompt"}]},"asset":"CHAR_001"}
        self.center=Mock()
        self.center.from_saved.return_value.discover.return_value={"providers":{"muse":{"route":"MUSE2API_DIRECT","state":"MODELS_REACHABLE"}}}
        self.manifest=Mock(return_value={"operation":"image"})
    def act(self,action,**extra):
        return m.process(dict(self.data,action=action,**extra),self.root,"p",pilot)
    def test_single_submit_automatic_collect_and_lock(self):
        def submit(center,root,manifest,task,**kwargs):
            (root/(task+".direct.receipt.json")).write_text(json.dumps({"task":task,"kind":"image","job":"job1","manifest":manifest}))
            return {"state":"started","job":"job1"}
        send=Mock(side_effect=submit)
        with patch.object(pilot,"load_sdk",return_value=(self.center,self.manifest,send)):
            self.assertEqual(self.act("master_prepare")["state"],"MANIFEST_READY")
            send.assert_not_called()
            with self.assertRaises(ValueError):self.act("master_submit")
            self.assertEqual(self.act("master_submit",approve=True)["state"],"PROCESSING")
            with self.assertRaises(ValueError):self.act("master_submit",approve=True)
            send.assert_called_once()
        index=m.jobs(self.root)
        with patch.object(direct.Direct,"from_saved",return_value=Mock()),patch.object(direct,"execute",side_effect=[{"state":"completed","job":"job1"},{"kind":"image","decoded":True,"relative_path":"image.png","sha256":"a"*64}]) as recovery,patch.object(m,"checked_image"):
            m.observe(self.root,index,"CHAR_001",pilot)
            self.assertEqual([call.args[4] for call in recovery.call_args_list],["status","collect"])
            self.assertEqual(m.jobs(self.root)["CHAR_001"]["state"],"MEDIA_VERIFIED")
            r=self.act("master_approve",review=True)
            self.assertTrue(r["master"]["approved"])
            self.assertEqual(m.approved_refs(self.root,["CHAR_001"]),{"CHAR_001":"image.png"})
            with self.assertRaises(ValueError):self.act("master_regenerate",approve=True)
    def test_ambiguous_submission_never_resends(self):
        send=Mock(side_effect=RuntimeError("network"))
        with patch.object(pilot,"load_sdk",return_value=(self.center,self.manifest,send)):
            self.assertEqual(self.act("master_submit",approve=True)["state"],"SUBMISSION_UNVERIFIED")
            with self.assertRaises(ValueError):self.act("master_submit",approve=True)
            with self.assertRaises(ValueError):self.act("master_regenerate",approve=True)
            send.assert_called_once()
    def test_recover_legacy_marker(self):
        task=m.task_for("p","CHAR_001","Original English prompt",pilot)
        (self.root/(task+".submit.json")).write_text("{}")
        r=self.act("master_list")
        self.assertEqual(r["jobs"]["CHAR_001"]["task"],task)
        with patch.object(pilot,"load_sdk") as sdk:
            with self.assertRaises(ValueError):self.act("master_submit",approve=True)
            sdk.assert_not_called()
    def test_audio_does_not_generate_image(self):
        self.data["project"]["masterAssets"][0]["category"]="voice"
        with patch.object(pilot,"load_sdk") as sdk:
            with self.assertRaises(ValueError):self.act("master_submit",approve=True)
            sdk.assert_not_called()
    def test_unreachable_blocks_submit(self):
        self.center.from_saved.return_value.discover.return_value={"providers":{"muse":{"state":"UNREACHABLE"}}}
        send=Mock()
        with patch.object(pilot,"load_sdk",return_value=(self.center,self.manifest,send)):
            with self.assertRaises(ValueError):self.act("master_submit",approve=True)
            send.assert_not_called()

if __name__=="__main__":unittest.main()
