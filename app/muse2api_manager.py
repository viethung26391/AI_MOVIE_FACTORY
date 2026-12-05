"""Self-hosted Muse2API v1.6.12 bootstrap and lifecycle manager.

Security boundaries:
- Installer is opt-in, downloads known upstream *tag*, not arbitrary user input.
- No Git installation, no shell=True, no installer elevation.
- Does not silently overwrite existing source or accounts.
- Gateway binds to 127.0.0.1; keys never enter request/result ZIP or telemetry.
- R4 optional user-consented Chrome login manager can auto-import local muse.ai cookies.
- Not a Meta API; live capabilities must be checked with an authorized account.
"""
from __future__ import annotations
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import struct
import tempfile
import urllib.request
import zipfile
import hashlib
from urllib.parse import urlparse

REPO = 'czg86389-hub/muse2api'
RELEASE = 'v1.6.12'
# Release v1.6.12 is published by the upstream repo as commit f7f5be5.
SNAPSHOT_URL = f'https://codeload.github.com/{REPO}/zip/refs/tags/{RELEASE}'
LOCAL_URL = 'http://127.0.0.1:18610'
MAX_ARCHIVE = 20 * 1024 * 1024
MAX_UNPACKED = 120 * 1024 * 1024
MAX_FILES = 3000
_PY312_CHECK = 'import sys,struct;raise SystemExit(0 if sys.version_info[:2]==(3,12) and struct.calcsize("P")==8 else 1)'

class ManagerError(RuntimeError):
    pass


def gateway_dir(data_home):
    return Path(data_home).resolve() / 'gateway' / 'muse2api'


def gateway_venv(data_home):
    return Path(data_home).resolve() / 'gateway' / '.venv_muse2api'


def _venv_python(venv):
    return venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def _read_secret(directory):
    file = directory / '.env'
    if not file.is_file():
        return ''
    for line in file.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith('MUSE2API_KEY='):
            return line.partition('=')[2].strip().strip('"\'')
    return ''


def _save_env(directory, concurrency, secret=None):
    """Initialize only. Never overwrite user's .env, cookies, or existing proxy settings."""
    file = directory / '.env'
    if file.exists():
        return file
    secret = secret or 'm2a_' + secrets.token_urlsafe(32)
    values = (
        f'MUSE2API_KEY={secret}\n'
        'MUSE2API_HOST=127.0.0.1\n'
        'MUSE2API_PORT=18610\n'
        f'MUSE2API_CONCURRENCY={int(concurrency)}\n'
        'MUSE2API_REF_IMAGE_LOCAL_FILES=0\n'
        'MUSE2API_REF_IMAGE_PRIVATE_FETCH=0\n'
    )
    fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(values)
    return file


def _write_concurrency(directory, n):
    """Change only own concurrency line, preserve secret and unrelated .env settings."""
    n = int(n)
    if not 1 <= n <= 20:
        raise ManagerError('Số job đồng thời phải từ 1 đến 20 (khởi đầu nên 2).')
    file = directory / '.env'
    if not file.is_file():
        raise ManagerError('Chưa cài Muse2API (.env không tồn tại).')
    lines = file.read_text(encoding='utf-8-sig').splitlines()
    output = []
    found = False
    for line in lines:
        if line.startswith('MUSE2API_CONCURRENCY='):
            output.append(f'MUSE2API_CONCURRENCY={n}')
            found = True
        else:
            output.append(line)
    if not found:
        output.append(f'MUSE2API_CONCURRENCY={n}')
    tmp = file.with_suffix('.env.tmp')
    tmp.write_text('\n'.join(output) + '\n', encoding='utf-8')
    os.chmod(tmp, 0o600)
    os.replace(tmp, file)


def _download_snapshot(fetch_url=SNAPSHOT_URL):
    """HTTPS-only pinned release URL; private function not accepting user URLs from UI."""
    if fetch_url != SNAPSHOT_URL:
        raise ManagerError('Chỉ cho phép tải bản Muse2API đã khóa phiên bản.')
    req = urllib.request.Request(fetch_url, headers={'User-Agent':'HungPV-MovieStudio-R4/1.0'})
    with urllib.request.urlopen(req, timeout=35) as r:
        if urlparse(r.geturl()).scheme != 'https':
            raise ManagerError('Nguồn tải đã chuyển hướng ra ngoài HTTPS.')
        data = r.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE:
        raise ManagerError('Mã nguồn Muse2API vượt giới hạn tải 20 MB.')
    if len(data) < 1000:
        raise ManagerError('Mã nguồn Muse2API tải không hợp lệ.')
    return data


