"""HF08 local gateway startup and protected client connection. No AI calls."""
from __future__ import annotations
import os,sys,time,subprocess,struct,json
from pathlib import Path
from . import managed_common as m

def service_directory():
    from .cp07_mega05_fix02b import configured_root
    return configured_root('HUNGPV_GPT_GATEWAY_ROOT',Path(__file__).resolve().parents[1]/'gateway_gpt2api')
def service_python(directory=None):return (Path(directory or service_directory())/'.venv'/'Scripts'/'python.exe')

def start_gpt(directory=None):
    # Only the configured local managed instance. Do not kill or attach to an unknown process.
    if os.name!='nt':raise m.ManagedError('WINDOWS_REQUIRED')
    if m.port_busy():
        try:return m.status()
        except m.ManagedError:raise m.ManagedError('PORT_8766_OCCUPIED_CLOSE_OLD_GATEWAY_WHEN_IDLE') from None
    directory=Path(directory or service_directory());python=service_python(directory)
    if not python.is_file() or not (directory/'service.py').is_file():raise m.ManagedError('RUN_SETUP_GPT2API_WINDOWS_FIRST')
    from .workspace_paths import gateway_environment
    env=gateway_environment()
    try:
        r=subprocess.run([str(python),'-c','import sys,struct,jwt;assert sys.version_info[:2]==(3,12) and struct.calcsize("P")==8'],cwd=directory,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
        if r.returncode:raise ValueError()
    except Exception:raise m.ManagedError('GPT_PYTHON_ENV_INVALID') from None
    # Service independently holds a cross-process lock. No secret in args/env/log.
    logroot=Path(os.environ['HUNGPV_GATEWAY_LOG_ROOT']) if os.environ.get('HUNGPV_GATEWAY_LOG_ROOT') else m.home()
    log=logroot/'managed_service_start.log';log.parent.mkdir(parents=True,exist_ok=True)
    with log.open('ab') as out:
        proc=subprocess.Popen([str(python),str(directory/'service.py')],cwd=directory,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=out,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
    for _ in range(40):
        try:return m.status()
        except m.ManagedError:pass
        if proc.poll() is not None:raise m.ManagedError('GPT_SERVICE_START_FAILED_CHECK_PORT_DPAPI')
        time.sleep(.25)
    raise m.ManagedError('GPT_SERVICE_START_TIMEOUT_CHECK_STATUS')

def muse_vault():return m.home().parent/'Muse2API'/'local_connection.dpapi'
def muse_keys(directory):
    # Read only known source config, never export the .env file. Existing key is authoritative.
    file=Path(directory)/'.env'
    if file.is_file() and (Path(directory)/'app.py').is_file():
        for line in file.read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('MUSE2API_KEY='):
                key=line.partition('=')[2].strip().strip('"\'')
                if m.key_valid(key):return {'client':key,'admin':key}
        raise m.ManagedError('MUSE_CONFIG_KEY_NOT_FOUND')
    p=muse_vault()
    if p.is_file():
        keys=m.load_local_keys(p)
        if set(keys)!={'client','admin'}:raise m.ManagedError('MUSE_KEY_INVALID')
        return keys
    return {}

def studio_muse_keys(directory,*,environ=None):
    """Separate explicitly selected read-only key source from gateway startup.
    With no explicit source, preserve smoke-test isolation and old behavior.
    The source is a data-home path, never a credential or remote URL.
    """
    env=os.environ if environ is None else environ
    source=env.get('HUNGPV_MUSE_KEY_SOURCE_HOME')
    if source:
        home=Path(source)
        if not home.is_absolute():raise m.ManagedError('MUSE_KEY_SOURCE_ABSOLUTE_REQUIRED')
        folder=home/'gateway'/'muse2api'
        if not (folder/'.env').is_file() or not (folder/'app.py').is_file():
            raise m.ManagedError('MUSE_KEY_SOURCE_NOT_INSTALLED')
        return muse_keys(folder)
    if env.get('HUNGPV_DISABLE_AUTO_GATEWAYS'):return {}
    return muse_keys(directory)

def save_muse_keys(client,admin):
    m.save_local_keys(muse_vault(),{'client':client,'admin':admin or client})

def start_muse(manager,allow_start=True):
    # Existing external Muse remains untouched. Never install or restart automatically.
    if not m.port_busy(18610):
        if not allow_start:return 'Muse2API: chưa chạy'
        if not manager.installed():return 'Muse2API: chưa cài; giữ cách cài cũ'
        try:manager.start()
        except Exception:return 'Muse2API: không khởi động được; kiểm tra cổng/Python cũ'
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        try:
            health=m.request('/healthz',None,port=18610,timeout=1)
            if health.get('status')=='ok':
                ready=m.request('/readyz',None,port=18610,timeout=1)
                if ready.get('status') in ('ready','no_account'):return 'Muse2API: phản hồi health; '+('có account, chưa nghiệm thu render' if ready.get('status')=='ready' else 'chưa có account')
        except m.ManagedError:pass
        time.sleep(.25)
    return 'Muse2API: chưa xác minh được dịch vụ ở cổng 18610; không khởi động đè'

def auto_flags(path):
    try:
        d=json.loads(Path(path).read_text(encoding='utf-8'))
        return {k:d.get(k,True) is True for k in ('gpt','muse')}
    except (OSError,ValueError,AttributeError):return {'gpt':True,'muse':True}
