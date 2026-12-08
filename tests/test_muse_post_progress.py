import unittest,uuid
from unittest.mock import patch
from app import muse_post_progress as p,media

class PostProgressTests(unittest.TestCase):
    def test_real_stage_values_and_completion(self):
        key=uuid.uuid4().hex
        with p.operation(key,"post_frame_render"):
            p.stage("decode")
            self.assertIsNone(p.read(key)["percent"])
            p.stage("render",60,"s")
            p.advance(15)
            self.assertEqual(p.read(key)["percent"],25)
            p.advance(8)
            self.assertEqual(p.read(key)["percent"],25)
            p.advance(60)
            self.assertEqual(p.read(key)["percent"],99)
            self.assertEqual(p.read(key)["state"],"RUNNING")
        self.assertEqual(p.read(key)["percent"],100)
        self.assertEqual(p.read(key)["state"],"DONE")
    def test_failed_does_not_mark_done(self):
        key=uuid.uuid4().hex
        with self.assertRaises(ValueError):
            with p.operation(key,"post_import"):
                raise ValueError("test")
        self.assertEqual(p.read(key)["state"],"FAILED")
        self.assertIsNone(p.read(key)["percent"])
    def test_encoder_callback_measured(self):
        key=uuid.uuid4().hex
        def simulate(args,seconds,cb):
            cb(12)
            self.assertEqual(p.read(key)["percent"],40)
        with p.operation(key,"post_frame_preview"),patch.object(media,"_run_render",side_effect=simulate) as f:
            p.ffmpeg(["ffmpeg"],30,"render")
            f.assert_called_once()
        self.assertEqual(p.read(key)["percent"],100)
if __name__=="__main__":unittest.main()