def _unpack_snapshot(data, output_dir):
    """Validate ZIP against traversal, symlinks, oversized compression and non-repo inputs."""
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True,exist_ok=True)
    with tempfile.SpooledTemporaryFile(max_size=MAX_ARCHIVE + 1) as buf:
        buf.write(data);buf.seek(0)
        with zipfile.ZipFile(buf) as z:
            files = [i for i in z.infolist() if not i.is_dir()]
            if len(files)>MAX_FILES:
                raise ManagerError('Source ZIP chứa quá nhiều file.')
            if sum(i.file_size for i in files)>MAX_UNPACKED:
                raise ManagerError('Source ZIP giải nén vượt giới hạn 120 MB.')
            for i in z.infolist():
                p = PurePosixPath(i.filename)
                # Codeload zip includes one root folder with a stable repository name.
                if (not i.filename or i.filename.startswith('/') or '\\' in i.filename
                    or '..' in p.parts or not p.parts or ':' in i.filename
                    or i.file_size > 30 * 1024 * 1024):
                    raise ManagerError('Đường dẫn nguy hiểm hoặc file quá lớn trong ZIP.')
                mode=(i.external_attr>>16)
                if stat.S_ISLNK(mode):
                    raise ManagerError('Không giải nén symbolic links từ GitHub.')
                if len(p.parts)==1:
                    continue
                rel=Path(*p.parts[1:])
                dest=(output_dir/rel).resolve()
                if not dest.is_relative_to(output_dir):
                    raise ManagerError('ZIP traversal bị chặn.')
                if i.is_dir():
                    dest.mkdir(parents=True,exist_ok=True)
                else:
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(i) as source, dest.open('wb') as target:
                        shutil.copyfileobj(source,target,1024*1024)
    required={'app.py','engine.py','store.py','proxy.py','requirements.txt','LICENSE'}
    if not all((output_dir/name).is_file() for name in required):
        raise ManagerError('Archive không đúng bản nhánh Muse2API proxy; thiếu các file bắt buộc.')
    return output_dir


