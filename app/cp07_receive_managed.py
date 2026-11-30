"""Apply only exact A2B HF02 -> screenplay receive hardening, with staged tests.
Never sends an AI job. Refuse active/non-managed gateway, mismatched hashes.
"""
import argparse,sys,subprocess
from pathlib import Path
from filelock import FileLock
from . import cp07_a2b_managed as old,gpt_gateway_link as link
from . import cp07_receive_patch as p
from .cp07_a2b_menu_patch import transform
from .cp07_a2b_menu_hotfix import ready
from .muse2api_manager import GatewayManager

OLD={'engine.py':p.BASE_ENGINE,old.NATIVE:p.BASE_NATIVE}
NEW={'engine.py':p.NEW_ENGINE,old.NATIVE:p.NEW_NATIVE}
def state(gw):
    gw=Path(gw).absolute()
    if gw.resolve()!=gw:raise RuntimeError('RECEIVE_GATEWAY_SCOPE')
    for name,h in old.BASE.items():
        if name=='engine.py':continue
        expected=old.PACKAGE['payload/'+old.TEXT] if name==old.TEXT else h
        if p.sha(old.read(gw/name))!=expected:raise RuntimeError('RECEIVE_BASELINE_CHANGED: '+name)
    actual={name:p.sha(old.read(gw/name)) for name in OLD}
    if actual==OLD:return 'BASE'
    if actual==NEW:return 'NEW'
    raise RuntimeError('RECEIVE_MIXED_OR_UNKNOWN_BASELINE')

def stage(home,gw):
    data=old.verified_package(home/'gateway'/'A2B_NATIVE_STAGE_01')
    base_native=transform(data['payload/'+old.NATIVE])
    baseline=state(gw)
    eng=old.read(gw/'engine.py')
    new_engine=p.engine_patch(eng) if baseline=='BASE' else eng
    new_native=p.native_patch(base_native)
    root=Path(__file__).resolve().parents[1]
    data['payload/'+old.NATIVE]=new_native
    data['engine_patched.py']=new_engine
    data['tests/test_menu_hf02.py']=(root/'tools'/'a2b_menu_hf02_test.py').read_bytes()
    data['tests/test_receive_new.py']=(root/'tools'/'cp07_receive_gateway_test.py').read_bytes()
    dest=home/'gateway'/'CP07_RECEIVE_STAGE_01'
    if dest.resolve()!=dest.absolute():raise RuntimeError('RECEIVE_STAGE_SCOPE')
    for name,raw in data.items():
        f=dest/name
        if f.resolve()!=f.absolute():raise RuntimeError('RECEIVE_STAGE_LINK')
        if f.exists() and old.read(f)!=raw:raise RuntimeError('RECEIVE_STAGE_CHANGED')
        if not f.exists():link.atomic(f,raw)
    subprocess.run([sys.executable,'-m','pytest','-q','-ra',str(dest/'tests'/'test_native.py'),
                    str(dest/'tests'/'test_menu_hf02.py'),str(dest/'tests'/'test_receive_new.py')],cwd=dest,check=True)
    return {'engine.py':new_engine,old.NATIVE:new_native}

def deploy(manager,backup,data):
    gw=manager.directory
    if {n:p.sha(v) for n,v in data.items()}!=NEW:raise RuntimeError('RECEIVE_PAYLOAD_HASH')
    initial=state(gw)
    if manager.managed_pid() is None:raise RuntimeError('RECEIVE_NOT_MANAGED_NO_STOP')
    if initial=='NEW':ready(manager);return
    if backup.exists() or backup.resolve()!=backup.absolute():raise RuntimeError('RECEIVE_BACKUP_EXISTS')
    originals={n:old.read(gw/n) for n in OLD}
    if {n:p.sha(v) for n,v in originals.items()}!=OLD:raise RuntimeError('RECEIVE_ORIGINAL_HASH')
    backup.mkdir(parents=True)
    for n,raw in originals.items():link.atomic(backup/n,raw)
    link.save(backup/'manifest.json',{'before':OLD,'after':NEW})
    if {n:p.sha(old.read(backup/n)) for n in OLD}!=OLD:raise RuntimeError('RECEIVE_BACKUP_HASH')
    manager.stop()
    try:
        with old.reserved_port():
            if state(gw)!='BASE':raise RuntimeError('RECEIVE_CHANGED_AFTER_STOP')
            try:
                for n,raw in data.items():link.atomic(gw/n,raw)
                if state(gw)!='NEW':raise RuntimeError('RECEIVE_APPLY_VERIFY')
            except Exception:
                for n,raw in originals.items():
                    if p.sha(old.read(gw/n))==NEW[n]:link.atomic(gw/n,raw)
                raise
    except Exception:
        if state(gw)=='BASE' and not manager.port_busy():
            manager.start();ready(manager)
        raise
    manager.start()
    ready(manager)
    if state(gw)!='NEW':raise RuntimeError('RECEIVE_POST_START_HASH')
    print('CP07 RECEIVE GATEWAY SHA256 + READY PASS',flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--shared-tools-quiesced',action='store_true')
    a=parser.parse_args()
    if not (a.apply and a.shared_tools_quiesced):raise RuntimeError('EXPLICIT_APPLY_REQUIRED')
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:raise RuntimeError('PYTHON_312_X64_REQUIRED')
    home=old.HOME;manager=GatewayManager(home)
    with FileLock(str(home/'gateway'/'A2B_NATIVE_PATCH.lock'),timeout=0):
        payload=stage(home,manager.directory)
        deploy(manager,home/'gateway'/'CP07_RECEIVE_BACKUP_01',payload)
    print('CP07 SCREENPLAY RECEIVE UPDATE PASS - NO AI JOB SUBMITTED',flush=True)

if __name__=='__main__':
    try:main()
    except Exception as ex:
        print('CP07 RECEIVE NOT PASS:',str(ex) if type(ex) in (ValueError,RuntimeError) and str(ex).startswith(('RECEIVE_','CP07_','PYTHON_','EXPLICIT_')) else type(ex).__name__,file=sys.stderr)
        raise SystemExit(1)
