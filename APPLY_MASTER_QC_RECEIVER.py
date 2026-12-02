"""Managed idle-only gateway source activation. No production submission."""
import json,os,subprocess,sys,time,uuid
from pathlib import Path
from MASTER_QC_RECEIVER_PATCH import BASE,CANDIDATE,VERSION,sha,stage
from app.muse2api_manager import GatewayManager

def source_hashes(source):
    return {k:sha((source/k).read_bytes()) for k in BASE if (source/k).is_file() and not (source/k).is_symlink() and (source/k).resolve()==source/k}

def verify_caps(manager,required=True):
    import requests
    deadline=time.monotonic()+30
    with requests.Session() as s:
        s.trust_env=False
        while time.monotonic()<deadline:
            try:
                r=s.get('http://127.0.0.1:18610/v1/hf15/capabilities',headers={'Authorization':'Bearer '+manager.secret()},timeout=2,allow_redirects=False)
                if r.status_code==200:
                    caps=r.json()
                    if caps.get('protocol')=='HF15_MEDIA_V1' and caps.get('collector')=='FIX02' and (not required or caps.get('master_qc_receiver')==VERSION):return
            except (requests.RequestException,ValueError):pass
            time.sleep(.5)
    raise RuntimeError('MASTER_QC_GATEWAY_CAPABILITY_NOT_VERIFIED')

def atomic(path,raw):
    tmp=path.with_name('.master_qc_'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def main(home,work):
    if os.name!='nt':raise RuntimeError('WINDOWS_REQUIRED')
    manager=GatewayManager(home);source=manager.directory.resolve();work=Path(work).resolve()
    if not manager.installed() or source==work or source in work.parents or work in source.parents:raise RuntimeError('MASTER_QC_PATH_SCOPE')
    staged=work/'master-qc-receiver-candidate'
    manifest=stage(source,staged)
    assert manifest['candidate']==CANDIDATE
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('TEST_MASTER_QC_RECEIVER.py')),str(staged)],check=True,timeout=60)
    print('MASTER QC RECEIVER 14 FIXTURES PASS',flush=True)
    current=source_hashes(source)
    if current not in (BASE,CANDIDATE):raise RuntimeError('MASTER_QC_SOURCE_CHANGED')
    # Do not stop an unmanaged process or active lease. Existing lifecycle
    # endpoint enforces actual idle state and managed process identity.
    if current==CANDIDATE and manager.port_busy():
        verify_caps(manager);print('MASTER QC RECEIVER ALREADY ACTIVE',flush=True);return
    if manager.port_busy():manager.stop()
    if manager.port_busy() or source_hashes(source)!=current:raise RuntimeError('MASTER_QC_SOURCE_OR_PORT_CHANGED')
    backup=work/'master-qc-gateway-source-backup';backup.mkdir(exist_ok=False)
    for name in BASE:
        (backup/name).write_bytes((source/name).read_bytes())
    assert source_hashes(backup)==current
    changed=False
    try:
        for name in BASE:
            changed=True;atomic(source/name,(staged/name).read_bytes())
        if source_hashes(source)!=CANDIDATE:raise RuntimeError('MASTER_QC_INSTALL_SHA_MISMATCH')
        manager.start();verify_caps(manager)
        print('MASTER QC RECEIVER INSTALLED / CAPABILITIES PASS / NO AI SUBMISSION',flush=True)
    except Exception:
        # Never overwrite files while an unverified or active process is using
        # them. Retain backup path for controlled recovery in that case.
        if manager.port_busy():
            try:manager.stop()
            except Exception:raise RuntimeError('GATEWAY_NOT_IDLE_ROLLBACK_NOT_APPLIED: '+str(backup)) from None
        if changed:
            for name in BASE:atomic(source/name,(backup/name).read_bytes())
            if source_hashes(source)!=current:raise RuntimeError('GATEWAY_ROLLBACK_HASH_FAILED')
        if not manager.port_busy():
            manager.start();verify_caps(manager,required=current==CANDIDATE)
        raise RuntimeError('MASTER_QC_ACTIVATION_FAILED_ROLLBACK_RESTORED') from None

if __name__=='__main__':main(*sys.argv[1:])
