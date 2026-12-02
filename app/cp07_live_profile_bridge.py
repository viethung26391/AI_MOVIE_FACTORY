"""Read-only view of existing profile metadata for explicitly isolated LIVE studio.
No cookies, Chrome directories or credential values are copied.
"""
import os,sqlite3
from contextlib import closing
from pathlib import Path

def source(home):
    value=os.environ.get('HUNGPV_TEST_PROFILE_SOURCE_ROOT')
    if not value:return None
    from .d_storage import read_policy
    from .workspace_paths import read_layout,same_path
    root=Path(value).resolve();home=Path(home).resolve()
    expected=os.environ.get('HUNGPV_EXPECTED_TEST_HOME')
    if not expected or not same_path(home,expected):raise ValueError('TEST_PROFILE_HOME_MISMATCH')
    policy=read_policy(root);layout=read_layout(root)
    if not policy or not layout or not same_path(policy['muse_home'],layout['muse_home']):raise ValueError('TEST_PROFILE_SOURCE_INVALID')
    active=Path(policy['active_home']).resolve()
    backup=(root.parent/'07. BACKUPS'/'MAIN_UPDATES').resolve()
    if same_path(home,active) or not home.is_relative_to(backup):raise ValueError('TEST_PROFILE_ISOLATION_REQUIRED')
    if not (active/'studio.db').is_file():raise ValueError('TEST_PROFILE_DB_MISSING')
    return root,active

def rows(store):
    selected=source(store.path.parent)
    if selected is None:return store.login_profiles()
    _,home=selected
    with closing(sqlite3.connect((home/'studio.db').as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row
        return [dict(r) for r in conn.execute('SELECT * FROM muse_login_profiles ORDER BY created_at,id')]

def profile(store,pid):
    return next((r for r in rows(store) if r['id']==pid),None)

def monitor_scope(store):
    selected=source(store.path.parent)
    return (store.path.parent,None) if selected is None else (selected[1],selected[0])

def require_local(store):
    if source(store.path.parent) is not None:raise ValueError('Hồ sơ Muse dùng chung ở chế độ xem; chỉnh sửa đăng nhập/proxy trong Studio chính thức.')


def gateway_flags_path(home):
    """Reuse saved source flags only when the isolated studio has no override."""
    home=Path(home)
    own=home/'gateway_auto_flags.json'
    if own.is_file():return own
    selected=source(home)
    return selected[1]/own.name if selected is not None else own
