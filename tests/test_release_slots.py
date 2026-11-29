import hashlib,json,tempfile,unittest
from pathlib import Path
from tools.release_slots import Slots,SlotError,MANIFEST

class SlotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.home=self.root/'registry';self.s=Slots(self.home)
    def tearDown(self):self.s.close();self.tmp.cleanup()
    def build(self,name,text):
        r=self.root/name;(r/'app').mkdir(parents=True)
        files={'app/main.py':text.encode(),'requirements.txt':b''}
        for p,b in files.items():(r/p).write_bytes(b)
        raw=json.dumps({'schema':1,'files':{p:hashlib.sha256(b).hexdigest() for p,b in files.items()}}).encode()
        (r/MANIFEST).write_bytes(raw);return r,hashlib.sha256(raw).hexdigest()
    def register(self,name):
        r,a=self.build(name,name);return self.s.prepare(r,a)
    def test_select_confirm_rollback(self):
        a=self.register('a');b=self.register('b');self.s.select(a,None);self.s.confirm(a)
        self.s.select(b,a);self.assertEqual(self.s.status()['active'],a);self.s.confirm(b)
        self.assertEqual(self.s.rollback(b),a);self.assertEqual(self.s.status()['active'],a)
    def test_pending_survives_restart(self):
        a=self.register('a');self.s.select(a,None);self.s.close();self.s=Slots(self.home)
        self.assertEqual(self.s.status(),{'active':None,'previous':None,'pending':a});self.s.abort(a)
        self.assertIsNone(self.s.status()['pending'])
    def test_tamper_blocks_confirm(self):
        a=self.register('a');self.s.select(a,None);(self.s.releases/a/'app/main.py').write_text('tampered')
        with self.assertRaisesRegex(SlotError,'FILE_HASH_MISMATCH'):self.s.confirm(a)
        self.assertIsNone(self.s.status()['active'])
    def test_wrong_approval(self):
        r,a=self.build('a','a')
        with self.assertRaisesRegex(SlotError,'MANIFEST_HASH_MISMATCH'):self.s.prepare(r,'0'*64)
        self.assertEqual(list(self.s.releases.iterdir()),[])
    def test_expected_pointer_and_pending_guard(self):
        a=self.register('a');b=self.register('b')
        with self.assertRaisesRegex(SlotError,'ACTIVE_CHANGED'):self.s.select(a,b)
        self.s.select(a,None)
        with self.assertRaisesRegex(SlotError,'PENDING_REVIEW_REQUIRED'):self.s.select(b,None)
    def test_no_previous(self):
        a=self.register('a');self.s.select(a,None);self.s.confirm(a)
        with self.assertRaisesRegex(SlotError,'NO_PREVIOUS_RELEASE'):self.s.rollback(a)
    def test_only_manifest_files_copied(self):
        r,a=self.build('a','a');(r/'runtime.db').write_bytes(b'private')
        self.s.prepare(r,a);self.assertFalse((self.s.releases/a/'runtime.db').exists());self.assertTrue((r/'runtime.db').exists())
    def test_bad_previous_blocks_rollback(self):
        a=self.register('a');b=self.register('b');self.s.select(a,None);self.s.confirm(a);self.s.select(b,a);self.s.confirm(b)
        (self.s.releases/a/'app/main.py').write_text('bad')
        with self.assertRaises(SlotError):self.s.rollback(b)
        self.assertEqual(self.s.status()['active'],b)

if __name__=='__main__':unittest.main()
