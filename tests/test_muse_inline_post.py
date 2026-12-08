"""Inline workflow contract tests: no Muse requests or credits."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from app import muse_studio_post as p

class InlinePostTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.source=self.root/"picture_720p.mp4";self.source.write_bytes(b"draft")
        self.row={"path":self.source.name,"sha256":p.media.file_sha256(self.source),"resolution":"720p","duration":1.0,"sources":["source-id"],"episode":1,"status":"DRAFT_FINAL_REVIEW_REQUIRED","upscale":"NONE"}
        p.save(self.root,{"sources":{},"exports":[self.row]})
    def request(self,action,**extra):
        return {"action":action,"path":self.row["path"],"sha256":self.row["sha256"],"episode":1,**extra}
    def test_upscale_reuse_without_rendering_timeline(self):
        def upscale(source,dest,aspect,target):
            self.assertEqual(source,self.source)
            dest.write_bytes(b"derived")
        def checked(root,aspect,row,decode=False):
            return root/row["path"],{"duration_seconds":1.0}
        with patch.object(p,"verify_sources"),patch.object(p,"checked_export",side_effect=checked),patch.object(p,"upscale_file",side_effect=upscale) as up:
            data=self.request("post_upscale",resolution="4K")
            a=p.process(self.root,"16:9",data)
            b=p.process(self.root,"16:9",data)
            self.assertEqual(a["state"],"UPSCALE_RENDERED")
            self.assertEqual(b["state"],"UPSCALE_REUSED")
            self.assertEqual(a["export"]["sha256"],b["export"]["sha256"])
            self.assertEqual(up.call_count,1)
            self.assertEqual(p.media.file_sha256(self.source),self.row["sha256"])
    def test_final_requires_review(self):
        with patch.object(p,"verify_sources"),patch.object(p,"checked_export",return_value=(self.source,{"duration_seconds":1.0})):
            with self.assertRaises(ValueError):p.process(self.root,"16:9",self.request("post_finalize"))
            out=p.process(self.root,"16:9",self.request("post_finalize",review=True))
            self.assertEqual(out["state"],"FINAL_APPROVED")
            self.assertEqual(p.state(self.root)["exports"][0]["status"],"FINAL_APPROVED")
    def test_finalize_reuses_existing_file_without_render(self):
        before=self.source.read_bytes()
        with patch.object(p,"verify_sources"),patch.object(p,"checked_export",return_value=(self.source,{"duration_seconds":1.0})) as check,patch("app.postproduction.render_edit",side_effect=AssertionError("Must not render")),patch("app.muse_frame_editor.render_segments",side_effect=AssertionError("Must not cut")),patch.object(p,"upscale_file",side_effect=AssertionError("Must not upscale")):
            a=p.process(self.root,"16:9",self.request("post_finalize",review=True))
            b=p.process(self.root,"16:9",self.request("post_finalize",review=True))
            self.assertEqual(a,b)
            self.assertEqual(a["export"]["path"],self.source.name)
            self.assertEqual(a["export"]["sha256"],self.row["sha256"])
            self.assertEqual(check.call_count,2)
        self.assertEqual(self.source.read_bytes(),before)
        self.assertEqual(len(p.state(self.root)["exports"]),1)
        self.assertEqual(list(self.root.glob("EXPORT_*")),[])
    def test_wrong_episode_rejected(self):
        data=self.request("post_finalize",review=True);data["episode"]=2
        with self.assertRaises(ValueError):p.process(self.root,"16:9",data)
    def test_source_must_still_be_approved(self):
        with self.assertRaises(ValueError):p.process(self.root,"16:9",self.request("post_finalize",review=True))
    def test_portrait_sizes(self):
        self.assertEqual(p.output_size("9:16","4K"),(2160,3840))
        self.assertEqual(p.output_size("16:9","2K"),(2560,1440))
if __name__=="__main__":unittest.main()
