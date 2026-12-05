"""User-approved manual Muse login in a proxy-pinned Chrome profile.

No proxy fallback: failed proxy check aborts before opening a real browser.
Credentials go to the local Windows Credential Manager via keyring. The only
cookies read are those scoped to muse.ai, after the user has logged in.
Cookies are imported exclusively into an authenticated 127.0.0.1 gateway;
no cookies or credentials are emitted into logs, SQLite, ZIP or UI signals.

The upstream fork's admin accounts import has not been tested on this user's
real Muse accounts; failures are surfaced, never reported as successful.
"""
from __future__ import annotations

from pathlib import Path
import ipaddress
import os
import re
import time
from urllib.parse import urlsplit

from filelock import FileLock, Timeout
from .providers import MuseClient

SECRET_SERVICE = 'HungPV-AI-MovieStudio-Muse-Proxy-R4'
MUSE_URL = 'https://muse.ai/'
PROXY_TEST_URL = 'https://api.ipify.org?format=json'

class LoginError(RuntimeError):
    pass


def normalize_http_proxy(server, username):
    """Do not allow implicit DIRECT, inline secrets or non-HTTP proxies."""
    value = (server or '').strip()
    if '://' not in value:
        value = 'http://' + value
    p = urlsplit(value)
    try:
        port = p.port
    except ValueError:
        port = None
    if (p.scheme != 'http' or not p.hostname or not port or not 1 <= port <= 65535
        or p.username is not None or p.password is not None
        or p.path not in ('', '/') or p.query or p.fragment
        or any(c.isspace() or ord(c) < 32 for c in value)
        or not (username or '').strip()):
        raise LoginError('Proxy HTTP phải có host:port và username riêng. Không đưa mật khẩu vào URL.')
    return f'http://{p.hostname}:{port}'


def save_proxy_password(profile_id, password, *, vault=None):
    if not password:
        raise LoginError('Proxy HTTP cần password; không lưu mật khẩu rỗng.')
    if vault is None:
        if os.name != 'nt':
            raise LoginError('Kho mật khẩu Windows chỉ chạy trên Windows. Không lưu bản rõ.')
        try:
            import keyring
            vault = keyring
        except ImportError as ex:
            raise LoginError('Thiếu thư viện keyring') from ex
    vault.set_password(SECRET_SERVICE, profile_id, password)


def read_proxy_password(profile_id, *, vault=None):
    if vault is None:
        if os.name != 'nt':
            raise LoginError('Vui lòng chạy chức năng này trên Windows')
        import keyring
        vault = keyring
    value = vault.get_password(SECRET_SERVICE, profile_id)
    if not value:
        raise LoginError('Không tìm thấy mật khẩu proxy trong Windows Credential Manager.')
    return value


def remove_proxy_password(profile_id, *, vault=None):
    if vault is None:
        if os.name != 'nt':return
        import keyring
        vault = keyring
    try:vault.delete_password(SECRET_SERVICE, profile_id)
    except Exception:pass


def safe_profile_dir(home, profile_id):
    if not re.fullmatch(r'MPL_[A-F0-9]{12}', str(profile_id)):
        raise LoginError('Profile ID không hợp lệ')
    root=(Path(home) / 'muse_login_profiles').resolve()
    folder=(root / profile_id).resolve()
    if not folder.is_relative_to(root):
        raise LoginError('Đường dẫn Profile không hợp lệ')
    return folder


def proxy_egress(proxy, *, requester=None):
    from .center_only_policy import require_legacy_allowed
    require_legacy_allowed('LOCAL_PROXY_TEST')
    """A successful egress test is mandatory before browser launch."""
    import requests
    req = requester or requests.Session()
    if hasattr(req,'trust_env'):
        req.trust_env=False
    uri=proxy['server']
    auth_user=proxy['username']
    auth_pass=proxy['password']
    from urllib.parse import quote
    p=urlsplit(uri)
    url=f'http://{quote(auth_user,safe="")}:{quote(auth_pass,safe="")}@{p.netloc}'
    try:
        resp=req.get(PROXY_TEST_URL,timeout=18,proxies={'http':url,'https':url},allow_redirects=False)
        resp.raise_for_status()
        ip=str(resp.json().get('ip',''))
        addr=ipaddress.ip_address(ip)
        if not addr.is_global:
            raise LoginError('Proxy trả IP không công khai; từ chối mở Muse.')
        return ip
    except LoginError:raise
    except Exception as ex:
        # NEVER include ex; requests may include credential-embedded proxy URLs.
        raise LoginError('Proxy không kết nối được hoặc xác thực HTTP thất bại. Không mở Chrome trực tiếp.') from None


