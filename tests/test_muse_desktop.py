import os, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from app import muse_direct_connection as direct, muse_desktop_credentials as credentials
from app.providers import MuseClient, ProviderError

class DesktopTests(unittest.TestCase):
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
