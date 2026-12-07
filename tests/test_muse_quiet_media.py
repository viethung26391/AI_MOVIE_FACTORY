"""Console-free media process contract; no Muse calls."""
import os, subprocess, sys, unittest
from unittest.mock import patch, Mock
from app import media

class QuietMediaTests(unittest.TestCase):
    def test_windows_options(self):
        opts=media.media_process_options({"creationflags":0,"capture_output":True,"timeout":30},"nt")
        self.assertTrue(opts["creationflags"] & getattr(subprocess,"CREATE_NO_WINDOW",0x08000000))
        self.assertTrue(opts["capture_output"])
        self.assertEqual(opts["timeout"],30)
        self.assertEqual(opts["stdin"],subprocess.DEVNULL)
    def test_non_windows_options(self):
        self.assertNotIn("creationflags",media.media_process_options({},"posix"))
    def test_input_not_overridden(self):
        self.assertNotIn("stdin",media.media_process_options({"input":b"test"},"nt"))
    def test_explicit_flags_and_pipes_preserved(self):
        opts=media.media_process_options({"creationflags":0x200,"stdout":subprocess.PIPE,"stderr":subprocess.PIPE},"nt")
        self.assertTrue(opts["creationflags"] & 0x200)
        self.assertEqual(opts["stdout"],subprocess.PIPE)
        self.assertEqual(opts["stderr"],subprocess.PIPE)
    def test_actual_child_output(self):
        r=media.quiet_run([sys.executable,"-c","print('QUIET_MEDIA_PASS')"],capture_output=True,check=True,timeout=10)
        self.assertEqual(r.stdout.strip(),b"QUIET_MEDIA_PASS")
    def test_actual_popen_output(self):
        with media.quiet_popen([sys.executable,"-c","print('QUIET_PROGRESS_PASS')"],stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
            out,err=p.communicate(timeout=10)
            self.assertEqual(p.returncode,0)
            self.assertEqual(out.strip(),b"QUIET_PROGRESS_PASS")

if __name__=="__main__":unittest.main()
