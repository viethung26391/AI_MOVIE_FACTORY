"""Apply A2B HF02 from local verified stage. Never replay old UNKNOWN jobs."""
import argparse,os,subprocess,sys,time
from pathlib import Path
from filelock import FileLock
from . import cp07_a2b_managed as old,gpt_gateway_link as link
from .cp07_a2b_menu_patch import OLD,NEW,transform
from .muse2api_manager import GatewayManager
from .local_gateway import muse_keys
from .providers import MuseClient

def check_state(gw):
    gw=Path(gw).absolute()
    if gw.resolve()!=gw:raise RuntimeError('HF02_SCOPE_INVALID')
    for n,h in old.BASE.items():
        expected=old.PACKAGE['payload/'+old.TEXT] if n==old.TEXT else h
        if old.sha(old.read(gw/n))!=expected:raise RuntimeError('HF02_BASELINE_CHANGED: '+n)
    h=old.sha(old.read(gw/old.NATIVE))
    if h not in (OLD,NEW):raise RuntimeError('HF02_NATIVE_CHANGED')
    return h

def stage(home):
    src=home/'gateway'/'A2B_NATIVE_STAGE_01'
    data=old.verified_package(src)
    data['payload/'+old.NATIVE]=transform(data['payload/'+old.NATIVE])
    test=Path(__file__).resolve().parents[1]/'tools'/'a2b_menu_hf02_test.py'
    data['tests/test_menu_hf02.py']=test.read_bytes()
    dest=home/'gateway'/'A2B_NATIVE_STAGE_HF02'
    if dest.resolve()!=dest.absolute():raise RuntimeError('HF02_STAGE_SCOPE')
    for name,raw in data.items():
        p=dest/name
        if p.resolve()!=p.absolute():raise RuntimeError('HF02_STAGE_LINK')
        if p.exists() and old.read(p)!=raw:raise RuntimeError('HF02_STAGE_CHANGED')
        if not p.exists():link.atomic(p,raw)
    subprocess.run([sys.executable,'-m','pytest','-q','-ra',str(dest/'tests'/'test_native.py'),str(dest/'tests'/'test_menu_hf02.py')],cwd=dest,check=True)
    return data['payload/'+old.NATIVE]

def ready(manager,timeout=180):
    # Windows venv launcher PID can differ from authenticated server PID.
    # Verify the lifecycle descriptor, then the declared protocol, not a
    # guessed relationship between the two OS processes.
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        pid=manager.managed_pid()
        if pid is not None:
            client=None
            try:
                keys=muse_keys(manager.directory)
                client=MuseClient(keys['client'],admin_key=keys['admin'])
                caps=client._request('GET','/v1/hf16/text/capabilities',timeout=5)
                if (caps.get('protocol')=='HF16_TEXT_V1'
                    and caps.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1'
                    and {'JSON_OBJECT','JSON_ARRAY','MARKDOWN','TEXT'}.issubset(caps.get('native_artifact_formats',[]))
                    and manager.managed_pid()==pid):
                    print('GATEWAY READY PID:',pid,flush=True);return
            except Exception:pass
            finally:
                if client:client.session.close()
        time.sleep(1)
    raise RuntimeError('HF02_RESTART_NOT_VERIFIED_NO_FORCE_STOP')

def deploy(manager,backup,new):
    gw=manager.directory
    if old.sha(new)!=NEW:raise RuntimeError('HF02_PAYLOAD_HASH')
    h=check_state(gw)
    if manager.managed_pid() is None:raise RuntimeError('HF02_NOT_MANAGED_NO_STOP')
    if h==NEW:
        ready(manager);return
    if backup.exists() or backup.resolve()!=backup.absolute():raise RuntimeError('HF02_BACKUP_ALREADY_EXISTS_REVIEW')
    original=old.read(gw/old.NATIVE)
    manager.stop()
    print('GATEWAY SAFE STOP PASS',flush=True)
    try:
        with old.reserved_port():
            if check_state(gw)!=OLD:raise RuntimeError('HF02_BASELINE_CHANGED_AFTER_STOP')
            backup.mkdir(parents=True)
            link.atomic(backup/old.NATIVE,original)
            link.save(backup/'manifest.json',{'before':OLD,'after':NEW,'filename':old.NATIVE})
            try:
                link.atomic(gw/old.NATIVE,new)
                if check_state(gw)!=NEW:raise RuntimeError('HF02_VERIFY_FAILED')
            except Exception:
                if old.sha(old.read(gw/old.NATIVE))==NEW:link.atomic(gw/old.NATIVE,original)
                raise
    except Exception:
        if check_state(gw)==OLD and not manager.port_busy():
            manager.start();ready(manager)
            print('ORIGINAL A2B GATEWAY RESTORED',flush=True)
        raise
    print('HF02 APPLY SHA256 PASS',flush=True)
    manager.start()
    ready(manager)
    if check_state(gw)!=NEW:raise RuntimeError('HF02_POST_START_HASH')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--shared-tools-quiesced',action='store_true')
    a=p.parse_args()
    if not a.apply or not a.shared_tools_quiesced:raise RuntimeError('EXPLICIT_APPLY_REQUIRED')
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:raise RuntimeError('PYTHON_312_X64_REQUIRED')
    os.environ['PYTHONUTF8']='1';os.environ['PYTHONIOENCODING']='utf-8'
    home=old.HOME;manager=GatewayManager(home)
    with FileLock(str(home/'gateway'/'A2B_NATIVE_PATCH.lock'),timeout=0):
        new=stage(home)
        deploy(manager,home/'gateway'/'A2B_NATIVE_BACKUP_HF02',new)
    print('A2B HF02 UPDATE PASS - NO AI JOB SUBMITTED',flush=True)

if __name__=='__main__':
    try:main()
    except Exception as ex:
        print('A2B HF02 NOT PASS:',type(ex).__name__,str(ex) if type(ex) in (RuntimeError,ValueError) and str(ex).startswith(('HF02_','NATIVE_','EXPLICIT_','PYTHON_')) else '',file=sys.stderr,flush=True)
        raise SystemExit(1)
