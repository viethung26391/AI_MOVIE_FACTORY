"""P3B actual Windows vault plus durable SQLite, no API requests."""
import copy
import os
import pytest
from app.cp07_pool_config import PoolConfiguration
from app.cp07_unified_router import RouteError
from test_cp07_api_pool import cap,reserve
from test_cp07_api_failover import evidence_auth

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI required')

@pytest.fixture
def service(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    return PoolConfiguration(tmp_path/'studio',clock=lambda:100000)

def add(s,cid='K1',rev=0,enabled=True):
    return s.vault.register(cid,'fixture-key-'+cid,provider='CLAUDE',group_id='C1',
              model_id='model-CLAUDE',base_url='https://api.anthropic.com',enabled=enabled,expected_revision=rev)

def config():
    return {'providers':{'CLAUDE':cap(3)},'groups':{'C1':{'provider':'CLAUDE','limits':cap(2)}},
            'connections':{'K1':{'provider':'CLAUDE','group_id':'C1','model_id':'model-CLAUDE','limits':cap(1),'enabled':True}}}

def setup(s):
    add(s);return s.synchronize(config(),expected_vault_revision=1)

def test_initial_binding_and_no_secret_sqlite(service):
    p=setup(service);assert service.open().binding()==p.binding()
    assert p.snapshot()['connections']['K1']['state']=='UNVERIFIED'
    assert b'fixture-key-K1' not in p.path.read_bytes()
    with service.guard(p):assert p.snapshot()['providers']['CLAUDE']['usage']['rpm']==0

def test_add_preserves_quota_and_stales_old_runtime(service):
    p=setup(service);p.set_health('K1','READY');a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.transition(a['lease_id'],'COMPLETED',actual_tokens=50)
    before=p.binding();add(service,'K2',1)
    with pytest.raises(RouteError,match='SELECTION_MISMATCH'):service.open()
    c=config();c['connections']['K2']=dict(c['connections']['K1'])
    q=service.synchronize(c,expected_vault_revision=2,expected_binding=before)
    assert q.snapshot()['providers']['CLAUDE']['usage']['tpm']==50
    assert q.snapshot()['connections']['K2']['state']=='UNVERIFIED'
    with pytest.raises(RouteError,match='CONFIG_CHANGED'):p.snapshot()
    with pytest.raises(RouteError,match='NO_RESEND'):reserve(q,1)

def test_config_change_during_send_blocked(service):
    p=setup(service);p.set_health('K1','READY');a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');before=p.binding()
    c=config();c['providers']['CLAUDE']['rpm']=5
    with pytest.raises(RouteError,match='INFLIGHT'):service.synchronize(c,expected_vault_revision=1,expected_binding=before)
    assert p.binding()==before
    p.transition(a['lease_id'],'UNKNOWN')
    q=service.synchronize(c,expected_vault_revision=1,expected_binding=before)
    assert q.snapshot()['providers']['CLAUDE']['usage']['concurrency']==1
    with pytest.raises(RouteError,match='NO_RESEND'):reserve(q,1)

def test_disable_retire_preserves_history(service):
    p=setup(service);p.set_health('K1','READY');a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.reject(a['lease_id'],evidence_auth())
    before=p.binding();service.vault.set_enabled('K1',False,expected_revision=1)
    c=config();c['connections']['K1']['enabled']=False
    q=service.synchronize(c,expected_vault_revision=2,expected_binding=before)
    service.vault.retire('K1',expected_revision=2)
    r=service.synchronize(c,expected_vault_revision=3,expected_binding=q.binding())
    assert r.snapshot()['connections']['K1']['state']=='DISABLED'
    assert r.snapshot()['providers']['CLAUDE']['usage']['rpm']==1
    with pytest.raises(RouteError,match='NO_RESEND'):reserve(r,1)
    assert reserve(r,2) is None

def test_aba_config_hash_does_not_reactivate_old_pool(service):
    p=setup(service);before=p.binding()
    c=config();c['providers']['CLAUDE']['rpm']=5
    q=service.synchronize(c,expected_vault_revision=1,expected_binding=before)
    r=service.synchronize(config(),expected_vault_revision=1,expected_binding=q.binding())
    assert r.config_sha256==p.config_sha256
    with pytest.raises(RouteError,match='CONFIG_CHANGED'):p.snapshot()
    with pytest.raises(RouteError,match='BINDING_CONFLICT'):
        service.synchronize(config(),expected_vault_revision=1,expected_binding=before)

def test_reassignment_and_vault_mismatch_rejected(service):
    p=setup(service);c=config();c['connections']['K1']['model_id']='different'
    with pytest.raises(RouteError,match='METADATA_MISMATCH'):
        service.synchronize(c,expected_vault_revision=1,expected_binding=p.binding())
    with pytest.raises(RouteError,match='REASSIGN'):
        p.reconfigure(c,vault_sha256='a'*64)
    assert service.open().binding()==p.binding()

def test_new_key_inherits_group_cooldown(service):
    from app.cp07_api_rejection import ApiRejection
    p=setup(service);p.set_health('K1','READY');a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.reject(a['lease_id'],ApiRejection('CLAUDE',429,'GROUP_QUOTA_REJECTED',120))
    add(service,'K2',1);c=config();c['connections']['K2']=dict(c['connections']['K1'])
    q=service.synchronize(c,expected_vault_revision=2,expected_binding=p.binding())
    assert q.snapshot()['connections']['K2']['state']=='COOLDOWN'
    assert q.snapshot()['connections']['K2']['cooldown_remaining_sec']==120
    assert reserve(q,2) is None

def test_vault_change_invalidates_guard_before_send(service):
    p=setup(service);service.vault.set_enabled('K1',False,expected_revision=1)
    with pytest.raises(RouteError,match='METADATA_MISMATCH'):
        with service.guard(p):pytest.fail('must not dispatch')
    assert p.snapshot()['providers']['CLAUDE']['usage']['rpm']==0
