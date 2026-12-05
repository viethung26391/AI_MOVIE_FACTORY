import json
from types import SimpleNamespace
import subprocess
import pytest
from app import cp07_center_probe as probe
from app.cp07_hub_boundary import HubNotReady,TOOL_ID,CENTER_SOURCE_COMMIT

def report():
    return dict(connection='PREFLIGHT_VERIFIED',tool_id=TOOL_ID,
        contract_version='1.1-staging',sdk_version='1.1-candidate',
        hub_status='ONLINE',provider_scopes=['gpt','muse'],
        provider_execution='NOT_VERIFIED',production_ready=False,
        dispatch_enabled=False,sdk_source_commit=CENTER_SOURCE_COMMIT)

def test_valid_observation():
    r=report()
    assert probe.decode_report(json.dumps(r).encode())==r

@pytest.mark.parametrize('change',[
    {'tool_id':'aff'},{'dispatch_enabled':True},{'production_ready':0},
    {'provider_scopes':['gpt']},{'provider_scopes':['gpt','muse','muse']},
    {'provider_scopes':['gpt','muse',{}]},{'sdk_source_commit':'0'*40},
    {'private':'SECRET'},{'hub_status':'READY'}])
def test_reject_mismatch(change):
    with pytest.raises(HubNotReady,match='^CENTER_REPORT_NOT_VERIFIED$'):
        probe.decode_report(json.dumps(dict(report(),**change)).encode())

@pytest.mark.parametrize('raw',[b'',b'{',b'[]',b'x'*16385,b'\xff'])
def test_bad_output(raw):
    with pytest.raises(HubNotReady):probe.decode_report(raw)

def test_subprocess_reuses_cli_and_never_exposes_raw_stderr(tmp_path,monkeypatch):
    calls=[]
    def run(args,**kw):
        calls.append((args,kw));return SimpleNamespace(returncode=0,stdout=json.dumps(report()).encode(),stderr=b'SECRET')
    monkeypatch.setattr(probe.subprocess,'run',run)
    out=probe.run_probe(tmp_path,tmp_path/'tool.dpapi')
    args,kw=calls[0]
    assert args[1:6]==['-E','-s','-B','-X','utf8']
    assert args[6].endswith('CHECK_GATEWAY_CENTER.py')
    assert args[-4:]==['--sdk-root',str(tmp_path),'--credential',str(tmp_path/'tool.dpapi')]
    assert kw['stdin']==subprocess.DEVNULL and kw['timeout']==35 and not kw.get('shell',False)
    assert 'SECRET' not in str(out)

def test_failed_check_does_not_leak_stderr_or_fallback(tmp_path,monkeypatch):
    calls=[]
    def run(*args,**kw):
        calls.append(1);return SimpleNamespace(returncode=1,stdout=b'',stderr=b'SECRET')
    monkeypatch.setattr(probe.subprocess,'run',run)
    with pytest.raises(HubNotReady,match='^CENTER_PREFLIGHT_BLOCKED$'):
        probe.run_probe(tmp_path,tmp_path/'tool.dpapi')
    assert calls==[1]

def test_timeout_no_retry(tmp_path,monkeypatch):
    calls=[]
    def run(*args,**kw):
        calls.append(1);raise subprocess.TimeoutExpired('SECRET',35)
    monkeypatch.setattr(probe.subprocess,'run',run)
    with pytest.raises(HubNotReady,match='^CENTER_PREFLIGHT_BLOCKED$'):
        probe.run_probe(tmp_path,tmp_path/'tool.dpapi')
    assert calls==[1]

def test_relative_source_not_executed(monkeypatch):
    def fail(*a,**k):raise AssertionError('must not execute')
    monkeypatch.setattr(probe.subprocess,'run',fail)
    with pytest.raises(HubNotReady,match='ABSOLUTE_PATH'):
        probe.run_probe('relative','relative')
