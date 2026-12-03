"""P4: locally enabled, fixed self-test task; no repository code from requests."""
from __future__ import annotations
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

TASK = 'RUN_CONTROL_SELFTEST'
MODULES = ('smart_update.py', 'sync_agent.py', 'source_sync.py', 'remote_tasks.py', 'release_slots.py')
TESTS = ('test_smart_update.py', 'test_sync_agent.py', 'test_source_sync.py', 'test_remote_tasks.py', 'test_release_slots.py')
MAX_FILE = 512 * 1024
CHILD = """import json, sys, unittest
sys.path.insert(0, sys.argv[1])
loader=unittest.TestLoader()
suite=unittest.TestSuite()
for name in sys.argv[2:]:
    suite.addTests(loader.discover(sys.argv[1]+'/tests',pattern=name))
result=unittest.TextTestRunner(verbosity=0).run(suite)
print(json.dumps({'run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'ok':result.wasSuccessful()}))
"""

def copy_fixed(src, dst):
    if src.is_symlink() or not src.is_file():
        raise ValueError('SELFTEST_FILE_UNSAFE')
    info = src.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE or getattr(info,'st_file_attributes',0) & 1024:
        raise ValueError('SELFTEST_FILE_UNSAFE')
    shutil.copyfile(src,dst)

def run_selftest(enabled, *, bundle=None, runner=subprocess.run):
    if not enabled:
        return {'code':'LOCAL_SELFTEST_DISABLED'}
    # The default bundle is the locally installed Control Center, not --root.
    bundle = Path(bundle or Path(__file__).resolve().parents[1]).resolve()
    try:
        with tempfile.TemporaryDirectory(prefix='hungpv_control_selftest_') as d:
            temp=Path(d)
            for folder,names in (('tools',MODULES),('tests',TESTS)):
                (temp/folder).mkdir()
                if (bundle/folder).is_symlink(): raise ValueError('SELFTEST_FOLDER_UNSAFE')
                for name in names: copy_fixed(bundle/folder/name,temp/folder/name)
            home=temp/'home';home.mkdir()
            env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','SYSTEMDRIVE'}}
            env.update(HOME=str(home),USERPROFILE=str(home),LOCALAPPDATA=str(home),APPDATA=str(home),TEMP=str(home),TMP=str(home),HUNGPV_MOVIE_HOME=str(home),HUNGPV_DISABLE_AUTO_GATEWAYS='1',QT_QPA_PLATFORM='offscreen',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_AUTHOR_NAME='Control Test',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Control Test',GIT_COMMITTER_EMAIL='test@example.invalid')
            result=runner([sys.executable,'-I','-c',CHILD,str(temp),*TESTS],cwd=temp,env=env,capture_output=True,timeout=120,shell=False)
            if result.returncode or len(result.stdout)>65536: return {'code':'SELFTEST_PROCESS_FAILED'}
            data=json.loads(result.stdout.decode().splitlines()[-1])
            keys={'run','failures','errors','skipped','ok'}
            if not isinstance(data,dict) or set(data)!=keys or type(data['ok']) is not bool or any(type(data[k]) is not int or not 0<=data[k]<=10000 for k in keys-{'ok'}):
                return {'code':'SELFTEST_RECEIPT_INVALID'}
            passed=data['ok'] and data['run']>=len(TESTS) and not any(data[k] for k in ('failures','errors','skipped'))
            return {'code':'SELFTEST_PASS' if passed else 'SELFTEST_FAIL',**data}
    except subprocess.TimeoutExpired:
        return {'code':'SELFTEST_TIMEOUT'}
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        return {'code':'SELFTEST_BLOCKED'}
