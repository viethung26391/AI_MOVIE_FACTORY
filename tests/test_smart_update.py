import hashlib, json, stat, tempfile, unittest, zipfile
from pathlib import Path
from tools.smart_update import MANIFEST, UpdateError, unpack_verified, safe_name

class ReleaseTests(unittest.TestCase):
    def build(self, root, *, extra=None, bad_hash=False, omitted=False):
        files = {'app/main.py': b'pass\n', 'requirements.txt': b'', 'tests/test_smart_update.py': b'pass\n'}
        hashes = {k: hashlib.sha256(v).hexdigest() for k,v in files.items()}
        if bad_hash: hashes['app/main.py'] = '0'*64
        if omitted: hashes.pop('requirements.txt')
        path = root/'release.zip'
        with zipfile.ZipFile(path,'w') as z:
            for k,v in files.items(): z.writestr(k,v)
            z.writestr(MANIFEST,json.dumps({'schema':1,'files':hashes}))
            if extra: z.writestr(*extra)
        return path
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'out'
            unpack_verified(self.build(root),out)
            self.assertEqual((out/'app/main.py').read_bytes(),b'pass\n')
    def test_bad_hash_and_missing_manifest_entry(self):
        for options in ({'bad_hash':True},{'omitted':True}):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as d:
                root=Path(d); out=root/'out'
                with self.assertRaises(UpdateError): unpack_verified(self.build(root,**options),out)
                self.assertFalse(out.exists())
    def test_traversal_and_windows_paths(self):
        for path in ('../evil','C:/evil','app\\evil','/evil','app/CON.txt','app/a.','app/../evil','.env','app/x.db'):
            with self.subTest(path=path), self.assertRaises(UpdateError): safe_name(path)
    def test_extra_and_case_collision(self):
        for path in ('extra.txt','APP/MAIN.PY','../evil'):
            with self.subTest(path=path), tempfile.TemporaryDirectory() as d:
                root=Path(d); out=root/'out'
                with self.assertRaises(UpdateError): unpack_verified(self.build(root,extra=(path,b'x')),out)
                self.assertFalse(out.exists())
    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); info=zipfile.ZipInfo('link'); info.create_system=3; info.external_attr=(stat.S_IFLNK|0o777)<<16
            with self.assertRaises(UpdateError): unpack_verified(self.build(root,extra=(info,b'../outside')),root/'out')
    def test_never_overwrite_existing_destination(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); out=root/'out'; out.mkdir(); (out/'keep').write_text('old')
            with self.assertRaises(FileExistsError): unpack_verified(self.build(root),out)
            self.assertEqual((out/'keep').read_text(),'old')

if __name__=='__main__': unittest.main()