def _run(args,cwd=None,timeout=400):
    cp=subprocess.run(args,cwd=str(cwd) if cwd else None,capture_output=True,text=True,
                      timeout=timeout,check=False,encoding='utf-8',errors='replace',
                      creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
    if cp.returncode:
        raise ManagerError('Lệnh cài Muse2API thất bại (mã '+str(cp.returncode)+'). '
                           'Kiểm tra Python, Internet, ổ đĩa hoặc quyền pip. '
                           'Không hiển thị log chi tiết để tránh lộ credential trong URL index.')
    return (cp.stdout+cp.stderr)[-1000:]


def install_gateway(data_home, concurrent_jobs=2, *, fetch=None, runner=None):
    from .center_only_policy import require_legacy_allowed
    require_legacy_allowed('MUSE_LOCAL_INSTALL')
    """Install known release into own isolated folder. No overwrite, no Git.

    Tests can inject a fake fetcher and runner without downloading or executing code.
    """
    destination=gateway_dir(data_home)
    if destination.exists():
        raise ManagerError('Muse2API đã tồn tại. Không ghi đè; hãy sao lưu và dùng cập nhật thủ công.')
    concurrent_jobs=int(concurrent_jobs)
    if not 1<=concurrent_jobs<=20:
        raise ManagerError('Giới hạn job phải từ 1 đến 20.')
    fetch=fetch or _download_snapshot
    runner=runner or _run
    parent=destination.parent
    parent.mkdir(parents=True,exist_ok=True)
    archive_data=fetch()
    staging=Path(tempfile.mkdtemp(prefix='muse2api_stage_',dir=parent))
    venv=gateway_venv(data_home)
    new_venv=not venv.exists()
    try:
        _unpack_snapshot(archive_data,staging)
        # Tag is visible on GitHub, but no trusted content hash is available offline.
        # Display sha for audit; do not pretend upstream archive was independently signed.
        sha=hashlib.sha256(archive_data).hexdigest()
        py=[sys.executable]
        if os.name=='nt' and (getattr(sys,'frozen',False) or sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8):
            launcher=shutil.which('py')
            if not launcher:
                raise ManagerError('Cần Python Launcher và Python 3.12 x64 để cài Muse2API.')
            py=[launcher,'-3.12']
            runner(py+['-c',_PY312_CHECK],timeout=30)
        elif getattr(sys,'frozen',False):
            raise ManagerError('Cần Python 3.12 x64 để cài Muse2API.')
        if new_venv:
            runner(py+['-m','venv',str(venv)],timeout=180)
        vpy=_venv_python(venv)
        if os.name=='nt':
            runner([str(vpy),'-c',_PY312_CHECK],timeout=30)
        if not vpy.exists() and runner is _run:
            raise ManagerError('Không tạo được Python venv cho Muse2API.')
        runner([str(vpy),'-m','pip','install','-r',str(staging/'requirements.txt')],timeout=600)
        _save_env(staging,concurrent_jobs)
        (staging/'HUNGPV_INSTALL_INFO.json').write_text(json.dumps({
            'repo':REPO,'release':RELEASE,'snapshot_sha256':sha,
            'source_url':SNAPSHOT_URL,'installed_by':'HungPV AI Movie Studio R4',
        },indent=2),encoding='utf-8')
        staging.rename(destination)
        return {'installed':str(destination),'release':RELEASE,'sha256':sha,'venv':str(venv)}
    except BaseException:
        if new_venv and venv.exists():
            shutil.rmtree(venv,ignore_errors=True)
        raise
    finally:
        if staging.exists():
            shutil.rmtree(staging,ignore_errors=True)


class GatewayManager:
    def __init__(self,data_home):
        self.data_home=Path(data_home).resolve()
        self.directory=gateway_dir(data_home)
        self.venv=gateway_venv(data_home)
        self._proc=None
        self._descriptor=self.data_home/'gateway'/'muse2api_managed_instance.json'

    def _control(self,action):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('MUSE_LOCAL_CONTROL')
        import requests
        from .hf14_policy import read
        d=read(self._descriptor)
        token=d.get('instance')
        if not isinstance(token,str) or len(token)<32:raise ManagerError('Không có định danh Gateway do Tool quản lý')
        with requests.Session() as session:
            session.trust_env=False
            response=session.request('POST' if action=='stop' else 'GET',LOCAL_URL+'/v1/hf16/lifecycle/'+action,headers={'Authorization':'Bearer '+self.secret(),'X-HF16-Instance':token},timeout=3,allow_redirects=False)
            if response.status_code==409:raise ManagerError('Muse2API còn Job/kiểm tra nền đang hoạt động; chưa dừng')
            if response.status_code!=200:raise ManagerError('Không xác minh được Gateway do Tool quản lý')
            return response.json()

    def managed_pid(self):
        try:
            d=self._control('status')
            if d.get('protocol')=='HF16_GATEWAY_CONTROL_V1' and type(d.get('pid')) is int:return d['pid']
        except Exception:pass
        return None

    def installed(self):
        return (self.directory/'app.py').is_file() and _venv_python(self.venv).exists()

    def secret(self):
        if not self.installed():
            raise ManagerError('Chưa cài Muse2API trong tool.')
        key=_read_secret(self.directory)
        if not key:
            raise ManagerError('Gateway chưa có MUSE2API_KEY.')
        return key

    def update_concurrency(self,n):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('MUSE_LOCAL_CONCURRENCY')
        if self.port_busy() or self.running_owned():
            raise ManagerError('Để đổi concurrency, dừng gateway trước.')
        _write_concurrency(self.directory,n)

    def running_owned(self):
        return (self._proc is not None and self._proc.poll() is None) or self.managed_pid() is not None

    @staticmethod
    def port_busy():
        with socket.socket() as s:
            s.settimeout(.6)
            return s.connect_ex(('127.0.0.1',18610))==0

    def start(self):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('MUSE_LOCAL_START')
        if not self.installed():
            raise ManagerError('Muse2API chưa cài; bấm CÀI MUSE2API trước.')
        if self.running_owned():
            raise ManagerError('Gateway đã được tool khởi động.')
        if self.port_busy():
            raise ManagerError('Cổng 18610 đang có chương trình khác dùng. Không khởi động đè.')
        if os.name=='nt':
            try:
                _run([str(_venv_python(self.venv)), '-c', _PY312_CHECK],timeout=30)
            except (ManagerError, OSError, subprocess.SubprocessError) as exc:
                raise ManagerError('Gateway không dùng Python 3.12 x64. Đóng Studio, dừng gateway rồi chạy MIGRATE_MUSE2API_PY312_WINDOWS.bat.') from exc
        # No shell, no privilege elevation. Auto-start disabled by default.
        logdir=Path(os.environ['HUNGPV_GATEWAY_LOG_ROOT']) if os.environ.get('HUNGPV_GATEWAY_LOG_ROOT') else self.data_home/'gateway'/'logs'
        logdir.mkdir(parents=True,exist_ok=True)
        stdout=open(logdir/'muse2api_stdout.log','ab')
        from .workspace_paths import gateway_environment
        env=gateway_environment()
        env['MUSE2API_HOST']='127.0.0.1'
        env['MUSE2API_PORT']='18610'
        env['MUSE2API_KEY']=self.secret()
        env['MUSE2API_REF_IMAGE_LOCAL_FILES']='0'
        env['MUSE2API_REF_IMAGE_PRIVATE_FETCH']='0'
        if os.name == 'nt':
            paths=[]
            for name in ('ProgramFiles','ProgramFiles(x86)','LOCALAPPDATA'):
                base=os.environ.get(name)
                if base:paths.append(Path(base)/'Google'/'Chrome'/'Application'/'chrome.exe')
            paths.append(Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'))
            for candidate in paths:
                if candidate.is_file():
                    env['MUSE2API_CHROMIUM']=str(candidate)
                    break
        # Reading concurrency from .env manually (not shell eval) avoids env file parser dependencies.
        for line in (self.directory/'.env').read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('MUSE2API_CONCURRENCY='):
                env['MUSE2API_CONCURRENCY']=line.partition('=')[2].strip()
        if not (self.directory/'hf16_gateway_run.py').is_file():raise ManagerError('Muse2API chưa có lifecycle FIX01H; cần cài đúng update')
        from .hf14_policy import write
        instance=secrets.token_urlsafe(48);env['HUNGPV_MUSE_INSTANCE']=instance
        write(self._descriptor,{'instance':instance,'protocol':'HF16_GATEWAY_CONTROL_V1'})
        cmd=[str(_venv_python(self.venv)),'-m','hf16_gateway_run']
        try:
            self._proc=subprocess.Popen(cmd,cwd=str(self.directory),env=env,stdin=subprocess.DEVNULL,
                stdout=stdout,stderr=subprocess.STDOUT,
                creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
            return {'pid':self._proc.pid,'log':str(logdir/'muse2api_stdout.log')}
        finally:
            stdout.close()

    def stop(self):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('MUSE_LOCAL_STOP')
        import time
        pid=self.managed_pid()
        if pid is None:raise ManagerError('Tool không sở hữu hoặc không xác minh được Gateway FIX01H; không dừng tiến trình ngoài Tool')
        handle=None
        if os.name=='nt':
            import ctypes
            from ctypes import wintypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD
            kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
            # SYNCHRONIZE only; no PROCESS_TERMINATE access.
            handle=kernel.OpenProcess(0x00100000,False,pid)
            if not handle:raise ManagerError('Không mở được handle chờ tiến trình; không gửi yêu cầu dừng')
        try:
            result=self._control('stop')
            if result.get('accepted') is not True:raise ManagerError('Gateway chưa chấp nhận dừng')
            if handle and kernel.WaitForSingleObject(handle,30000)!=0:raise ManagerError('Gateway chưa kết thúc dọn dẹp; không tắt cưỡng bức')
            deadline=time.monotonic()+20
            while self.port_busy() and time.monotonic()<deadline:time.sleep(.25)
            if self.port_busy():raise ManagerError('Gateway đang dọn dẹp; kiểm tra lại, không tắt cưỡng bức')
            self._proc=None
            return True
        finally:
            if handle:kernel.CloseHandle(handle)


def read_proxy_csv(path, valid_account_ids):
    """Parse small UTF-8 CSV for up to 20 known accounts. No file persistence.

    CSV columns: account_id,server,username,password.
    The user must own this file and delete it securely after import; it contains secrets.
    """
    import csv
    from urllib.parse import urlsplit
    file=Path(path)
    if not file.is_file() or file.stat().st_size>128*1024:
        raise ManagerError('CSV proxy không tồn tại hoặc lớn hơn 128 KB.')
    known={str(x) for x in valid_account_ids}
    result=[];seen=set()
    with file.open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not {'account_id','server'}.issubset(reader.fieldnames):
            raise ManagerError('CSV thiếu hai cột bắt buộc: account_id,server')
        for row in reader:
            aid=(row.get('account_id') or '').strip()
            server=(row.get('server') or '').strip()
            if not aid or aid not in known or aid in seen:
                raise ManagerError('CSV có account ID chưa được nạp, rỗng hoặc trùng.')
            parsed=urlsplit(server)
            try:port=parsed.port
            except ValueError:port=None
            if (parsed.scheme not in ('http','socks5','socks5h') or not parsed.hostname
                or not port or not 1<=port<=65535 or parsed.username or parsed.password
                or parsed.path not in ('','/') or parsed.query or parsed.fragment):
                raise ManagerError('CSV có proxy sai định dạng. Nhập user/password vào cột riêng.')
            proxy={'server':server}
            if row.get('username'):proxy['username']=row['username']
            if row.get('password'):proxy['password']=row['password']
            result.append((aid,proxy));seen.add(aid)
            if len(result)>20:
                raise ManagerError('Chỉ nhập tối đa 20 tài khoản Muse mỗi lượt.')
    if not result:
        raise ManagerError('CSV không có tài khoản Muse nào.')
    return result
