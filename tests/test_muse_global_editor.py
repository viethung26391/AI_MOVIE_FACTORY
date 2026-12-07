"""V2.8 regression for global cut contract and actual clean-master pipeline."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from app import muse_global_editor as g, muse_frame_editor as f, muse_smart_cut as v1

class GlobalEditorTests(unittest.TestCase):
    def fixture(self):
        rows=[{"scene":1,"source_id":"a","frames":45,"global_start_frame":0,"duration_ms":1500,"path":"a.mp4","has_audio":True},{"scene":2,"source_id":"b","frames":30,"global_start_frame":45,"duration_ms":1000,"path":"b.mp4","has_audio":False}]
        source={"schema":v1.SCHEMA,"analysis_id":"fixture","episode":1,"aspect":"16:9","fps":30,"total_frames":75,"total_ms":2500,"target_ms":None,"scenes":rows}
        x={"analysis_id":"id","master":{"path":"master.mkv","sha256":"master"},"total_frames":75,"total_ms":2500,"episode":1,"aspect":"16:9","scenes":rows}
        p={"schema":g.SCHEMA,"analysis_id":"id","master_sha256":"master","fps":30,"total_frames":75,"discard_segments":[{"start_frame":43,"end_frame_exclusive":48,"reason":"Bỏ đoạn thừa","confidence":"HIGH"}],"protected_dialogue":[],"qa_alerts":[]}
        return source,x,p
    def test_cross_scene_and_exact_count(self):
        _,x,p=self.fixture()
        v=g.parse(x,p)
        self.assertEqual(v["total_frames"],70)
        self.assertEqual([(s["start_frame"],s["end_frame_exclusive"]) for s in v["segments"]],[(0,43),(48,75)])
        self.assertEqual(v["inventory"]["scenes"][0]["source_id"],"master")
        self.assertEqual(f.preview_variant(v,"before")["total_frames"],75)
        self.assertEqual(f.preview_variant(v,"discard",0)["total_frames"],5)
    def test_safety(self):
        _,x,p=self.fixture()
        p["protected_dialogue"]=[{"start_frame":48,"end_frame_exclusive":53,"dialogue":"Hi"}]
        self.assertTrue(g.parse(x,p)["blocked"])
        p["discard_segments"][0]["confidence"]="LOW"
        self.assertEqual(g.parse(x,p)["total_frames"],75)
        p["master_sha256"]="wrong"
        with self.assertRaises(ValueError):g.parse(x,p)
    def test_short_and_invalid(self):
        _,x,p=self.fixture()
        p["discard_segments"][0].update(start_frame=1,end_frame_exclusive=48)
        self.assertTrue(g.parse(x,p)["warnings"])
        p["discard_segments"].append({"start_frame":47,"end_frame_exclusive":50,"reason":"Trùng","confidence":"LOW"})
        with self.assertRaises(ValueError):g.parse(x,p)
    def test_real_master_proxy_preview(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve();source,_,p=self.fixture()
            v1._ff(["-f","lavfi","-i","testsrc2=size=1280x720:rate=24","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","1.5","-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-c:a","aac",root/"a.mp4"])
            v1._ff(["-f","lavfi","-i","color=blue:size=1280x720:rate=30","-t","1","-c:v","libx264","-threads","2","-pix_fmt","yuv420p",root/"b.mp4"])
            for r in source["scenes"]:r["source_id"]=f.media.file_sha256(root/r["path"])
            with patch.object(v1,"request_inventory",return_value=source):
                a=g.export(root,"16:9",{})
                b=g.export(root,"16:9",{})
                x=a["analysis"]
                self.assertNotEqual(x["analysis_id"],b["analysis"]["analysis_id"])
                self.assertNotEqual(x["filenames"]["video"],b["analysis"]["filenames"]["video"])
                self.assertIn(x["filenames"]["result"],a["prompt_text"])
                self.assertIn("VIETNAMESE",a["prompt_text"])
                self.assertEqual(v1._count_frames(root/x["master"]["path"]),75)
                self.assertEqual(v1._count_frames(root/x["proxy"]["path"]),75)
                p.update(analysis_id=x["analysis_id"],master_sha256=x["master"]["sha256"])
                v=g.validate(root,"16:9",{"plan":p})
                self.assertEqual(v["total_frames"],70)
                prev=f.output(root,"16:9",{"episode":1,"mode":"after"},v,preview=True)
                g.check_preview(root,{"preview_path":prev["export"]["path"]},v)
                final=f.output(root,"16:9",{"episode":1,"review":True},v)
                self.assertEqual(v1._count_frames(root/final["export"]["path"]),70)
                self.assertEqual(final["export"]["sources"],[r["source_id"] for r in source["scenes"]])
                self.assertEqual(f.media.file_sha256(root/x["master"]["path"]),x["master"]["sha256"])
                for r in source["scenes"]:self.assertEqual(f.media.file_sha256(root/r["path"]),r["source_id"])
if __name__=="__main__":unittest.main()
