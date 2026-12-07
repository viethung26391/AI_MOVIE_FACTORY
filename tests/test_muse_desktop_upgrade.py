"""Upgrade handshake tests with no running processes and no Muse traffic."""
import hashlib,json,unittest,urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from app import muse_desktop_upgrade as u

def response(raw):
    r=Mock();r.read.return_value=raw;r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False);return r

class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name).resolve()
        self.workspace=hashlib.sha256(json.dumps(str(self.data),ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        self.token="a"*43
        self.identity=response(json.dumps({"product":"HUNGPV_MUSE_DESKTOP_V1","workspace":self.workspace}).encode())
        self.page=response(("<script>fetch('/pilot',{headers:{'X-Local-Session':\""+self.token+"\"},body:JSON.stringify({action:'desktop_exit'})})</script>").encode())
    def test_graceful(self):
        op=Mock();op.open.side_effect=[self.identity,self.page,response(b'{"state":"CLOSED"}')]
        with patch.object(u.urllib.request,"build_opener",return_value=op):u.close(self.data)
        req=op.open.call_args.args[0]
        self.assertEqual(req.full_url,u.BASE+"/pilot")
        self.assertEqual(json.loads(req.data),{"action":"desktop_exit"})
        self.assertEqual(req.get_header("X-local-session"),self.token)
    def test_wrong_workspace_never_posts(self):
        op=Mock();op.open.return_value=response(b'{"product":"HUNGPV_MUSE_DESKTOP_V1","workspace":"different"}')
        with patch.object(u.urllib.request,"build_opener",return_value=op),self.assertRaises(ValueError):u.close(self.data)
        self.assertEqual(op.open.call_count,1)
    def test_busy_refuses_exit(self):
        op=Mock();op.open.side_effect=[self.identity,self.page,urllib.error.HTTPError(u.BASE,409,"busy",{},None)]
        with patch.object(u.urllib.request,"build_opener",return_value=op),self.assertRaises(urllib.error.HTTPError):u.close(self.data)
        self.assertEqual(op.open.call_count,3)

if __name__=="__main__":unittest.main()
