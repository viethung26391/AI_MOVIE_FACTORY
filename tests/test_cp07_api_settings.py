"""Settings service and Qt dialog using real Windows DPAPI; no HTTP."""
import os
import pytest
from app.cp07_api_settings import ApiSettings,default_limits
from app.cp07_pool_config import PoolConfiguration
from app.cp07_unified_router import RouteError
from test_cp07_api_pool import reserve

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI required')

@pytest.fixture
def manager(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    home=tmp_path/'studio'
    return ApiSettings(home,configuration=PoolConfiguration(home,clock=lambda:100000))

def act(m,action,**kw):
    d=m.snapshot();return m.mutate(action,revision=d['vault']['revision'],binding=d['binding'],**kw)

def add(m,cid='K1'):
    return act(m,'add',cid=cid,key='fixture-key-'+cid,metadata=dict(provider='CLAUDE',group_id='C1',
        model_id='model-CLAUDE',base_url='https://api.anthropic.com',max_output_tokens=100,enabled=False))

def test_add_enable_limits_retire(manager):
    m=manager;assert not m.snapshot()['synced']
    d=add(m);assert d['synced'] and d['pool']['connections']['K1']['state']=='DISABLED'
    assert 'fixture-key' not in str(d)
    d=act(m,'enable',cid='K1',enabled=True);assert d['pool']['connections']['K1']['state']=='UNVERIFIED'
    d=act(m,'limits',scope='providers',scope_id='CLAUDE',budget=dict(default_limits(),rpm=5))
    assert d['config']['providers']['CLAUDE']['rpm']==5
    act(m,'enable',cid='K1',enabled=False)
    d=act(m,'retire',cid='K1');assert d['vault']['retired_ids']==['K1'] and not d['vault']['connections']
    assert not d['config']['connections']['K1']['enabled'] and d['synced']

def test_busy_rejects_before_vault_write(manager):
    m=manager;add(m);act(m,'enable',cid='K1',enabled=True)
    p=m.service.open();p.set_health('K1','READY');a=reserve(p,1)
    raw=m.vault.path.read_bytes()
    with pytest.raises(RouteError,match='INFLIGHT'):act(m,'enable',cid='K1',enabled=False)
    assert m.vault.path.read_bytes()==raw
    p.transition(a['lease_id'],'CANCELLED')
    assert act(m,'enable',cid='K1',enabled=False)['synced']

def test_recover_explicit_vault_mismatch(manager):
    m=manager;add(m)
    m.vault.register('K2','fixture-key-K2',provider='CLAUDE',group_id='C1',model_id='model-CLAUDE',
        base_url='https://api.anthropic.com',max_output_tokens=100,expected_revision=1)
    assert not m.snapshot()['synced']
    with pytest.raises(RouteError,match='SYNC_REQUIRED'):act(m,'enable',cid='K2',enabled=True)
    d=act(m,'sync');assert d['synced'] and 'K2' in d['config']['connections']

def test_config_and_revision_conflicts(manager):
    m=manager;d=add(m);act(m,'enable',cid='K1',enabled=True)
    with pytest.raises(RouteError,match='REVISION_CONFLICT'):
        m.mutate('retire',cid='K1',revision=d['vault']['revision'],binding=d['binding'])
    d=m.snapshot();bad=dict(default_limits(),concurrency=0)
    with pytest.raises(RouteError,match='LIMIT_INVALID'):act(m,'limits',scope='connections',scope_id='K1',budget=bad)
    assert m.snapshot()['binding']==d['binding']

def test_dialog_rows_no_secret_and_no_network(manager,monkeypatch):
    from PySide6.QtWidgets import QApplication
    from app.cp07_api_settings_ui import ApiManager
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    app=QApplication.instance() or QApplication([])
    add(manager);d=ApiManager(manager.service.home,service=manager)
    try:
        assert d.table.rowCount()==1 and d.table.item(0,0).text()=='K1'
        assert all('fixture-key' not in d.table.item(0,j).text() for j in range(d.table.columnCount()))
        d.table.selectRow(0);d.toggle()
        assert d.table.item(0,5).text()=='UNVERIFIED'
    finally:d.close();app.processEvents()
