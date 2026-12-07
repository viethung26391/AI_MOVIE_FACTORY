"""Smart Cut contract and real local FFmpeg proxy acceptance; no Muse or Gemini calls."""
import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from app import muse_smart_cut as sc

class SmartCutTests(unittest.TestCase):
    def inventory(self):
        return {"schema":sc.SCHEMA,"analysis_id":"test-analysis","fps":30,"grid_ms":500,"total_frames":90,"total_ms":3000,"scenes":[
            {"scene":1,"source_id":"a","duration_ms":1500,"frames":45,"global_start_frame":0,"global_start_ms":0,"global_end_ms":1500,"has_audio":True,"path":"a.mp4"},
            {"scene":2,"source_id":"b","duration_ms":1500,"frames":45,"global_start_frame":45,"global_start_ms":1500,"global_end_ms":3000,"has_audio":False,"path":"b.mp4"}]}
    def plan(self):
        return {"schema":sc.SCHEMA,"analysis_id":"test-analysis","scenes":[
            {"scene":1,"source_id":"a","keep":[{"start_ms":0,"end_ms":500},{"start_ms":1000,"end_ms":1500}],"notes":"Remove middle pause"},
            {"scene":2,"source_id":"b","keep":[{"start_ms":0,"end_ms":1500}],"notes":"Keep"}]}
    def validate(self,plan):
        with patch.object(sc,"request_inventory",return_value=self.inventory()):
            return sc.validate(None,"16:9",{"plan":plan})
    def test_internal_cut(self):
        r=self.validate(self.plan())
        self.assertEqual(r["duration_ms"],2500)
        self.assertEqual(r["clips"],[{"id":"a","in":0,"out":.5},{"id":"a","in":1,"out":1.5},{"id":"b","in":0,"out":1.5}])
    def test_invalid_grid_overlap_and_stale(self):
        for field,value in (("start_ms",100),("end_ms",700),("end_ms",2000)):
            p=self.plan();p["scenes"][0]["keep"][0][field]=value
            with self.assertRaises(ValueError):self.validate(p)
        p=self.plan();p["scenes"][0]["keep"][1]["start_ms"]=0
        with self.assertRaises(ValueError):self.validate(p)
        p=self.plan();p["analysis_id"]="old"
        with self.assertRaises(ValueError):self.validate(p)
    def test_missing_or_reordered_scenes(self):
        p=self.plan();p["scenes"].reverse()
        with self.assertRaises(ValueError):self.validate(p)
        p=self.plan();p["scenes"].pop()
        with self.assertRaises(ValueError):self.validate(p)
    def test_real_proxy_with_audio_and_silent_scene(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();inv=self.inventory()
            sc._ff(["-f","lavfi","-i","testsrc2=size=1280x720:rate=30","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","1.5","-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-c:a","aac",root/"a.mp4"])
            sc._ff(["-f","lavfi","-i","color=blue:size=1280x720:rate=30","-t","1.5","-c:v","libx264","-threads","2","-pix_fmt","yuv420p",root/"b.mp4"])
            for r in inv["scenes"]:r["source_id"]=sc.media.file_sha256(root/r["path"])
            with patch.object(sc,"request_inventory",return_value=inv):
                x=sc.export(root,"16:9",{})
            proxy=root/x["analysis"]["proxy"]["path"]
            self.assertEqual(sc._count_frames(proxy),90)
            info=sc.media.probe_media(proxy)
            self.assertEqual((info["width"],info["height"]),(640,580))
            self.assertEqual(x["analysis"]["proxy"]["sample_interval_ms"],500)
            self.assertEqual(x["analysis"]["proxy"]["main_height"],360)
            self.assertTrue(info["has_audio"])
            self.assertEqual(sum(r["sample_count"] for r in x["analysis"]["thumbnails"]),6)
            for r in inv["scenes"]:self.assertEqual(sc.media.file_sha256(root/r["path"]),r["source_id"])
    def test_portrait_embedded_odd_sample_count(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            src=root/"main.mp4";dst=root/"embedded.mp4"
            sc._ff(["-f","lavfi","-i","testsrc2=size=360x640:rate=30","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","3.5","-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-c:a","aac",src])
            h=sc.media.file_sha256(src)
            info=sc.embedded_proxy(src,dst,360,640,sc._font(),105)
            self.assertEqual((info["width"],info["height"]),(360,1000))
            self.assertEqual(sc._count_frames(dst),105)
            self.assertTrue(info["has_audio"])
            self.assertEqual(sc.media.file_sha256(src),h)
if __name__=="__main__":unittest.main()
