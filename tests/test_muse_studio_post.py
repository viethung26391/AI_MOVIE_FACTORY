"""Run on the workstation with installed FFmpeg, no Muse generation."""
import unittest, shutil, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from app import muse_studio_post as post
from app import media

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg required")
class PostIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
    def video(self,name,color,size="1280x720"):
        dest=self.root/name
        subprocess.run([media._tool("ffmpeg"),"-v","error","-f","lavfi","-i",f"color=c={color}:s={size}:r=25","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","1","-c:v","libx264","-threads","1","-pix_fmt","yuv420p","-c:a","aac",str(dest)],check=True,timeout=90)
        return dest
    def test_reject_360(self):
        p=self.video("bad.mp4","red","640x360")
        with self.assertRaises(ValueError):post.register(self.root,p.name,"16:9")
    def test_approval_render_and_upscale(self):
        a=self.video("a.mp4","red");b=self.video("b.mp4","blue")
        h=[media.file_sha256(x) for x in (a,b)]
        rows=[post.register(self.root,x.name,"16:9")["source"] for x in (a,b)]
        clips=[{"id":x["id"],"in":0,"out":.8} for x in rows]
        with self.assertRaises(ValueError):post.process(self.root,"16:9",{"action":"post_render","clips":clips})
        for x in rows:post.process(self.root,"16:9",{"action":"post_approve","id":x["id"],"review":True})
        music=self.root/"music.wav"
        subprocess.run([media._tool("ffmpeg"),"-v","error","-f","lavfi","-i","sine=frequency=660:sample_rate=48000","-t","2",str(music)],check=True,timeout=90)
        r=post.process(self.root,"16:9",{"action":"post_render","clips":clips,"tracks":[{"path":"music.wav","offset":0,"volume":.15}],"resolution":"1080p"})["export"]
        info=media.probe_media(self.root/r["path"])
        self.assertEqual((info["width"],info["height"]),(1920,1080))
        self.assertTrue(info["has_audio"])
        self.assertAlmostEqual(info["duration_seconds"],1.6,delta=.2)
        self.assertEqual(r["sources"],h)
        self.assertEqual([media.file_sha256(x) for x in (a,b)],h)
        self.assertEqual(r["upscale"],"LANCZOS_NOT_AI")
        a.write_bytes(b"changed")
        with self.assertRaises(ValueError):post.process(self.root,"16:9",{"action":"post_render","clips":clips})
    def test_no_path_escape(self):
        p=self.video("clip.mp4","green")
        with self.assertRaises(ValueError):post.register(self.root,str(p),"16:9")

if __name__=="__main__":unittest.main()
