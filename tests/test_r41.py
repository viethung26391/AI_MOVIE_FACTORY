"""R4.1 regression tests: proxy secret reuse and truthful Account Pool status.

No real proxy, Muse account, Chrome, Qt or paid API is contacted.
"""
from pathlib import Path
import pytest
from app.storage import Store
from app.proxy_sync import ProxySyncError, find_login_slot, resolve_pool_proxy
from app.proxy_status import reconcile_account, safe_time


@pytest.fixture
def store(tmp_path):
    db=Store(tmp_path/'studio.db')
    yield db
    db.close()


def _slot(store, account_id='muse01', server='http://proxy.example:8080', user='alice'):
    pid=store.add_login_profile('MUSE 01',server,user)
    store.set_login_status(pid,'ĐÃ ĐỒNG BỘ MUSE2API',account_id,'206.125.175.10')
    return store.login_profile(pid)


def test_auto_proxy_reuses_exact_account_windows_secret(store):
    slot=_slot(store)
    calls=[]
    def vault(profile_id):
        calls.append(profile_id)
        return 'vault-secret-42'
    result=resolve_pool_proxy('muse01',slot['proxy_server'],slot['proxy_username'],
        profiles=store.login_profiles(),read_secret=vault)
    assert result == {'server':'http://proxy.example:8080','username':'alice','password':'vault-secret-42'}
    assert calls == [slot['id']]
    assert b'vault-secret-42' not in store.path.read_bytes()


def test_auto_password_never_crosses_account_id(store):
    slot=_slot(store,'muse01')
    with pytest.raises(ProxySyncError, match='chưa có password'):
        resolve_pool_proxy('muse02',slot['proxy_server'],slot['proxy_username'],
            profiles=store.login_profiles(),read_secret=lambda _: 'WRONG-ACCOUNT-SECRET')


def test_changing_server_or_username_requires_new_secret(store):
    slot=_slot(store)
    for server,username in [('http://different.example:8080','alice'),
                            (slot['proxy_server'],'other')]:
        with pytest.raises(ProxySyncError,match='Cần nhập password mới'):
            resolve_pool_proxy('muse01',server,username,profiles=store.login_profiles(),
                               read_secret=lambda _: 'OLD-PASSWORD')
    result=resolve_pool_proxy('muse01','http://different.example:8080','alice','NEW-PASS',
                              profiles=store.login_profiles(),read_secret=lambda _: 'OLD-PASSWORD')
    assert result['password']=='NEW-PASS'


def test_missing_windows_vault_secret_is_not_silent(store):
    slot=_slot(store)
    with pytest.raises(ProxySyncError,match='chưa có password'):
        resolve_pool_proxy('muse01',slot['proxy_server'],slot['proxy_username'],
            profiles=store.login_profiles(),read_secret=lambda _: None)


def test_duplicate_bound_account_is_blocked(store):
    slot=_slot(store)
    other=dict(slot)
    other['id']='MPL_OTHER'
    with pytest.raises(ProxySyncError,match='Nhiều Muse Login'):
        find_login_slot('muse01',[slot,other])


def test_saved_proxy_test_ip_persists_after_db_reopen(tmp_path):
    path=tmp_path/'studio.db'
    s=Store(path)
    result={'proxy_reachable':True,'exit_ip':'206.125.175.10',
            'session_ok':True,'workspace_status':'assigned','tested_saved_proxy':True}
    assert s.save_proxy_check('muse01','http://proxy.example:8080',result)
    s.close()
    reopened=Store(path)
    check=reopened.proxy_check('muse01')
    row=reconcile_account({'id':'muse01','label':'Muse01','ok':True,
                           'proxy':{'server':'http://proxy.example:8080'}},check)
    assert row['exit_ip']=='206.125.175.10 (test gần nhất)'
    assert row['status']=='OK'
    assert row['checked_at']!='—'
    assert b'workspace_status' not in path.read_bytes()
    reopened.close()


def test_failed_saved_proxy_test_clears_old_ip_and_stale_ok(store):
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':True,'exit_ip':'206.125.175.10',
         'session_ok':True,'tested_saved_proxy':True})
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':False,'exit_ip':None,
         'session_ok':None,'tested_saved_proxy':True})
    row=reconcile_account({'id':'muse01','ok':True,
         'proxy':{'server':'http://proxy.example:8080'}},store.proxy_check('muse01'))
    assert row['exit_ip']=='Không kết nối'
    assert row['status']=='Proxy lỗi'
    assert not store.proxy_check('muse01')['exit_ip']


def test_unsaved_test_cannot_overwrite_verified_saved_ip(store):
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':True,'exit_ip':'206.125.175.10',
         'session_ok':True,'tested_saved_proxy':True})
    assert not store.save_proxy_check('muse01','http://other:9090',
        {'proxy_reachable':False,'exit_ip':None,
         'session_ok':None,'tested_saved_proxy':False})
    assert store.proxy_check('muse01')['exit_ip']=='206.125.175.10'


def test_new_proxy_save_invalidates_old_ip_even_if_gateway_returns_stale_data(store):
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':True,'exit_ip':'206.125.175.10',
         'session_ok':True,'tested_saved_proxy':True})
    store.invalidate_proxy_check('muse01','http://proxy.other:8000')
    row=reconcile_account({'id':'muse01','ok':True,
                           'proxy':{'server':'http://proxy.other:8000'},
                           'proxy_exit_ip':'206.125.175.10'},store.proxy_check('muse01'))
    assert row['exit_ip']=='Chưa kiểm tra (proxy vừa lưu)'
    assert row['status']=='Chưa kiểm tra'


def test_proxy_changed_externally_does_not_reuse_old_verified_ip(store):
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':True,'exit_ip':'206.125.175.10',
         'session_ok':True,'tested_saved_proxy':True})
    row=reconcile_account({'id':'muse01','ok':None,
                           'proxy':{'server':'http://proxy.other:8000'}},store.proxy_check('muse01'))
    assert row['exit_ip']=='Chưa kiểm tra'


def test_login_egress_ip_is_labeled_not_confused_with_saved_proxy_test(store):
    slot=_slot(store)
    row=reconcile_account({'id':'muse01','ok':None,
                           'proxy':{'server':slot['proxy_server']}},None,slot)
    assert row['exit_ip']=='206.125.175.10 (lúc đăng nhập)'
    assert row['status']=='Chưa kiểm tra'


def test_proxy_server_does_not_display_embedded_password():
    row=reconcile_account({'id':'muse01','proxy':{'server':'http://secret:password@host:8080'}})
    assert 'secret' not in str(row)
    assert 'password' not in str(row)


def test_session_update_keeps_latest_ip(store):
    store.save_proxy_check('muse01','http://proxy.example:8080',
        {'proxy_reachable':True,'exit_ip':'206.125.175.10',
         'session_ok':True,'tested_saved_proxy':True})
    assert store.set_proxy_session('muse01',False)
    row=reconcile_account({'id':'muse01','ok':True,
                           'proxy':{'server':'http://proxy.example:8080'}},store.proxy_check('muse01'))
    assert row['exit_ip'].startswith('206.125.175.10')
    assert row['status']=='Lỗi phiên'


def test_time_format_is_vietnam_timezone():
    assert safe_time('2026-11-24T03:00:00+00:00')=='24/11 10:00'
