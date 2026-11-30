"""A2B managed deployment using the exact Windows-tested A2A payload.

No new manual ZIP transfer. Reuse local A2A package, verify pinned hashes,
test before stopping, invoke the existing authenticated lifecycle manager.
Other legacy applications must be quiesced: they do not honor our lock.
"""
import argparse, hashlib, json, os, socket, subprocess, sys, time, zipfile
from contextlib import contextmanager
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .muse2api_manager import GatewayManager
from .local_gateway import muse_keys
from .providers import MuseClient

HOME=Path.home()/'Documents'/'HungPV_AI_Movie_Studio_R1'
TEXT='hf16_text_jobs.py'
NATIVE='hf16_native_artifacts.py'
BASE={
'app.py':'6c2cc7968afaedfd387e0dc254449976c96075daf10db4c9593a257ba8ad7920',
'engine.py':'745c3766c1d4d5e7b87d6279e5b546d9849a91c4c208c489070e824ae0c02866',
'hf15_media.py':'a09a0f9b354d21c0ec385b40296f73e9727d2f7eb3637d4ad80d2fbf30cfa607',
'hf15_response.py':'378540784f23bf47f5108e7dea195f88e3c1fdee600a5ba4425464d3cf24cece',
'hf16_media_recovery.py':'bce22897f9ca67765daa5287fce26815ab932ebb1590a1b0053ab90e95a604a7',
TEXT:'fe0266a6b72e221a849dee8d2eb49cf2db349c7540cc1df38a27f4a05a9b4364'}
PACKAGE={
'payload/'+NATIVE:'ad2f3ffa2d7b5753c747aedef9640233b66199719938545ebe4f943df345b05d',
'payload/'+TEXT:'acf562c9a0d9745b24142aea5660e57c0cf74f522096d98f7fd2ad068ae062b7',
'test_support/hf15_response.py':BASE['hf15_response.py'],
'tests/test_native.py':'9099ae8b182e87908367b8fd4c8ae5613a0a09d35914ad9d37594f9ff5f33d17'}
ZIP_HASH='654d56c0990fedf5b795793c65cb3376720afc3faf02cb019d6192909e1ac672'

def sha(raw):return hashlib.sha256(raw).hexdigest()

def read(path):
    path=Path(path)
    if path.resolve()!=path.absolute() or not path.is_file() or path.stat().st_size>2_000_000:
        raise RuntimeError('FILE_SCOPE_OR_SIZE_INVALID: '+path.name)
    return path.read_bytes()

def verified_package(source):
    source=Path(source).absolute()
    if source.is_dir():data={n:read(source/n) for n in PACKAGE}
    else:
        raw=read(source)
        if sha(raw)!=ZIP_HASH:raise RuntimeError('A2A_ZIP_SHA256_MISMATCH')
        with zipfile.ZipFile(source) as z:
            if len(z.namelist())!=len(set(z.namelist())):raise RuntimeError('A2A_DUPLICATE_ZIP_MEMBER')
            data={n:z.read(n) for n in PACKAGE}
    if any(sha(data[n])!=h for n,h in PACKAGE.items()):raise RuntimeError('A2A_PACKAGE_SHA256_MISMATCH')
    return data

def find_package(downloads,explicit=None):
    if explicit:return verified_package(explicit)
    downloads=Path(downloads)
    # Only look for the named archive or an already extracted payload under
    # Downloads, bounded depth/entries. Never search account/profile data.
    count=0
    for folder,dirs,files in os.walk(downloads,followlinks=False):
        p=Path(folder);count+=1
        if count>2000:break
        dirs[:]=[d for d in dirs if not (p/d).is_symlink() and not d.startswith('.')]
        if len(p.relative_to(downloads).parts)>=4:dirs[:]=[]
        candidates=[]
        if 'payload' in dirs and 'tests' in dirs and 'test_support' in dirs:candidates.append(p)
        candidates.extend(p/n for n in files if n.startswith('SMART_UNIVERSAL_DOWNLOADER_A2A_HOTFIX01') and n.endswith('.zip'))
        for x in candidates:
            try:return verified_package(x)
            except (OSError,RuntimeError,KeyError,zipfile.BadZipFile):continue
    raise RuntimeError('A2A_LOCAL_PACKAGE_NOT_FOUND_USE_SOURCE_PATH')

def stage_package(stage,data):
    stage=Path(stage).absolute()
    if stage.resolve()!=stage:raise RuntimeError('STAGE_SCOPE_INVALID')
    for name,raw in data.items():
        if sha(raw)!=PACKAGE[name]:raise RuntimeError('STAGE_INPUT_HASH')
        p=stage/name
        if p.resolve()!=p.absolute():raise RuntimeError('STAGE_LINK')
        if p.exists():
            if read(p)!=raw:raise RuntimeError('STAGE_CHANGED')
        else:link.atomic(p,raw)
    return stage

def state(gw):
    gw=Path(gw).absolute()
    if gw.resolve()!=gw or not gw.is_dir():raise RuntimeError('GATEWAY_SCOPE_INVALID')
    for n,h in BASE.items():
        if n!=TEXT and sha(read(gw/n))!=h:raise RuntimeError('BASELINE_SHA256_MISMATCH: '+n)
    t=sha(read(gw/TEXT));p=gw/NATIVE
    if p.is_symlink():raise RuntimeError('NATIVE_LINK_REJECTED')
    n=sha(read(p)) if p.exists() else None
    if (t,n)==(BASE[TEXT],None):return 'BASELINE'
    if (t,n)==(PACKAGE['payload/'+TEXT],PACKAGE['payload/'+NATIVE]):return 'PATCHED'
    raise RuntimeError('GATEWAY_MIXED_OR_MODIFIED_NO_OVERWRITE')

