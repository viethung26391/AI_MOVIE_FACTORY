"""Scene cards and recovery: mocked provider, no generation or credits."""
import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_shot_cards as cards

class ShotCardsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.task="shot-"+"a"*40
        self.project={"episodes":[{"episodeNumber":1,"scenes":[{"sceneNumber":1,"title":"Scene One","durationSeconds":10}]}]}
        self.pilot=Mock()
        self.pilot.prepare_spec.return_value=(self.project,{},"16:9",["CHAR_001"])
    def binding(self):
        (self.root/"ep-1-sc-1.binding.json").write_text(json.dumps({"task":self.task,"references":{"CHAR_001":"master.png"}}))
    def receipt(self):
        self.binding()
        (self.root/(self.task+".direct.receipt.json")).write_text(json.dumps({"task":self.task,"kind":"video","job":"job-1","manifest":{"task":self.task,"operation":"video","size":"16:9"}}))
    def snapshot(self):
        return cards.snapshot(self.root,self.project,"16:9",self.pilot)["scenes"][0]
    def test_missing_master_blocks_create(self):
        with patch.object(cards.master,"approved_refs",return_value={}):
            row=self.snapshot()
            self.assertEqual(row["missing"],["CHAR_001"])
            self.assertFalse(row["can_create"])
    def test_existing_receipt_blocks_duplicate(self):
        self.receipt()
        with patch.object(cards.master,"approved_refs",return_value={"CHAR_001":"master.png"}):
            row=self.snapshot()
        self.assertEqual(row["versions"][0]["state"],"PROCESSING")
        self.assertFalse(row["can_create"])
    def test_ambiguous_attempt_blocks_duplicate(self):
        self.binding()
        (self.root/(self.task+".submit.json")).write_text("{}")
        with patch.object(cards.master,"approved_refs",return_value={"CHAR_001":"master.png"}):
            row=self.snapshot()
        self.assertEqual(row["versions"][0]["state"],"SUBMISSION_UNVERIFIED")
        self.assertFalse(row["can_create"])
    def test_collect_is_read_only(self):
        self.receipt()
        status={"state":"completed","job":"job-1","account_id":"MUSE_01"}
        result={"kind":"video","decoded":True,"relative_path":"test.mp4","sha256":"a"*64}
        with patch.object(cards.direct.Direct,"from_saved"),patch.object(cards.direct,"execute",side_effect=[status,result]) as execute,patch.object(cards.post,"register") as register:
            cards.observe(self.root,cards.pending(self.root)[0])
            self.assertEqual([x.args[-1] for x in execute.call_args_list],["status","collect"])
            self.assertEqual(register.call_args.kwargs["shot"],{"episode":1,"scene":1,"version":1})
            self.assertEqual(cards.read(self.root)[self.task]["state"],"MEDIA_VERIFIED")
    def test_collect_error_not_stuck_downloading(self):
        self.receipt()
        with patch.object(cards.direct.Direct,"from_saved"),patch.object(cards.direct,"execute",side_effect=[{"state":"completed","job":"job-1"},ValueError("fixture")]):
            cards.observe(self.root,cards.pending(self.root)[0])
        row=cards.read(self.root)[self.task]
        self.assertEqual(row["state"],"RECOVERY_REQUIRED")
        self.assertEqual(row["diagnostic_code"],"MEDIA_COLLECT_UNVERIFIED")
        self.assertEqual(len(cards.pending(self.root)),1)
        with patch.object(cards.master,"approved_refs",return_value={"CHAR_001":"master.png"}):
            self.assertFalse(self.snapshot()["can_create"])
    def test_rejected_and_failed_offer_next_version(self):
        self.receipt()
        with patch.object(cards.master,"approved_refs",return_value={"CHAR_001":"master.png"}):
            with patch.object(cards.post,"state",return_value={"sources":{"hash":{"task":self.task,"rejected":True,"approved":False}}}):
                row=self.snapshot()
                self.assertTrue(row["can_create"])
                self.assertEqual(row["next_version"],2)
            cards.save(self.root,{self.task:{"state":"FAILED"}})
            self.assertEqual(self.snapshot()["next_version"],2)

if __name__=="__main__":unittest.main()
