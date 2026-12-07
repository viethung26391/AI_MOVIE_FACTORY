"""Offline contract tests for Muse-only intake and shared postproduction."""
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
from app import muse_movie_factory as m

class MuseContractTests(unittest.TestCase):
    def test_bundle_and_duration(self):
        shot={"sceneNumber":1,"videoPrompt":"Camera tracks a runner","durationSeconds":10}
        script={"title":"Test","episodes":[{"episodeNumber":1,"scenes":[shot]}]}
        self.assertIs(m.validate_muse_project({"templateJson":script},"9:16"),script)
        shot["durationSeconds"]=11
        with self.assertRaises(ValueError): m.validate_muse_project(script,"9:16")

    @patch.object(m.media,"file_sha256",return_value="abc")
    @patch.object(m.media,"probe_media")
    def test_native_resolution(self,probe,digest):
        probe.return_value={"width":720,"height":1280,"duration_seconds":10}
        self.assertEqual(m.verify_native_video("clip.mp4","9:16","abc")["sha256"],"abc")
        probe.return_value={"width":360,"height":640,"duration_seconds":10}
        with self.assertRaises(ValueError): m.verify_native_video("clip.mp4","9:16","abc")
        with self.assertRaises(ValueError): m.verify_native_video("clip.mp4","9:16","wrong")

    @patch.object(m.media,"render_clips")
    def test_unapproved_never_rendered(self,render):
        with TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                m.render_approved_episode([{"status":"REVIEW_REQUIRED"}],Path(root)/"out.mp4","16:9")
        render.assert_not_called()

    @patch.object(m.media,"render_clips")
    def test_existing_output_never_replaced(self,render):
        with TemporaryDirectory() as root:
            out=Path(root)/"out.mp4"
            out.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                m.render_approved_episode([{"status":"QC_PASS"}],out,"16:9")
            self.assertEqual(out.read_bytes(),b"keep")
        render.assert_not_called()

if __name__=="__main__":
    unittest.main()