@contextmanager
def reserved_port():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
        if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):s.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        try:s.bind(('127.0.0.1',18610));s.listen(1)
        except OSError:raise RuntimeError('GATEWAY_PORT_BUSY_NO_PATCH') from None
        # Keep reservation throughout file changes, release before manager.start.
        yield

def patch(gw,backup,data):
    gw=Path(gw);backup=Path(backup)
    if state(gw)!='BASELINE':raise RuntimeError('BASELINE_REQUIRED')
    if backup.resolve()!=backup.absolute() or backup.exists():raise RuntimeError('BACKUP_ALREADY_EXISTS_REVIEW')
    original=read(gw/TEXT)
    backup.mkdir(parents=True)
    link.atomic(backup/TEXT,original)
    link.save(backup/'backup_manifest.json',{'original_sha256':BASE[TEXT],
        'patched_sha256':PACKAGE['payload/'+TEXT],'native_sha256':PACKAGE['payload/'+NATIVE],
        'gateway':str(gw)})
    try:
        link.atomic(gw/NATIVE,data['payload/'+NATIVE])
        link.atomic(gw/TEXT,data['payload/'+TEXT])
        if state(gw)!='PATCHED':raise RuntimeError('PATCH_VERIFY_FAILED')
    except Exception:
        # No blind overwrite of a file modified by somebody else.
        if sha(read(gw/TEXT))==PACKAGE['payload/'+TEXT]:link.atomic(gw/TEXT,original)
        if (gw/NATIVE).exists() and sha(read(gw/NATIVE))==PACKAGE['payload/'+NATIVE]:(gw/NATIVE).unlink()
        raise

def wait_ready(manager,expected_pid,patched,timeout=60):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if manager.managed_pid()==expected_pid:
            client=None
            try:
                keys=muse_keys(manager.directory)
                client=MuseClient(keys['client'],admin_key=keys['admin'])
                caps=client._request('GET','/v1/hf16/text/capabilities',timeout=3)
                if caps.get('protocol')=='HF16_TEXT_V1':
                    native_ok={'JSON_ARRAY','MARKDOWN'}.issubset(caps.get('native_artifact_formats',[])) and bool(caps.get('native_artifact_protocol'))
                    if not patched or native_ok:return
            except Exception:pass
            finally:
                if client:client.session.close()
        time.sleep(.5)
    raise RuntimeError('GATEWAY_RESTART_NOT_VERIFIED_DO_NOT_FORCE_STOP')

def deploy(manager,backup,data,*,reserve=reserved_port,ready=wait_ready):
    gw=manager.directory
    before=state(gw)
    if before=='PATCHED':
        pid=manager.managed_pid()
        if pid is None:raise RuntimeError('PATCHED_GATEWAY_NOT_MANAGED_RUNNING')
        ready(manager,pid,True);return 'ALREADY_PATCHED_VERIFIED'
    if Path(backup).exists():raise RuntimeError('BACKUP_ALREADY_EXISTS_REVIEW')
    # Require a known running instance; do not stop other listeners or guess
    # whether a legacy external process is actually down.
    pid=manager.managed_pid()
    if pid is None:raise RuntimeError('GATEWAY_NOT_VERIFIED_MANAGED_NO_STOP')
    print('MANAGED GATEWAY PID:',pid,flush=True)
    manager.stop()  # authenticated stop rejects active jobs/background work
    print('GATEWAY SAFE STOP PASS',flush=True)
    try:
        with reserve():patch(gw,backup,data)
    except Exception:
        # Only restart an intact baseline; mixed/unknown source needs review.
        if state(gw)=='BASELINE' and not manager.port_busy():
            started=manager.start();ready(manager,started['pid'],False)
            print('ORIGINAL GATEWAY RESTORED AFTER PATCH FAILURE',flush=True)
        raise
    print('A2B APPLY PASS',flush=True)
    started=manager.start()
    ready(manager,started['pid'],True)
    print('GATEWAY RESTART + NATIVE CAPABILITIES PASS',flush=True)
    return 'APPLIED'

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--shared-tools-quiesced',action='store_true')
    p.add_argument('--live',action='store_true')
    a=p.parse_args(argv)
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:raise RuntimeError('PYTHON_312_X64_REQUIRED')
    if not a.apply or not a.shared_tools_quiesced:raise RuntimeError('EXPLICIT_APPLY_AND_QUIESCED_CONFIRMATION_REQUIRED')
    data=find_package(Path.home()/'Downloads',a.source)
    stage=HOME/'gateway'/'A2B_NATIVE_STAGE_01'
    backup=HOME/'gateway'/'A2B_NATIVE_BACKUP_01'
    with FileLock(str(HOME/'gateway'/'A2B_NATIVE_PATCH.lock'),timeout=0):
        stage_package(stage,data)
        print('A2A VERIFIED PAYLOAD REUSED',flush=True)
        subprocess.run([sys.executable,'-m','pytest','-q','-ra',str(stage/'tests'/'test_native.py')],cwd=stage,check=True)
        deploy(GatewayManager(HOME),backup,data)
        if a.live:
            from .cp07_a2b_probe import run_probes
            run_probes(stage,HOME)
    print('A2B MANAGED UPDATE PASS',flush=True)
if __name__=='__main__':
    try:main()
    except Exception as ex:
        msg=str(ex)
        # Only print our own fixed error codes; no raw provider/key/response.
        print('A2B NOT PASS:',msg if isinstance(ex,RuntimeError) and msg.split(':')[0].replace('_','').isalnum() and msg.split(':')[0].isupper() else type(ex).__name__,file=sys.stderr,flush=True)
        raise SystemExit(1)
