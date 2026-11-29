"""Safely reuse per-Muse HTTP proxy credentials in the Account Pool.

No passwords are stored in SQLite, shown in QLineEdit or serialized into logs.
They are retrieved on demand from Windows Credential Manager only if the
selected Muse2API account is uniquely bound to its Muse login slot and the
server/username have not been modified in the Pool editor.
"""
from __future__ import annotations
from urllib.parse import urlsplit

class ProxySyncError(ValueError):
    pass


def find_login_slot(account_id, profiles, *, account_label='', gateway_server=''):
    """An explicit gateway_account_id match wins; legacy fallback is strict.

    The fallback is permitted only for *unbound* login slots whose label and
    proxy server both exactly match a gateway account, and only when unique.
    This prevents accidentally using Proxy 01's password for Muse 02.
    """
    aid = str(account_id or '').strip()
    if not aid:
        return None
    profiles = list(profiles)
    exact = [p for p in profiles if str(p['gateway_account_id'] or '') == aid]
    if len(exact) > 1:
        raise ProxySyncError('Nhiều Muse Login cùng liên kết một Account ID. Hãy kiểm tra mapping.')
    if exact:
        return exact[0]

    label = str(account_label or '').strip()
    server = str(gateway_server or '').strip()
    if not label or not server or server == 'Mặc định':
        return None
    compatible = [p for p in profiles
                  if not (p['gateway_account_id'] or '')
                  and str(p['proxy_server'] or '').strip() == server
                  and label.casefold() in (str(p['label']).strip().casefold(),
                                           str(p['id']).strip().casefold())]
    if len(compatible) > 1:
        raise ProxySyncError('Nhiều Muse Login trùng tên/proxy, không thể tự dùng mật khẩu.')
    return compatible[0] if compatible else None


def resolve_pool_proxy(account_id, server, username='', entered_password='', *,
                       profiles=(), account_label='', gateway_server='',
                       read_secret=None):
    """Resolve the pool edit from manual fields or exactly-matched saved slot.

    The stored secret is never used if user edits either proxy server or name.
    Returned dict is passed only to the authenticated loopback gateway call.
    """
    server = str(server or '').strip()
    user = str(username or '').strip()
    secret = str(entered_password or '')
    parsed = urlsplit(server)
    try:
        port = parsed.port
    except ValueError:
        port = None
    if (parsed.scheme not in ('http','socks5','socks5h') or not parsed.hostname
        or not port or not 1 <= port <= 65535
        or parsed.path not in ('','/') or parsed.query or parsed.fragment
        or parsed.username is not None or parsed.password is not None):
        raise ProxySyncError('Proxy phải là http://host:port hoặc socks5://host:port; user/password nhập riêng.')

    slot = find_login_slot(account_id, profiles, account_label=account_label,
                           gateway_server=gateway_server)
    if not secret and slot is not None:
        if (server == str(slot['proxy_server'])
            and user == str(slot['proxy_username'])):
            if read_secret is None:
                raise ProxySyncError('Không đọc được kho mật khẩu Windows.')
            try:
                secret = read_secret(slot['id'])
            except Exception:
                raise ProxySyncError('Không lấy được mật khẩu proxy của Muse Login từ Windows. '
                                     'Hãy kiểm tra Windows Credential Manager.') from None
        elif user:
            raise ProxySyncError('Bạn đã đổi địa chỉ hoặc username proxy. '
                                 'Cần nhập password mới; không tái dùng mật khẩu cũ.')

    if user and not secret:
        raise ProxySyncError('Proxy có username nhưng chưa có password. '
                             'Hãy đăng nhập Muse qua slot tương ứng hoặc nhập password một lần.')
    if secret and not user:
        raise ProxySyncError('Có password proxy nhưng thiếu username.')
    proxy = {'server':server}
    if user:
        proxy['username'] = user
        proxy['password'] = secret
    return proxy
