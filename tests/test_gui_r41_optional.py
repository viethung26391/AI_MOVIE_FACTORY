"""Real PySide6 GUI regression. Runs on Windows when PySide6 is installed.

Never contacts Muse2API: a deterministic fake client returns the exact result
observed by the user and a list without exit_ip. This test is skipped if Qt is
not installed in the build environment.
"""
import os
import pytest

qt = pytest.importorskip('PySide6.QtWidgets')
from PySide6.QtWidgets import QApplication


def test_account_pool_updates_ip_and_reuses_proxy_password(tmp_path, monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    monkeypatch.setenv('HUNGPV_MOVIE_HOME', str(tmp_path))
    from app import ui
    monkeypatch.setattr(ui, 'APP_HOME', tmp_path)
    monkeypatch.setattr(ui, 'read_proxy_password', lambda _: 'stored-HTTP-proxy-pass')
    app = QApplication.instance() or QApplication([])
    studio = ui.Studio(legacy_workspace=True)
    class FakeMuse:
        def accounts(self):
            return {'accounts':[{'id':'muse01','label':'MPL_ACCOUNT_1','ok':True,
                                 'proxy':{'server':'http://proxy.example:8000'}}]}
        def proxy_test(self,aid,payload):
            assert aid=='muse01'
            assert payload=={'server':'http://proxy.example:8000',
                             'username':'myproxyuser','password':'stored-HTTP-proxy-pass'}
            return {'proxy_reachable':True,'exit_ip':'206.125.175.10',
                    'session_ok':True,'workspace_status':'assigned',
                    'tested_saved_proxy':True}
    fake=FakeMuse()
    monkeypatch.setattr(studio,'muse_client',lambda:fake)
    monkeypatch.setattr(studio,'run_worker',lambda fn,cb:cb(fn()))
    monkeypatch.setattr(studio,'info',lambda message:None)
    profile_id=studio.store.add_login_profile('MUSE 01','http://proxy.example:8000','myproxyuser')
    studio.store.set_login_status(profile_id,'ĐÃ ĐỒNG BỘ','muse01','')
    studio.do_refresh_accounts()
    assert studio.proxy_accounts.item(0,4).text()=='Chưa kiểm tra'
    studio.proxy_accounts.selectRow(0)
    assert studio.proxy_user.text()=='myproxyuser'
    assert studio.proxy_password.text()==''  # never expose the password to QLineEdit
    studio.do_proxy_test()
    assert studio.proxy_accounts.item(0,4).text()=='206.125.175.10 (test gần nhất)'
    assert studio.proxy_accounts.item(0,5).text()=='OK'
    studio.do_refresh_accounts()
    assert studio.proxy_accounts.item(0,4).text()=='206.125.175.10 (test gần nhất)'
    assert studio.proxy_accounts.item(0,6).text()!='—'
    studio.auto_timer.stop()
    studio.close()
