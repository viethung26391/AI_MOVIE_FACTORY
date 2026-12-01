"""Real Windows DPAPI/SQLite with mocked direct HTTP; no network."""
import os
import pytest
from fixture_legacy_direct import legacy_fake_direct
import requests
from app.cp07_api_health import check_connection
from app.cp07_api_pool import PROBE_PROJECT
from app.cp07_direct_live_ui import read_pool
from app.cp07_api_rejection import ApiRejection
from app.cp07_unified_router import RouteError
from test_cp07_api_settings import manager,add,act
from test_cp07_api_pool import reserve
from test_cp07_api_failover import claude
from test_cp07_pool_endpoint import success

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI required')

def prepare(m):
    add(m);act(m,'enable',cid='K1',enabled=True)
    return m.snapshot()

def probe(m):
    d=m.snapshot();return check_connection(m.service,'K1',expected_revision=d['vault']['revision'],expected_binding=d['binding'])

def fake(monkeypatch,response):
    calls=[]
    def post(self,url,**kw):
        calls.append(kw['json'])
        if isinstance(response,Exception):raise response
        return response
    monkeypatch.setattr(requests.Session,'post',post);return calls

def good():
    r=success();r.body['content']=[{'type':'text','text':'{"health":"OK"}'}]
    return r

def test_probe_verified_ready_and_accounted(manager,monkeypatch):
    prepare(manager);calls=fake(monkeypatch,good())
    assert probe(manager)['state']=='READY' and len(calls)==1
    assert manager.snapshot()['pool']['connections']['K1']['usage']['tpm']==15
    assert reserve(manager.service.open(),1)

def test_probe_wrong_output_not_ready(manager,monkeypatch):
    prepare(manager);calls=fake(monkeypatch,success())
    assert probe(manager)['state']=='PROBE_RESPONSE_INVALID' and len(calls)==1
    assert manager.snapshot()['pool']['connections']['K1']['state']=='UNVERIFIED'

def test_probe_auth_rejection_no_retry(manager,monkeypatch):
    prepare(manager);calls=fake(monkeypatch,claude(401,'authentication_error'))
    assert probe(manager)['state']=='AUTH_REJECTED' and len(calls)==1
    assert manager.snapshot()['pool']['connections']['K1']['state']=='REVOKED'
    with pytest.raises(RouteError,match='NOT_ADMISSIBLE'):probe(manager)
    assert len(calls)==1

def test_probe_unknown_no_repeat_and_live_lease(manager,monkeypatch):
    prepare(manager);calls=fake(monkeypatch,requests.Timeout())
    assert probe(manager)['state']=='UNKNOWN'
    with pytest.raises(RouteError,match='NOT_ADMISSIBLE'):probe(manager)
    d=manager.snapshot()['pool'];assert len(calls)==1 and d['jobs'][0]['project_id']==PROBE_PROJECT
    assert d['jobs'][0]['state']=='UNKNOWN' and d['jobs'][0]['connection_id']=='K1'

def test_probe_quota_and_disabled_guard(manager,monkeypatch):
    prepare(manager);calls=fake(monkeypatch,good())
    act(manager,'limits',scope='providers',scope_id='CLAUDE',budget=dict(concurrency=1,rpm=None,rpd=None,tpm=1,tpd=None))
    with pytest.raises(RouteError,match='NOT_ADMISSIBLE'):probe(manager)
    act(manager,'enable',cid='K1',enabled=False)
    with pytest.raises(RouteError,match='ENABLE_FIRST'):probe(manager)
    assert not calls

def test_probe_live_monitor_reads_no_http(manager,monkeypatch):
    prepare(manager)
    # Use real time for monitor because the production reader has no fake clock.
    from app.cp07_api_settings import ApiSettings
    m=ApiSettings(manager.service.home);p=m.service.open();p.set_health('K1','READY');a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED')
    calls=fake(monkeypatch,good());d=read_pool(m.service.home)
    assert d['state']=='LOCAL_ONLY' and d['jobs'][0]['task_id']=='T1'
    assert d['jobs'][0]['connection_id']=='K1' and d['jobs'][0]['state']=='SEND_CLAIMED'
    assert not calls and 'fixture-key' not in str(d)
