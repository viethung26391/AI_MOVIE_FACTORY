import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from tools.remote_tasks import MODULES, TESTS, run_selftest

class RemoteTaskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        for folder,names in [('tools',MODULES),('tests',TESTS)]:
            (self.root/folder).mkdir()
            for name in names:(self.root/folder/name).write_text('pass\n')
    def tearDown(self):self.tmp.cleanup()
    def test_disabled_no_execution(self):
        def runner(*a,**k):self.fail('must not execute')
        self.assertEqual(run_selftest(False,runner=runner)['code'],'LOCAL_SELFTEST_DISABLED')
    def test_fixed_suite_and_sanitized_receipt(self):
        def runner(args,**kw):
            self.assertEqual(tuple(args[-len(TESTS):]),TESTS)
            self.assertFalse(kw['shell']);self.assertEqual(kw['timeout'],120)
            self.assertNotEqual(kw['cwd'],self.root)
            self.assertNotIn('GH_TOKEN',kw['env'])
            self.assertEqual(kw['env']['HOME'],kw['env']['HUNGPV_MOVIE_HOME'])
            self.assertTrue((kw['cwd']/'tools'/'remote_tasks.py').is_file())
            return subprocess.CompletedProcess(args,0,json.dumps({'run':25,'failures':0,'errors':0,'skipped':0,'ok':True}).encode(),b'private log')
        r=run_selftest(True,bundle=self.root,runner=runner)
        self.assertEqual(r['code'],'SELFTEST_PASS');self.assertNotIn('private log',str(r))
    def test_failure_and_invalid_receipt(self):
        for raw,expected in [(b'private text','SELFTEST_BLOCKED'),(b'{}','SELFTEST_RECEIPT_INVALID'),(b'{"run":0,"failures":0,"errors":0,"skipped":0,"ok":true}','SELFTEST_FAIL'),(b'{"run":25,"failures":0,"errors":0,"skipped":1,"ok":true}','SELFTEST_FAIL')]:
            with self.subTest(raw=raw):
                self.assertEqual(run_selftest(True,bundle=self.root,runner=lambda *a,**k:subprocess.CompletedProcess(a,0,raw,b''))['code'],expected)
    def test_timeout(self):
        def runner(*a,**k):raise subprocess.TimeoutExpired(a,120)
        self.assertEqual(run_selftest(True,bundle=self.root,runner=runner)['code'],'SELFTEST_TIMEOUT')
    def test_real_child_runner(self):
        for name in TESTS:
            (self.root/'tests'/name).write_text('import unittest\nclass Sample(unittest.TestCase):\n    def test_one(self): self.assertTrue(True)\n')
        result=run_selftest(True,bundle=self.root)
        self.assertEqual(result['code'],'SELFTEST_PASS')
        self.assertEqual(result['run'],len(TESTS))
    def test_missing_file(self):
        (self.root/'tests'/TESTS[0]).unlink()
        self.assertEqual(run_selftest(True,bundle=self.root)['code'],'SELFTEST_BLOCKED')

if __name__=='__main__':unittest.main()
