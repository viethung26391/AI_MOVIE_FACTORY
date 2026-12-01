"""Windows x64 Python 3.12 environment setup. Never modifies project data.
Run with py -3.12. Old venvs are renamed, not deleted. On failure restore them.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
AUDIO = ('faster-whisper==1.2.1', 'huggingface-hub>=0.24,<2', 'av==18.1.0')
CORE_IMPORTS = 'import PySide6, requests, playwright, keyring, filelock, PIL'
AUDIO_IMPORTS = 'import faster_whisper, onnxruntime, ctranslate2, huggingface_hub; assert "CPUExecutionProvider" in onnxruntime.get_available_providers()'


def python_ok():
    return sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8


def stamp():
    return dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')


def run(args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def exe(env):
    return env / 'Scripts' / 'python.exe'


def env_ok(env):
    try:
        return subprocess.run([str(exe(env)), '-I', '-c',
            'import sys,struct; raise SystemExit(0 if sys.version_info[:2]==(3,12) and struct.calcsize("P")==8 else 1)'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def linked(p):
    return p.is_symlink() or getattr(p, 'is_junction', lambda: False)()


def journal(env):
    return env.parent / (env.name + '_PY312_PENDING.json')


def write_journal(env, backup):
    p = journal(env)
    with p.open('x', encoding='utf-8') as f:
        json.dump({'backup': backup.name if backup else None}, f)
        f.flush(); os.fsync(f.fileno())


def recover(env):
    """Restore old directory; keep failed new environment for diagnosis."""
    p = journal(env)
    state = json.loads(p.read_text(encoding='utf-8'))
    name = state['backup']
    if name is not None and (Path(name).name != name or not name.startswith(env.name+'_BEFORE_PY312_')):
        raise RuntimeError('Invalid backup path. No change.')
    backup = env.parent / name if name else None
    # If interruption happened before the original rename, leave original untouched.
    if backup is not None and not backup.exists():
        if not env.exists(): raise RuntimeError('Original environment and backup missing. Stop.')
        p.unlink(); return
    if linked(env) or (backup and linked(backup)):
        raise RuntimeError('Linked environment. Stop.')
    if env.exists():
        env.rename(env.parent / (env.name+'_FAILED_PY312_'+stamp()))
    if backup is not None:
        backup.rename(env)
    p.unlink()


def transactional_install(env, install, *, force=False):
    """Build at final path (venv scripts contain absolute paths), restore on error."""
    if linked(env) or linked(env.parent): raise RuntimeError('Linked environment. Stop.')
    if journal(env).exists():
        raise RuntimeError('Interrupted migration. Run RECOVER_PY312_WINDOWS.bat first.')
    if env.exists() and not (env/'pyvenv.cfg').is_file():
        raise RuntimeError('Existing folder is not a recognizable venv. No change.')
    if env_ok(env) and not force:
        return False
    backup = env.parent/(env.name+'_BEFORE_PY312_'+stamp()) if env.exists() else None
    write_journal(env, backup)
    try:
        if backup: env.rename(backup)
        run([sys.executable, '-m', 'venv', env])
        if not env_ok(env): raise RuntimeError('New venv is not Python 3.12 x64.')
        install(exe(env))
        journal(env).unlink()
    except BaseException:
        recover(env)
        raise
    print('PYTHON 3.12 OK. Old environment backup:', backup or '(none)', flush=True)
    return True


def install_studio(python, audio=True):
    args = [python, '-m', 'pip', 'install', '-r', ROOT/'requirements.txt']
    if audio: args.extend(AUDIO)
    run(args, cwd=ROOT)
    run([python, '-m', 'pip', 'check'])
    run([python, '-c', CORE_IMPORTS])
    if audio: run([python, '-c', AUDIO_IMPORTS])


def core_ready(env):
    if not env_ok(env) or journal(env).exists(): return False
    try:
        subprocess.run([str(exe(env)), '-c', CORE_IMPORTS], check=True, timeout=45)
        return True
    except (OSError, subprocess.SubprocessError): return False


def setup_studio(audio=True):
    env = ROOT/'.venv'
    if journal(env).exists(): raise RuntimeError('Run RECOVER_PY312_WINDOWS.bat first.')
    if core_ready(env):
        if not audio: return
        # Explicit setup: if audio unavailable, rebuild with all dependencies, not mutate working env.
        try:
            subprocess.run([str(exe(env)), '-c', AUDIO_IMPORTS], check=True, timeout=60)
            run([exe(env), '-m', 'pip', 'check']); return
        except (OSError, subprocess.SubprocessError): pass
    if env.exists():
        print('Close Studio, all jobs and builds before replacing .venv.', flush=True)
        if input('Type YES to back up and rebuild the environment: ').strip() != 'YES':
            raise RuntimeError('Cancelled. No change.')
    transactional_install(env, lambda p: install_studio(p, audio=audio), force=True)


def gateway_paths():
    from app.workspace_paths import setup_workspace, read_layout, same_path
    from app.d_storage import read_policy
    if setup_workspace(ROOT) is not None:
        policy = read_policy(ROOT)
        layout = read_layout(ROOT, active_only=True)
        if layout is None or not same_path(policy["muse_home"], layout["muse_home"]):
            raise RuntimeError("D_STORAGE_GATEWAY_HOME_MISMATCH")
        home = Path(policy["muse_home"]).resolve()
        for key in ("HUNGPV_MUSE_GATEWAY_HOME", "HUNGPV_MUSE_KEY_SOURCE_HOME"):
            value = os.environ.get(key)
            if value and not same_path(value, home):
                raise RuntimeError("D_STORAGE_GATEWAY_HOME_MISMATCH")
    else:
        home = Path(os.environ.get('HUNGPV_MUSE_GATEWAY_HOME') or os.environ.get('HUNGPV_MOVIE_HOME') or (Path.home()/'Documents'/'HungPV_AI_Movie_Studio_R1')).resolve()
    return home/'gateway'/'.venv_muse2api', home/'gateway'/'muse2api'


def gateway_stopped():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', 18610)) != 0


def setup_gateway():
    env, source = gateway_paths()
    if not (source/'app.py').is_file() or not (source/'requirements.txt').is_file():
        print('No managed Muse2API source at:', source, '\nExternal gateways are not modified.')
        return
    if env_ok(env) and not journal(env).exists():
        run([exe(env), '-m', 'pip', 'check'])
        run([exe(env), '-c', 'import uvicorn'])
        print('Managed gateway already uses Python 3.12 x64.'); return
    if not gateway_stopped(): raise RuntimeError('Port 18610 busy. Stop gateway safely first.')
    print('Managed gateway:', source, '\nSource, .env, sessions and account data will not be changed.')
    if input('All Muse jobs finished and gateway stopped? Type YES: ').strip() != 'YES':
        raise RuntimeError('Cancelled. No change.')
    def install(p):
        run([p, '-m', 'pip', 'install', '-r', source/'requirements.txt'], cwd=source)
        run([p, '-m', 'pip', 'check'])
        run([p, '-c', 'import uvicorn'], cwd=source)
    transactional_install(env, install, force=True)
    print('Gateway dependencies installed. Start gateway in Studio and verify Account Pool / image / video.')


def install_model():
    from app.workspace_paths import model_install_destination, setup_environment
    model, download = model_install_destination(ROOT)
    env = setup_environment(ROOT)
    setup_studio(audio=True)
    p = exe(ROOT/'.venv')
    # Explicit install only; do not mutate existing model bytes.
    run([p,'-m','pip','install',*AUDIO],cwd=ROOT,env=env)
    run([p,'-m','pip','check'],cwd=ROOT,env=env)
    if download:
        run([p,'-c',"import sys; from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small',local_dir=sys.argv[1])",model],cwd=ROOT,env=env)
    # Actual local CPU model load/decode, no provider API or auto download.
    run([p,'-c',"import sys,tempfile,wave; from pathlib import Path; from faster_whisper import WhisperModel; m=WhisperModel(sys.argv[1],device='cpu',compute_type='int8',cpu_threads=4,num_workers=1,local_files_only=True); t=tempfile.TemporaryDirectory(); p=Path(t.name)/'silence.wav'; w=wave.open(str(p),'wb'); w.setparams((1,2,16000,0,'NONE','not compressed')); w.writeframes(bytes(32000)); w.close(); list(m.transcribe(str(p),language='en',vad_filter=True)[0]); t.cleanup(); print('CPU model load/decode OK')",model],cwd=ROOT,env=env)
    print('Audio QC ready. Select local model:',model)


def build_exe():
    from app.workspace_paths import build_destinations, setup_environment
    work, dist = build_destinations(ROOT, stamp())
    env = setup_environment(ROOT)
    setup_studio(audio=False)
    p = exe(ROOT/'.venv')
    run([p,'-m','pip','install','pyinstaller>=6,<7'],cwd=ROOT,env=env)
    # Use the tracked spec rather than regenerating it in the source checkout.
    run([p,'-m','PyInstaller','--noconfirm','--clean','--workpath',work,
         '--distpath',dist,ROOT/'HungPV_Movie_Studio.spec'],cwd=ROOT,env=env)
    artifact=dist/'HungPV_Movie_Studio'/'HungPV_Movie_Studio.exe'
    if not artifact.is_file():raise RuntimeError('BUILD_ARTIFACT_MISSING')
    print('EXE created at:',artifact)


def restore_previous(env):
    if journal(env).exists(): raise RuntimeError('Run recovery first.')
    backups=sorted(env.parent.glob(env.name+'_BEFORE_PY312_*'), reverse=True)
    backups=[p for p in backups if p.is_dir() and not linked(p) and (p/'pyvenv.cfg').is_file()]
    if not backups: print('No previous environment backup:', env); return
    old=backups[0]
    print('Current:',env,'\nRestore:',old,flush=True)
    if input('Close Studio and gateway. Restore this previous environment? Type YES: ').strip()!='YES':
        raise RuntimeError('Cancelled. No change.')
    if linked(env): raise RuntimeError('Linked environment. Stop.')
    saved=env.parent/(env.name+'_AFTER_PY312_'+stamp()) if env.exists() else None
    if saved: env.rename(saved)
    try: old.rename(env)
    except BaseException:
        if saved: saved.rename(env)
        raise
    print('Previous environment restored. New environment kept at:',saved)


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('mode',choices=['ensure','studio','audio','gateway','recover','restore-studio','restore-gateway','build']); a=ap.parse_args()
    if not python_ok(): raise SystemExit('Requires Python 3.12 x64. No changes.')
    # Apply setup cache/temp routing before any explicit setup subprocess.
    from app.workspace_paths import setup_environment
    os.environ.update(setup_environment(ROOT))
    if a.mode=='ensure': setup_studio(audio=False)
    elif a.mode=='studio': setup_studio(audio=True)
    elif a.mode=='audio': install_model()
    elif a.mode=='build': build_exe()
    elif a.mode=='gateway': setup_gateway()
    elif a.mode=='restore-studio': restore_previous(ROOT/'.venv')
    elif a.mode=='restore-gateway':
        if not gateway_stopped(): raise RuntimeError('Stop gateway first.')
        restore_previous(gateway_paths()[0])
    else:
        for env in [ROOT/'.venv',gateway_paths()[0]]:
            if journal(env).exists():
                if env != ROOT/'.venv' and not gateway_stopped(): raise RuntimeError('Stop gateway first.')
                recover(env); print('Recovered:', env)
if __name__=='__main__':
    try: main()
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        print('STOP:', e); sys.exit(1)