def muse_cookie_payload(cookies, label):
    """Filter only Muse cookies and require the session cookie."""
    result={}
    expires={}
    for cookie in cookies:
        domain=str(cookie.get('domain','')).lstrip('.').lower()
        if domain != 'muse.ai' and not domain.endswith('.muse.ai'):
            continue
        name=cookie.get('name','')
        val=cookie.get('value','')
        if not name or not isinstance(val,str):continue
        result[str(name)] = val
        if isinstance(cookie.get('expires'),(float,int)) and cookie['expires'] > 0:
            expires[str(name)]=int(cookie['expires'])
    if not result.get('hatch_sess'):
        return None
    return {'label':label,'cookies':result,'expires':expires}


def extract_account_id(raw, label, client):
    """Resolve account by exact label only; never attach proxy to an ambiguous ID."""
    if isinstance(raw,dict):
        account=raw.get('account') if isinstance(raw.get('account'),dict) else raw
        added=raw.get('added')
        if isinstance(added,list) and len(added)==1 and isinstance(added[0],dict):
            aid=added[0].get('id')
            if isinstance(aid,str) and aid:return client._account_id(aid)
        aid=account.get('id') or account.get('account_id')
        if isinstance(aid,str) and aid:return client._account_id(aid)
    records=client.accounts()
    if isinstance(records,dict):records=records.get('accounts',[])
    matches=[row for row in records if isinstance(row,dict) and row.get('label')==label]
    if len(matches)!=1:
        raise LoginError('Muse2API chưa trả duy nhất một tài khoản cùng nhãn; kiểm tra Dashboard trước khi gửi job.')
    return client._account_id(matches[0].get('id'))


def import_muse_session(client, cookies, label, proxy, existing_account_id=""):
    """Local-only account import, then apply the identical proxy before any test/job.

    The selected upstream fork supports an atomic proxy in POST /admin/accounts.
    We re-assert the same proxy via PATCH and request disable if verification
    fails. Never import without passing proxy credentials atomically.
    """
    payload=muse_cookie_payload(cookies,label)
    if payload is None:
        raise LoginError('Bạn chưa đăng nhập Muse thành công (thiếu hatch_sess).')
    # Upstream accepts cookies, expires, label. Never include credentials in event logs.
    # This specific fork supports an ATOMIC proxy in POST /admin/accounts.
    # Never create an unproxied account and then attempt to patch it.
    payload['proxy']=proxy
    if not isinstance(proxy,dict) or not proxy.get('server') or not proxy.get('password'):
        raise LoginError('Thiếu proxy HTTP; hủy nhập phiên để tránh kết nối trực tiếp.')
    if existing_account_id:
        aid=client._account_id(existing_account_id)
        existing=client.accounts()
        if isinstance(existing,dict):existing=existing.get('accounts',[])
        found=[x for x in existing if x.get('id')==aid and x.get('label')==label]
        if len(found)!=1:
            raise LoginError('Profile cũ không khớp tài khoản trong gateway. '
                             'Kiểm tra Dashboard, không tự nhập nhầm vào account khác.')
        client.replace_account_cookies(aid,payload)
    else:
        raw=client.import_account(payload)
        aid=extract_account_id(raw,label,client)
    try:
        client.proxy_save(aid,proxy)
        records=client.accounts()
        if isinstance(records,dict):records=records.get('accounts',[])
        match=next((x for x in records if x.get('id')==aid),None)
        actual=(match or {}).get('proxy') or {}
        if actual.get('server')!=proxy['server']:
            raise LoginError('Muse2API chưa xác nhận proxy đã lưu cho tài khoản mới.')
    except Exception:
        try:client.account_disable(aid)
        except Exception:pass
        raise LoginError('Đã thấy phiên Muse nhưng CHƯA gắn proxy an toàn vào gateway. '
                         'Tài khoản được yêu cầu tắt; kiểm tra proxy và trạng thái trong Dashboard.') from None
    return aid


