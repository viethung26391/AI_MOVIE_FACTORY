"""Offline R4 acceptance: database delete, dropdown catalog, proxy launch and session import.

No real Muse account, browser or external network is contacted in these tests.
"""
from pathlib import Path
import sqlite3
import pytest
from app.storage import Store
from app.project_options import VISUAL_STYLES,DIALOGUE_LANGUAGES,SUBTITLE_OPTIONS,suggest_visual_style
from app.login_manager import (LoginError, normalize_http_proxy,muse_cookie_payload,
                               extract_account_id,import_muse_session,run_login,
                               safe_profile_dir,save_proxy_password,read_proxy_password)

@pytest.fixture
def store(tmp_path):
    s=Store(tmp_path/'studio.db')
    yield s
    s.close()

def test_dropdowns_are_grounded_and_local():
    assert len(VISUAL_STYLES)>=10
    assert ('Tiếng Việt','vi-VN') in DIALOGUE_LANGUAGES
    assert ('Không lời thoại','none') in DIALOGUE_LANGUAGES
    assert any(code=='VI+EN' for _,code in SUBTITLE_OPTIONS)
    assert suggest_visual_style('Một câu chuyện xuyên không về triều đại')=='Người thật — cổ trang'

def test_delete_project_backup_preserves_other_project_and_media(store,tmp_path):
    p=store.create_project('Film A','Idea A');q=store.create_project('Film B','Idea B')
    cid=store.add_character(p,'Hero','A hero')
    eid=store.add_environment(p,'Forest','A forest')
    scene=store.add_scene(p,'S01E01','Scene 1','Hello',duration_sec=10)
    shot=store.add_shot(p,scene,'Wide shot',5)
    media=tmp_path/'my_approved_master.png';media.write_bytes(b'FAKE_ASSET')
    store.db.execute('UPDATE characters SET master_path=? WHERE project_id=? AND id=?',
                     (str(media),p,cid))
    store.db.commit()
    res=store.delete_project(p,tmp_path/'backups')
    assert store.project(p) is None
    assert store.project(q) is not None
    assert not store.characters(p) and not store.scenes(p) and not store.shots(p)
    assert media.read_bytes()==b'FAKE_ASSET'
    backup=sqlite3.connect(res['database_backup'])
    try:
        assert backup.execute('SELECT title FROM projects WHERE id=?',(p,)).fetchone()[0]=='Film A'
        assert backup.execute('SELECT count(*) FROM shots WHERE project_id=?',(p,)).fetchone()[0]==1
    finally:backup.close()

def test_delete_blocked_for_unresolved_jobs(store,tmp_path):
    pid=store.create_project('Film','Idea')
    store.db.execute("INSERT INTO muse_jobs(id,project_id,shot_id,status,created_at,updated_at) "
                     "VALUES('job1',?, 'SHOT_001','started','now','now')",(pid,))
    store.db.commit()
    with pytest.raises(ValueError,match='chưa kết thúc'):
        store.delete_project(pid,tmp_path/'backups')
    assert store.project(pid)
    assert not (tmp_path/'backups').exists()

def test_login_slot_global_survives_project_delete(store,tmp_path):
    pid=store.create_project('Movie','Plot')
    profile_id=store.add_login_profile('MUSE 01','proxy.example:8000','bob')
    assert profile_id.startswith('MPL_')
    assert store.login_profile(profile_id)['proxy_server']=='http://proxy.example:8000'
    store.delete_project(pid,tmp_path/'backups')
    assert store.login_profile(profile_id)

def test_proxy_requires_http_user_and_no_inline_secret():
    assert normalize_http_proxy('http://proxy.test:8000','u')=='http://proxy.test:8000'
    for url,username in [('http://user:pw@proxy.test:80','user'),('socks5://proxy.test:80','user'),
                         ('proxy.test:8080',''),('http://proxy.test','user'),
                         ('http://proxy.test:8000/private','user')]:
        with pytest.raises(LoginError):normalize_http_proxy(url,username)

def test_cookies_filter_out_unrelated_domains_and_require_session():
    cookies=[{'domain':'.muse.ai','name':'hatch_sess','value':'SESSION_VALUE','expires':1943000000},
             {'domain':'.muse.ai','name':'hatch_vml','value':'V','expires':1943000000},
             {'domain':'.gmail.com','name':'SID','value':'DO_NOT_EXPORT'},
             {'domain':'.fake-muse.ai','name':'hatch_sess','value':'DO_NOT_EXPORT'}]
    data=muse_cookie_payload(cookies,'MPL_FFFFFFFFFFFF')
    assert set(data['cookies'])=={'hatch_sess','hatch_vml'}
    assert data['expires']['hatch_sess']==1943000000
    assert muse_cookie_payload(cookies[2:],'x') is None

