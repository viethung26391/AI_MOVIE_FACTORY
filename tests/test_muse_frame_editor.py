"""V2.7 regression: true frame boundaries, source identity, dialogue lock,
preview vs export, real HUD/waveform and actual FFmpeg frame counts."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from app import muse_frame_editor as f,muse_smart_cut as v1

class FrameEditorTests(unittest.TestCase):
    def fixture(self):
        rows=[{"scene":1,"source_id":"a","frames":45,"global_start_frame":0,"duration_ms":1500,"path":"a.mp4","has_audio":True},{"scene":2,"source_id":"b","frames":30,"global_start_frame":45,"duration_ms":1000,"path":"b.mp4","has_audio":False}]
        inv={"schema":v1.SCHEMA,"analysis_id":"fixture","episode":1,"aspect":"16:9","fps":30,"total_frames":75,"total_ms":2500,"target_ms":None,"scenes":rows}
        a,b=rows
        plan={"schema":f.SCHEMA,"analysis_id":"fixture","source_info":{"fps":30,"total_frames":75,"optimized_frames":69},"keep_segments":[f.stamp(a,0,1),f.stamp(a,7,45),f.stamp(b,0,30)],"discard_segments":[{**f.stamp(a,1,7),"reason":"Idle","confidence":"HIGH"}],"protected_dialogue":[],"qa_alerts":[]}
        return inv,plan
    def validate(self,inv,plan,edits=None):
        with patch.object(v1,"resolve_inventory",return_value=inv):
            return f.validate(None,"16:9",{"plan":plan,"edits":edits})
    def test_exact_one_frame_and_before_after(self):
        inv,p=self.fixture();r=self.validate(inv,p)
        self.assertEqual(r["total_frames"],69)
        self.assertEqual(r["segments"][0]["end_frame_exclusive"],1)
        self.assertEqual(f.preview_variant(r,"before")["total_frames"],75)
        self.assertEqual(f.preview_variant(r,"discard",0)["total_frames"],6)
        self.assertEqual(f.preview_variant(r,"after")["total_frames"],69)
        e=[{"index":0,"enabled":False,"start_frame":1,"end_frame_exclusive":7}]
        self.assertEqual(self.validate(inv,p,e)["total_frames"],75)
        e[0].update(enabled=True,start_frame=2,end_frame_exclusive=7)
        self.assertEqual(self.validate(inv,p,e)["total_frames"],70)
    def test_dialogue_padding_and_qa(self):
        inv,p=self.fixture();a=inv["scenes"][0]
        p["protected_dialogue"]=[{**f.stamp(a,10,20),"dialogue":"Hi"}]
        p["qa_alerts"]=[{**f.stamp(a,1,7),"severity":"HIGH","issue_type":"PROMPT_TEXT_LEAK","recommended_action":"RERENDER_SCENE","detail":"Text on prop"}]
        r=self.validate(inv,p);self.assertEqual(len(r["blocked"]),1)
        with self.assertRaisesRegex(ValueError,"Protected dialogue"):
            f.output(None,"16:9",{},r,True)
        e=[{"index":0,"enabled":False,"start_frame":1,"end_frame_exclusive":7}]
        r=self.validate(inv,p,e);self.assertEqual(r["blocked"],[])
        with self.assertRaisesRegex(ValueError,"Acknowledge"):
            f.output(None,"16:9",{"review":True},r)
    def test_reject_wrong_global_hash_partition_count(self):
        for kind in ("global","hash","partition","count"):
            inv,p=self.fixture()
            if kind=="global":p["keep_segments"][2]["global_start_frame"]+=1
            elif kind=="hash":p["discard_segments"][0]["source_id"]="stale"
            elif kind=="partition":p["discard_segments"]=[]
            else:p["source_info"]["optimized_frames"]+=1
            with self.assertRaises(ValueError):self.validate(inv,p)
    def test_low_confidence_default_unselected_and_v1(self):
        inv,p=self.fixture();p["discard_segments"][0]["confidence"]="LOW"
        self.assertEqual(self.validate(inv,p)["total_frames"],75)
        old={"schema":v1.SCHEMA,"analysis_id":"fixture","scenes":[{"scene":1,"source_id":"a","keep":[{"start_ms":0,"end_ms":500},{"start_ms":1000,"end_ms":1500}],"notes":"Legacy"},{"scene":2,"source_id":"b","keep":[{"start_ms":0,"end_ms":1000}],"notes":"Keep"}]}
        with patch.object(v1,"resolve_inventory",return_value=inv):
            r=f.validate(None,"16:9",{"plan":old})
        self.assertEqual(r["plan"]["source_info"]["optimized_frames"],60)
        self.assertEqual(r["total_frames"],75)
    def test_real_render_hud_and_waveform(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            inv,p=self.fixture()
            v1._ff(["-f","lavfi","-i","testsrc2=size=1280x720:rate=24","-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","1.5","-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-c:a","aac",root/"a.mp4"])
            v1._ff(["-f","lavfi","-i","color=blue:size=1280x720:rate=30","-t","1","-c:v","libx264","-threads","2","-pix_fmt","yuv420p",root/"b.mp4"])
            for r in inv["scenes"]:r["source_id"]=f.media.file_sha256(root/r["path"])
            for k in ("keep_segments","discard_segments"):
                for s in p[k]:s["source_id"]=inv["scenes"][s["scene"]-1]["source_id"]
            result=self.validate(inv,p)
            dest=root/"final.mp4";info=f.render_segments(root,"16:9",result,dest)
            self.assertEqual(v1._count_frames(dest),69)
            self.assertEqual((info["width"],info["height"]),(1280,720))
            before=root/"before.mp4";f.render_segments(root,"16:9",f.preview_variant(result,"before"),before,True)
            self.assertEqual(v1._count_frames(before),75)
            waveform=f.timeline_waveform(root,"16:9",inv)
            self.assertEqual(len(waveform[inv["scenes"][0]["source_id"]]),45)
            self.assertGreater(max(waveform[inv["scenes"][0]["source_id"]]),0)
            self.assertEqual(max(waveform[inv["scenes"][1]["source_id"]]),0)
            # Full V2 export using two real sources; request identity and all source hashes remain unchanged.
            with patch.object(v1,"request_inventory",return_value=inv):
                proxy=v1.export(root,"16:9",{"frame_v2":True})
            self.assertEqual(proxy["analysis"]["output_schema"],f.SCHEMA)
            self.assertEqual(proxy["schema_document"]["properties"]["schema"]["const"],f.SCHEMA)
            q=root/proxy["analysis"]["proxy"]["path"]
            self.assertEqual(v1._count_frames(q),75)
            self.assertEqual(f.media.probe_media(q)["height"],754)
            self.assertIn("fixture",proxy["prompt_text"])
            for r in inv["scenes"]:self.assertEqual(f.media.file_sha256(root/r["path"]),r["source_id"])
if __name__=="__main__":unittest.main()
