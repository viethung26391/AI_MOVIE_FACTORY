"""Offline tests of the opt-in integrated installer/proxy management. No GitHub or Muse login."""
from pathlib import Path
import io, json, zipfile, pytest, os, sys, struct
from unittest.mock import patch
from app.muse2api_manager import (
    GatewayManager, ManagerError, _unpack_snapshot, _save_env, _write_concurrency,
    install_gateway,RELEASE,SNAPSHOT_URL,gateway_dir,
)
from app.providers import MuseClient


def make_source(files=None):
    files=files or {'app.py':'app=1\n','engine.py':'x=1\n','store.py':'x=1\n',
       'proxy.py':'x=1\n','requirements.txt':'requests>=2\n','LICENSE':'MIT\n',
       'extension/popup.html':'<h1>1</h1>\n'}
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,body in files.items():z.writestr('muse2api-1.6.12/'+name,body)
    return buf.getvalue()


def test_secure_extract_rejects_traversal(tmp_path):
    data=make_source({'../../../../evil.txt':'x'})
    with pytest.raises(ManagerError,match='nguy hiểm'):
        _unpack_snapshot(data,tmp_path/'dest')
    assert not (tmp_path/'evil.txt').exists()


def test_installer_no_network_no_git_and_no_overwrite(tmp_path):
    commands=[]
    def fake_run(args,**kwargs):
        commands.append(args)
        return 'ok'
    res=install_gateway(tmp_path,2,fetch=lambda:make_source(),runner=fake_run)
    assert res['release']==RELEASE
    assert (gateway_dir(tmp_path)/'app.py').exists()
    assert (gateway_dir(tmp_path)/'HUNGPV_INSTALL_INFO.json').exists()
    assert (gateway_dir(tmp_path)/'.env').exists()
    assert 'MUSE2API_CONCURRENCY=2' in (gateway_dir(tmp_path)/'.env').read_text()
    # Validate actual command order and the required interpreter check, rather
    # than assuming POSIX's two commands on Windows.
    from app.muse2api_manager import _PY312_CHECK, gateway_venv, _venv_python
    win=os.name=='nt'
    external=win and (getattr(sys,'frozen',False) or sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8)
    assert len(commands)==2+int(win)+int(external)
    offset=int(external)
    if external:assert commands[0][-2:]==['-c',_PY312_CHECK]
    assert commands[offset][-3:]==['-m','venv',str(gateway_venv(tmp_path))]
    vpy=str(_venv_python(gateway_venv(tmp_path)))
    if win:assert commands[offset+1]==[vpy,'-c',_PY312_CHECK]
    assert commands[-1][:5]==[vpy,'-m','pip','install','-r']
    assert Path(commands[-1][-1]).name=='requirements.txt' 
    assert not any('git' in str(x) for cmd in commands for x in cmd)
    with pytest.raises(ManagerError,match='đã tồn tại'):
        install_gateway(tmp_path,2,fetch=lambda:make_source(),runner=fake_run)


def test_key_persistence_and_concurrency_changes(tmp_path):
    d=tmp_path/'gw';d.mkdir()
    _save_env(d,3,'m2a_fixed_abcdef')
    assert 'm2a_fixed_abcdef' in (d/'.env').read_text()
    _write_concurrency(d,5)
    s=(d/'.env').read_text()
    assert 'MUSE2API_CONCURRENCY=5' in s
    assert 'm2a_fixed_abcdef' in s
    _write_concurrency(d,20)
    assert 'MUSE2API_CONCURRENCY=20' in (d/'.env').read_text()
    with pytest.raises(ManagerError):_write_concurrency(d,21)


def test_proxy_test_and_save_never_return_password(monkeypatch):
    calls=[]
    class Response:
        status_code=200;ok=True
        def json(self):return {'proxy_reachable':True,'exit_ip':'203.0.113.10','session_ok':False}
    def request(self,method,url,**kwargs):
        calls.append((method,url,kwargs))
        return Response()
    monkeypatch.setattr('requests.Session.request',request)
    client=MuseClient('admin')
    proxy={'server':'socks5://proxy.example.com:1080','username':'foo','password':'secret'}
    raw=client.proxy_test('a01',proxy)
    client.proxy_save('a01',proxy)
    assert raw['proxy_reachable'] is True
    assert calls[0][1].endswith('/admin/accounts/a01/proxy/test')
    assert calls[1][1].endswith('/admin/accounts/a01')
    assert calls[1][0]=='PATCH'
    assert calls[1][2]['json']['proxy']==proxy
    for account in ('../outside','evil%2Fescape',''):
        with pytest.raises(Exception):client.proxy_save(account,proxy)


def test_gateway_refuses_to_stop_unowned_process(tmp_path):
    mgr=GatewayManager(tmp_path)
    with pytest.raises(ManagerError,match='không sở hữu'):
        mgr.stop()


def test_proxy_csv_validates_known_20_accounts_and_no_cross_assignment(tmp_path):
    from app.muse2api_manager import read_proxy_csv
    ids=[f'a{i:02d}' for i in range(1,21)]
    csvfile=tmp_path/'proxy.csv'
    csvfile.write_text('account_id,server,username,password\n'+
        ''.join(f'{aid},socks5://proxy{i}.example.com:1080,user{i},pass{i}\n'
                for i,aid in enumerate(ids,1)),encoding='utf-8')
    data=read_proxy_csv(csvfile,ids)
    assert len(data)==20
    assert data[0][0]=='a01'
    assert data[-1][0]=='a20'
    assert data[7][1]['server']=='socks5://proxy8.example.com:1080'
    assert data[7][1]['password']=='pass8'
    with pytest.raises(ManagerError):read_proxy_csv(csvfile,['a01'])


@pytest.mark.parametrize('needs_launcher',[False,True])
def test_installer_windows_checks_py312_before_pip(tmp_path,monkeypatch,needs_launcher):
    """Exercise both Windows installer branches offline without mutating os.name globally."""
    import types
    import app.muse2api_manager as manager
    class WindowsOS:
        name='nt'
        def __getattr__(self,name):return getattr(os,name)
    monkeypatch.setattr(manager,'os',WindowsOS())
    monkeypatch.setattr(manager,'sys',types.SimpleNamespace(executable='studio-python',version_info=(3,13) if needs_launcher else (3,12),frozen=False))
    monkeypatch.setattr(manager.shutil,'which',lambda name:'py.exe' if name=='py' else None)
    commands=[]
    manager.install_gateway(tmp_path,2,fetch=make_source,runner=lambda args,**kwargs:commands.append(args) or 'ok')
    venv=manager.gateway_venv(tmp_path);vpy=str(venv/'Scripts/python.exe')
    py=['py.exe','-3.12'] if needs_launcher else ['studio-python']
    prefix=[py+['-c',manager._PY312_CHECK]] if needs_launcher else []
    assert commands[:-1]==prefix+[py+['-m','venv',str(venv)],[vpy,'-c',manager._PY312_CHECK]]
    assert commands[-1][:5]==[vpy,'-m','pip','install','-r']
