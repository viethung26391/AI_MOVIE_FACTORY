import io, shutil, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from app import muse_post_import as imp, muse_movie_pilot as pilot, muse_studio_post as post

class LocalPostTests(unittest.TestCase):
    def test_invalid_upload(self):
        with TemporaryDirectory() as td:
            root=Path(td).resolve()
            for length,name in ((0,"x.mp4"),(imp.MAX_BYTES+1,"x.mp4"),(1,"../x.mp4"),(1,"x.txt")):
                with self.assertRaises(ValueError):imp.create(root,io.BytesIO(b"x"),length,name,pilot)
            self.assertEqual(list(root.iterdir()),[])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
    def test_real_local_import_approval_and_no_generation(self):
        with TemporaryDirectory() as td:
            base=Path(td).resolve();fixture=base/"fixture.mp4"
            imp.media.quiet_run([imp.media._tool("ffmpeg"),"-nostdin","-v","error","-f","lavfi","-i","color=c=blue:s=320x568:r=30","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","1","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",str(fixture)],capture_output=True,check=True,timeout=60)
            raw=fixture.read_bytes()
            with patch.object(pilot,"load_sdk",side_effect=AssertionError("No Muse allowed")):
                x=imp.create(base,io.BytesIO(raw),len(raw),"source.mp4",pilot)
                root=Path(x["root"]);req={"project":x["project"],"aspect":x["aspect"],"episode":1,"whole_episode":True}
                self.assertEqual(x["aspect"],"9:16")
                self.assertEqual((root/x["original_path"]).read_bytes(),raw)
                self.assertEqual(len(imp.list_projects(base,pilot)),1)
                rows=pilot.run_action({**req,"action":"shot_list"},base)["scenes"]
                self.assertEqual(len(rows),1)
                self.assertFalse(rows[0]["can_create"])
                self.assertEqual(rows[0]["versions"][0]["state"],"REVIEW_REQUIRED")
                h=rows[0]["versions"][0]["source"]["id"]
                pilot.run_action({**req,"action":"post_approve","id":h,"review":True},base)
                self.assertTrue(post.state(root)["sources"][h]["approved"])
                self.assertEqual(pilot.run_action({**req,"action":"shot_list"},base)["scenes"][0]["versions"][0]["state"],"APPROVED")
                with self.assertRaises(ValueError):pilot.run_action({**req,"action":"queue_add_all","approve":True,"episodes":[1]},base)
                with self.assertRaises(ValueError):pilot.run_action({**req,"action":"post_list","episode":2},base)
                self.assertFalse((root/"PRODUCTION_QUEUE.json").exists())
if __name__=="__main__":unittest.main()
