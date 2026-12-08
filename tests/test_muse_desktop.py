import os, json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from app import muse_direct_connection as direct, muse_desktop_credentials as credentials
from app.providers import MuseClient, ProviderError, single_video_prompt

class DesktopTests(unittest.TestCase):
    def test_single_video_contract_for_long_requests(self):
        c=MuseClient("fixture",base_url=direct.VM_BASE,allow_vm=True)
        self.addCleanup(c.session.close)
        original="Scene 1: run. Scene 2: speak."
        with patch.object(c,"_request",return_value={}) as req,patch("app.providers._normalize_job",return_value={"jobid":"job-1"}):
            for seconds in (5,10,11,15,30,45,60):
                c.video(original,duration=seconds,size="9:16")
                payload=req.call_args.kwargs["json"]
                sent=payload["prompt"]
                self.assertEqual(payload["duration"],seconds)
                if seconds<=10:
                    self.assertEqual(sent,original)
                else:
                    self.assertTrue(sent.startswith(original))
                    self.assertIn(f"EXACTLY ONE complete final video with a total duration of {seconds} seconds",sent)
                    self.assertIn("Do not split",sent)
                    self.assertEqual(single_video_prompt(sent,seconds),sent)
            self.assertEqual(req.call_count,7)

    def test_long_receipt_preserves_sent_prompt_and_old_status(self):
        with TemporaryDirectory() as td:
            root=Path(td);task="shot-"+"a"*40
            original="One episode, six scenes"
            manifest=direct.make_manifest("movie","project",root,task,"video",original,duration=60,size="9:16")
            client=Mock();client.base=direct.VM_BASE
            client.video.return_value={"jobid":"job-1","status":"started"}
            client.job.return_value={"jobid":"job-1","status":"completed","result":{"assets":[{},{}]}}
            center=direct.Direct(client)
            direct.execute(center,root,manifest,task,"submit",allow_generation=True)
            sent=client.video.call_args.args[0]
            self.assertEqual(sent,single_video_prompt(original,60))
            self.assertEqual(manifest["prompt"],original)
            receipt=json.loads((root/(task+".direct.receipt.json")).read_text(encoding="utf-8"))
            self.assertEqual(receipt["manifest"]["prompt"],sent)
            self.assertEqual(direct.execute(center,root,manifest,task,"status")["state"],"completed")
            with self.assertRaisesRegex(ValueError,"MULTI_VIDEO_INVALID_ASSET"):
                direct.execute(center,root,manifest,task,"collect")
            client.download.assert_not_called()
            client.video.assert_called_once()
            # Historical receipt predating the contract remains readable, without mutation.
            receipt["manifest"]=manifest
            path=root/(task+".direct.receipt.json")
            path.write_text(json.dumps(receipt),encoding="utf-8")
            before=path.read_bytes()
            self.assertEqual(direct.execute(center,root,manifest,task,"status")["state"],"completed")
            self.assertEqual(path.read_bytes(),before)
            client.video.assert_called_once()

    def test_existing_video_recovered_only_when_download_matches(self):
        from app import muse_movie_pilot as pilot
        with TemporaryDirectory() as td:
            root=Path(td).resolve();task="shot-"+"b"*40
            manifest=direct.make_manifest("movie","project",root,task,"video","test",duration=60,size="9:16")
            client=Mock();client.base=direct.VM_BASE
            client.job.return_value={"jobid":"job-1","status":"completed","result":{"assets":[{"type":"video","mime":"video/mp4","assetId":"/v1/media/test.mp4"}]}}
            pilot.save_new(root/(task+".direct.receipt.json"),{"task":task,"kind":"video","job":"job-1","base":client.base,"manifest":manifest})
            dest=root/(task+".mp4");dest.write_bytes(b"original")
            client.download.side_effect=lambda url,path,**kw:path.write_bytes(b"different")
            center=direct.Direct(client)
            with patch.object(direct.media,"_tool",return_value="ffmpeg"),patch.object(direct.media,"quiet_run"):
                with self.assertRaisesRegex(ValueError,"EXISTING_MEDIA_HASH_CONFLICT"):
                    direct.execute(center,root,manifest,task,"collect")
                self.assertEqual(dest.read_bytes(),b"original")
                self.assertFalse((root/(task+".direct.media.json")).exists())
                client.download.side_effect=lambda url,path,**kw:path.write_bytes(b"original")
                out=direct.execute(center,root,manifest,task,"collect")
                self.assertEqual(out["sha256"],direct.media.file_sha256(dest))
                self.assertEqual(direct.execute(center,root,manifest,task,"collect"),out)
                self.assertEqual(client.download.call_count,2)
            client.video.assert_not_called()
    def test_vm_opt_in_and_port(self):
        with self.assertRaises(ProviderError):MuseClient("fixture",base_url=direct.VM_BASE)
        c=MuseClient("fixture",base_url=direct.VM_BASE,allow_vm=True)
        self.addCleanup(c.session.close)
        self.assertEqual(c.base,direct.VM_BASE)
        self.assertFalse(c.session.trust_env)
        for url in ("http://127.0.0.1:18620","http://192.168.231.3:19610","http://192.168.231.2:19611","http://example.com:19610"):
            with self.assertRaises(ValueError):direct.checked_base(url)
    def test_reject_wrong_gateway(self):
        c=Mock();c.health.return_value={"gateway_models":{"data":[{"id":"flow-image"}]}}
        with self.assertRaises(ValueError):direct.probe(c)
    def test_download_uses_vm_origin(self):
        c=MuseClient("fixture",base_url=direct.VM_BASE,allow_vm=True)
        self.addCleanup(c.session.close)
        response=Mock();response.ok=True;response.is_redirect=False
        response.headers={"Content-Type":"image/png","Content-Length":"128"}
        response.iter_content.return_value=[b"x"*128]
        get=Mock();get.return_value.__enter__=Mock(return_value=response);get.return_value.__exit__=Mock(return_value=False);c.session.get=get
        with TemporaryDirectory() as td:
            p=Path(td)/"test.png"
            c.download("http://127.0.0.1:19610/v1/media/example.png",p,expected_kind="image")
            self.assertEqual(get.call_args.args[0],direct.VM_BASE+"/v1/media/example.png")
            with self.assertRaises(ProviderError):c.download("http://192.168.231.3:19610/v1/media/example.png",p)
            self.assertEqual(get.call_count,1)
    @unittest.skipUnless(os.name=="nt","DPAPI requires Windows")
    def test_dpapi_roundtrip(self):
        with TemporaryDirectory() as td:
            s=credentials.Store(td);key="fixture-not-real-token"
            s.save(direct.VM_BASE,key)
            self.assertNotIn(key.encode(),s.path.read_bytes())
            self.assertEqual(s.read(),{"base":direct.VM_BASE,"token":key})
            s.clear();self.assertIsNone(s.read())

if __name__=="__main__":unittest.main()