def run_login(profile, proxy_password, home, client, progress=None,
              browser_factory=None, poll_interval=2, timeout_sec=900,
              proxy_checker=None):
    from .center_only_policy import require_legacy_allowed
    require_legacy_allowed('MUSE_LOCAL_LOGIN')
    """Worker entry, blocking until login imports or browser is closed.

    The human user manually signs into their own Muse account. Browser data is
    persisted under an isolated program-owned folder; no default Chrome data.
    """
    profile_id=profile['id']
    folder=safe_profile_dir(home,profile_id)
    proxy={
        'server': normalize_http_proxy(profile['proxy_server'],profile['proxy_username']),
        'username':profile['proxy_username'], 'password':proxy_password,
    }
    progress=progress or (lambda stage:None)
    lockfile=(Path(home)/'profile_locks'/f'{profile_id}.lock')
    lockfile.parent.mkdir(parents=True,exist_ok=True)
    try:
        with FileLock(str(lockfile), timeout=0):
            # Verify the authenticated loopback gateway before reading session cookies.
            client.accounts()
            check=proxy_checker or proxy_egress
            ip=check(proxy)
            progress('Proxy đạt kiểm tra IP. Đang mở Chrome qua proxy…')
            folder.mkdir(parents=True,exist_ok=True)
            if browser_factory is None:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as playwright:
                    return _with_browser(playwright.chromium,folder,profile,proxy,client,
                                         progress,poll_interval,timeout_sec,ip)
            return _with_browser(browser_factory,folder,profile,proxy,client,
                                 progress,poll_interval,timeout_sec,ip)
    except Timeout:
        raise LoginError('Chrome Profile đang được sử dụng; không mở hai phiên cùng Profile.') from None


def _with_browser(chromium,folder,profile,proxy,client,progress,poll_interval,timeout_sec,ip):
    context=None
    try:
        context=chromium.launch_persistent_context(
            user_data_dir=str(folder), channel='chrome', headless=False,
            proxy=proxy, viewport=None, accept_downloads=False,
        )
        page=context.pages[0] if context.pages else context.new_page()
        page.goto(MUSE_URL,wait_until='domcontentloaded',timeout=55000)
        progress('Chrome đã mở. Bạn đăng nhập Muse trong cửa sổ này; tool tự nhận phiên.')
        start=time.monotonic()
        while time.monotonic()-start < timeout_sec:
            try:
                cookies=context.cookies([MUSE_URL])
            except Exception:
                raise LoginError('Chrome đã đóng trước khi đồng bộ phiên Muse.') from None
            payload=muse_cookie_payload(cookies, profile['id'])
            if payload:
                progress('Đã thấy phiên Muse. Đang đồng bộ về Muse2API cục bộ…')
                aid=import_muse_session(client,cookies,profile['id'],proxy,profile.get('gateway_account_id',''))
                progress('Đã nhập phiên vào Muse2API và xác nhận proxy đã gắn.')
                return {'profile_id':profile['id'],'gateway_account_id':aid,'proxy_exit_ip':ip}
            time.sleep(poll_interval)
        raise LoginError('Chưa thấy đăng nhập Muse; Chrome đóng sau thời gian chờ.')
    finally:
        if context is not None:
            try:context.close()
            except Exception:pass


