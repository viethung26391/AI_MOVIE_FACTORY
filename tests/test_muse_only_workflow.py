"""Offline tests for the Muse-only connection and Gemini cut adapter."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_direct_connection as direct, muse_gemini_edit as gem

class MuseOnlyTests(unittest.TestCase):
    def test_token_ram_and_probe(self):
        c=Mock();c.base=direct.VM_BASE
        c.health.return_value={"gateway_models":{"data":[{"id":"muse-image"}]}}
        try:
            with patch("app.providers.MuseClient",return_value=c):
                r=direct.configure(c.base,"test-key")
                self.assertEqual(r["state"],"MODELS_REACHABLE")
                self.assertNotIn("test-key",str(r))
                self.assertIsNone(r["production"])
        finally:direct.disconnect()
    def test_no_token_no_dispatch(self):
        direct.disconnect()
        with self.assertRaises(ValueError):direct.Direct.from_saved("movie")
    def test_gemini_plan_hash_and_timing(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);sha="a"*64
            row={"approved":True,"path":"source.mp4"}
            with patch.object(gem.post,"state",return_value={"sources":{sha:row}}),patch.object(gem.post,"verify",return_value=(root/"source.mp4",sha,{"duration_seconds":10,"has_audio":True})):
                d={"ids":[sha],"target_ms":7000,"episode":1,"reviewed_audio":True}
                req=gem.process(root,"16:9",dict(d,action="post_gemini_request"))["request"]
                plan=req["example"];plan["clips"][0].update(in_ms=1000,out_ms=8000,reason="Reviewed dialogue boundaries.")
                result=gem.process(root,"16:9",dict(d,action="post_gemini_validate",plan=plan,review=True))
                self.assertEqual(result["clips"],[{"id":sha,"in":1.0,"out":8.0}])
                with self.assertRaises(ValueError):gem.process(root,"16:9",dict(d,action="post_gemini_validate",plan=plan,review=False))
                plan["clips"][0]["sha256"]="b"*64
                with self.assertRaises(ValueError):gem.process(root,"16:9",dict(d,action="post_gemini_validate",plan=plan,review=True))
    def test_unreviewed_audio_protects_full_clip(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);sha="a"*64
            with patch.object(gem.post,"state",return_value={"sources":{sha:{"approved":True,"path":"source.mp4"}}}),patch.object(gem.post,"verify",return_value=(root/"source.mp4",sha,{"duration_seconds":10,"has_audio":True})):
                d={"ids":[sha],"target_ms":7000,"episode":1}
                plan=gem.process(root,"16:9",dict(d,action="post_gemini_request"))["request"]["example"]
                plan["clips"][0].update(in_ms=1000,out_ms=8000,reason="Trim")
                with self.assertRaises(ValueError):gem.process(root,"16:9",dict(d,action="post_gemini_validate",plan=plan,review=True))

if __name__=="__main__":unittest.main()
