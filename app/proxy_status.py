"""Display-only, non-secret Muse2API proxy/account health reconciliation.

Never store passwords or cookies. A successful browser login egress IP and a
successful saved-proxy test are different evidence and are labeled separately.
Unknown/failed results must not be presented as verified OK.
"""
from __future__ import annotations
from datetime import datetime, timezone, timedelta

VIETNAM_TZ = timezone(timedelta(hours=7))


def normalize_gateway_proxy(raw):
    """Return only proxy server (never username/password) from gateway response."""
    if isinstance(raw, dict):
        raw = str(raw.get('server') or '').strip()
    if isinstance(raw, str):
        # Never show arbitrary URL containing user:password; prefer no display.
        from urllib.parse import urlsplit
        u = urlsplit(raw)
        if u.username is not None or u.password is not None:
            return ''
        return raw.strip()
    return ''


def safe_time(timestamp):
    """Convert stored UTC timestamp to Vietnam local clock time for the UI."""
    if not timestamp:
        return ''
    try:
        dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VIETNAM_TZ).strftime('%d/%m %H:%M')
    except (ValueError, TypeError):
        return ''


def reconcile_account(acct, check=None, login_slot=None):
    """Prepare safe Account Pool display: explicit saved tests override stale list.

    `check` has ONLY public result info from SQLite. `login_slot` must already be
    matched by exact gateway_account_id (no guessing based on row index).
    """
    if not isinstance(acct, dict):
        raise ValueError('Gateway account invalid')
    info = acct.get('proxy') or {}
    proxy = normalize_gateway_proxy(info)
    if not proxy and isinstance(acct.get('proxy_server'), str):
        proxy = normalize_gateway_proxy(acct['proxy_server'])
    proxy = proxy or 'Mặc định'

    tested = acct.get('proxy_check') or acct.get('proxy_test') or {}
    if not isinstance(tested, dict):
        tested = {}
    exit_ip = tested.get('exit_ip') or acct.get('proxy_exit_ip') or ''
    exit_ip = str(exit_ip).strip() if exit_ip else ''
    status = 'OK' if acct.get('ok') is True else ('Lỗi phiên' if acct.get('ok') is False else 'Chưa kiểm tra')
    checked_at = ''

    if check is not None:
        expected = str(check.get('proxy_server') or '')
        # If the gateway reports an actual saved proxy that differs, never use
        # an old cached IP from a previous proxy for the new account state.
        if proxy == 'Mặc định' or expected == proxy or (expected == '' and check.get('proxy_reachable') == -1):
            checked_at = safe_time(check.get('checked_at'))
            reachable = check.get('proxy_reachable')
            if reachable == -1:
                exit_ip = 'Chưa kiểm tra (proxy vừa lưu)'
                status = 'Chưa kiểm tra'
            elif reachable is False or reachable == 0:
                exit_ip = 'Không kết nối'
                status = 'Proxy lỗi'
            elif reachable is True or reachable == 1:
                if check.get('exit_ip'):
                    exit_ip = str(check['exit_ip']) + ' (test gần nhất)'
                else:
                    exit_ip = 'Proxy OK • chưa có IP'
                session = check.get('session_ok')
                if session is False or session == 0:
                    status = 'Lỗi phiên'
                elif session is True or session == 1:
                    status = 'OK'
    elif not exit_ip and login_slot is not None:
        # A browser's egress IP is not an API proxy check. Label it explicitly.
        slot_server = str(login_slot.get('proxy_server') or '')
        if proxy in ('Mặc định', slot_server) and login_slot.get('last_exit_ip'):
            exit_ip = str(login_slot['last_exit_ip']) + ' (lúc đăng nhập)'
    return {
        'id': str(acct.get('id') or ''),
        'label': str(acct.get('label') or acct.get('email') or 'Muse'),
        'enabled': 'Có' if acct.get('enabled', True) else 'Không',
        'proxy': proxy,
        'exit_ip': exit_ip or 'Chưa kiểm tra',
        'status': status,
        'checked_at': checked_at or '—',
    }