def read_login_slots_csv(path, existing_count=0):
    """One-shot import of PRIVATE proxy credentials into Windows vault, no CSV retention.

    Required CSV: label,server,username,password. Callers must ask permission
    and advise user to securely delete the source CSV after import.
    """
    import csv
    path=Path(path)
    if not path.is_file() or path.stat().st_size > 80 * 1024:
        raise LoginError('CSV không tồn tại hoặc vượt 80 KB.')
    rows=[]
    names=set()
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        if not reader.fieldnames or not {'label','server','username','password'}.issubset(reader.fieldnames):
            raise LoginError('CSV phải có các cột: label,server,username,password')
        for r in reader:
            label=(r.get('label') or '').strip()
            user=(r.get('username') or '').strip()
            secret=r.get('password') or ''
            if not label or len(label)>70 or label.casefold() in names or not secret:
                raise LoginError('Tên Muse trống/trùng, quá dài hoặc password proxy rỗng.')
            server=normalize_http_proxy(r.get('server'),user)
            rows.append((label,server,user,secret))
            names.add(label.casefold())
            if len(rows)+existing_count>20:
                raise LoginError('Tổng tài khoản Muse vượt mức quản lý 20 của R4.')
    if not rows:raise LoginError('CSV không có tài khoản nào.')
    return rows



def monitor_profile_dir(home, profile_id, *, source_root=None):
    """Select an existing Chrome profile for human viewing only.

    Production DB/media and locks remain in LIVE_FILM. A recovered legacy
    slot may open its original browser directory in place; Chrome owns that
    browser state. Never copy credentials, create a junction, import a session,
    read an archived DB, create a missing folder or relax the storage guard.
    """
    if not re.fullmatch(r'MPL_[A-F0-9]{12}', str(profile_id)):
        raise LoginError('Profile ID không hợp lệ')
    active=Path(home).resolve()

    def existing(base):
        folder=base/'muse_login_profiles'/profile_id
        # Reject junctions, symlinks (including dangling ones), and non-dirs.
        if folder.parent.resolve()!=folder.parent or folder.resolve()!=folder:
            raise LoginError('Đường dẫn Chrome Profile không hợp lệ')
        if os.path.lexists(folder):
            if not folder.is_dir():
                raise LoginError('Chrome Profile không phải thư mục')
            return folder
        return None

    selected=existing(active)
    if selected is not None:
        return selected
    from .d_storage import read_policy
    from .workspace_paths import read_layout,same_path
    root=Path(source_root) if source_root is not None else Path(__file__).resolve().parents[1]
    policy=read_policy(root)
    if policy is not None and same_path(active,policy['active_home']):
        layout=read_layout(root)
        if layout is None or not same_path(policy['muse_home'],layout['muse_home']):
            raise LoginError('Đường dẫn Chrome Profile cũ chưa được xác minh')
        original=Path(policy['muse_home']).resolve()
        if original!=active:
            selected=existing(original)
            if selected is not None:
                return selected
    raise LoginError('Không tìm thấy thư mục Chrome Profile tại LIVE_FILM hoặc ORIGINAL. Giữ nguyên slot, không tự tạo lại.')


def run_monitor(profile,proxy_password,home,stop,*,source_root=None):
    from .center_only_policy import require_legacy_allowed
    require_legacy_allowed('MUSE_LOCAL_MONITOR')
    """Open existing Studio login profile for human viewing only; never import cookies.
    Gateway owns a different session; actual gateway window/visibility is not asserted.
    """
    pid=profile['id'];folder=monitor_profile_dir(home,pid,source_root=source_root)
    proxy={'server':normalize_http_proxy(profile['proxy_server'],profile['proxy_username']),'username':profile['proxy_username'],'password':proxy_password}
    lock=Path(home)/'profile_locks'/f'{pid}.lock';lock.parent.mkdir(parents=True,exist_ok=True)
    try:
        with FileLock(str(lock),timeout=0):
            proxy_egress(proxy)
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                context=None
                try:
                    if stop.is_set():return {'message':'Đã dừng'}
                    context=pw.chromium.launch_persistent_context(user_data_dir=str(folder),channel='chrome',headless=False,proxy=proxy,viewport=None,accept_downloads=False)
                    page=context.pages[0] if context.pages else context.new_page()
                    page.goto(MUSE_URL,wait_until='domcontentloaded',timeout=55000)
                    while not stop.is_set() and context.pages:
                        try:context.pages[0].wait_for_timeout(250)
                        except Exception:break
                finally:
                    if context is not None:
                        try:context.close()
                        except Exception:pass
    except Timeout:raise LoginError('Profile đang mở; không mở phiên trùng') from None
    return {'message':'Đã đóng Chrome theo dõi'}