class FakeClient:
    def __init__(self):self.calls=[];self.proxy=None;self.disabled=[]
    def import_account(self,payload):
        assert payload['proxy']['server']=='http://proxy.example:8080' or payload['proxy']['server']=='http://proxy.test:8000'
        self.calls.append(('import',payload['label'],list(payload['cookies'])))
        return {'account':{'id':'abc123'}}
    def _account_id(self,aid):return aid
    def proxy_save(self,aid,proxy):
        self.proxy=proxy
        self.calls.append(('proxy_save',aid))
        return {}
    def accounts(self):
        return {'accounts':[{'id':'abc123','label':'MPL_FFFFFFFFFFFF',
                             'proxy':{'server':self.proxy['server'] if self.proxy else None}}]}
    def account_disable(self,aid):self.disabled.append(aid)

class FakePage:
    def goto(self,url,**kwargs):assert url=='https://muse.ai/'
class FakeContext:
    def __init__(self):self.pages=[FakePage()];self.closed=False
    def cookies(self,urls):
        return [{'domain':'.muse.ai','name':'hatch_sess','value':'test-session'}]
    def close(self):self.closed=True
class FakeBrowser:
    def __init__(self):self.config=None;self.context=FakeContext()
    def launch_persistent_context(self,**kwargs):
        self.config=kwargs
        return self.context

def test_doubleclick_login_uses_proxy_and_persistent_profile(tmp_path):
    profile={'id':'MPL_FFFFFFFFFFFF','proxy_server':'http://proxy.example:8080',
             'proxy_username':'alice','label':'MUSE 01'}
    fake=FakeBrowser();client=FakeClient();messages=[]
    res=run_login(profile,'secret',tmp_path,client,progress=messages.append,
                  browser_factory=fake,proxy_checker=lambda p:'8.8.8.8',poll_interval=0)
    assert res['gateway_account_id']=='abc123'
    assert fake.config['proxy']=={'server':'http://proxy.example:8080',
                                 'username':'alice','password':'secret'}
    assert fake.config['user_data_dir']==str(safe_profile_dir(tmp_path,profile['id']))
    assert fake.config['headless'] is False
    assert fake.context.closed
    assert [x[0] for x in client.calls]==['import','proxy_save']
    assert not any('secret' in x or 'test-session' in x for x in messages)

def test_proxy_error_prevents_chrome_launch(tmp_path):
    p={'id':'MPL_FFFFFFFFFFFF','proxy_server':'http://proxy.test:80',
       'proxy_username':'alice'}
    browser=FakeBrowser()
    def fail(proxy):raise LoginError('Proxy failed')
    with pytest.raises(LoginError,match='Proxy failed'):
        run_login(p,'secret',tmp_path,FakeClient(),browser_factory=browser,proxy_checker=fail)
    assert browser.config is None

def test_proxy_save_failure_requests_disable():
    class FailClient(FakeClient):
        def proxy_save(self,aid,proxy):raise RuntimeError('do not include credentials')
    client=FailClient()
    with pytest.raises(LoginError,match='CHƯA gắn proxy'):
        import_muse_session(client,[{'domain':'muse.ai','name':'hatch_sess','value':'V'}],
                            'MPL_FFFFFFFFFFFF',{'server':'http://proxy.test:8000','username':'a','password':'b'})
    assert client.disabled==['abc123']

class FakeVault:
    def __init__(self):self.data={}
    def set_password(self,service,name,pwd):self.data[(service,name)]=pwd
    def get_password(self,service,name):return self.data.get((service,name))
    def delete_password(self,service,name):self.data.pop((service,name),None)

def test_password_is_not_in_database(store):
    vault=FakeVault()
    pid=store.add_login_profile('MUSE01','proxy.test:8000','myproxyuser')
    save_proxy_password(pid,'secret42',vault=vault)
    assert read_proxy_password(pid,vault=vault)=='secret42'
    assert b'secret42' not in store.path.read_bytes()

def test_fork_returns_added_list_and_proxy_is_atomic():
    class AddedClient(FakeClient):
        def import_account(self,payload):
            assert payload['proxy']['server']=='http://proxy.test:8000'
            assert payload['proxy']['username']=='u'
            return {'added':[{'id':'abc123','label':payload['label']}],'count':1}
    aid=import_muse_session(AddedClient(),
        [{'domain':'muse.ai','name':'hatch_sess','value':'v'}],
        'MPL_FFFFFFFFFFFF',{'server':'http://proxy.test:8000','username':'u','password':'p'})
    assert aid=='abc123'

def test_prelogin_csv_parsing_and_bounds(tmp_path):
    from app.login_manager import read_login_slots_csv
    p=tmp_path/'proxies.csv'
    p.write_text('label,server,username,password\nMUSE 01,http://a.test:8080,u1,"p,1"\nMUSE 02,b.test:8111,u2,p2\n',encoding='utf-8')
    assert read_login_slots_csv(p,1)==[
        ('MUSE 01','http://a.test:8080','u1','p,1'),
        ('MUSE 02','http://b.test:8111','u2','p2')]
    with pytest.raises(LoginError,match='20'):
        read_login_slots_csv(p,19)
    p.write_text('label,server,username,password\nMuse,http://a.test:8080,u,p1\nmuse,http://b.test:8080,u,p2\n')
    with pytest.raises(LoginError,match='trùng'):
        read_login_slots_csv(p)
