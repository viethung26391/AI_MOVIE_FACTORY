"""Studio dialog and shared factory: real Qt/DPAPI, no network."""
import os
from types import SimpleNamespace
import pytest
from fixture_legacy_direct import legacy_fake_direct
from PySide6.QtWidgets import QApplication,QWidget,QDialog,QComboBox,QLineEdit
from app import cp07_studio_ui as ui
from app.storage import Store
from app.cp07_production_policy import normalize
from app.cp07_studio_candidate import connection_snapshot
from app.cp07_unified_router import RouteError
from app.hf16_ai_router import UsageLimit
from test_cp07_pooled_runtime import service

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI required')

class Panel(QWidget):
    def __init__(self,home):
        super().__init__()
        self.home=home;self.db=Store(home/'studio.db');self.pid=self.db.create_project('Fiction','A magic watch')
        self.st=SimpleNamespace(require_pid=lambda:self.pid,store=self.db,muse_client=lambda:SimpleNamespace(base='http://127.0.0.1:18610'),
            save_creative_note=lambda:None,r8_note=SimpleNamespace(text=lambda:''))
        self.cinema_mode=SimpleNamespace(currentText=lambda:'FAST')
        self.auto_repair=SimpleNamespace(isChecked=lambda:True)
        self.cp07_sessions={};self.submitted=[]
    def ready(self):pass
    def run(self,*args):self.submitted.append(args)

@pytest.fixture
def panel(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    app=QApplication.instance() or QApplication([])
    p=Panel(tmp_path)
    try:yield p
    finally:p.db.close();p.close();app.processEvents()

def test_new_studio_uses_saved_pool_no_key_inputs(panel,monkeypatch):
    s,p,c=service(panel.home,monkeypatch)
    def accept(d):
        d.findChild(QComboBox,'cp07Mode').setCurrentText('CLAUDE + MUSE')
        assert not any(w.echoMode()==QLineEdit.Password for w in d.findChildren(QLineEdit))
        assert d.findChild(QComboBox,'cp07ModelCLAUDE').currentData()=='claude-test'
        return QDialog.Accepted
    monkeypatch.setattr(QDialog,'exec',accept)
    ui.launch(panel)
    rt=panel.cp07_sessions[panel.pid]
    assert len(panel.submitted)==1 and set(rt.pooled_endpoints)=={'CLAUDE'}
    assert rt.endpoints['CLAUDE'].connection_id.startswith('POOL_CLAUDE_')
    assert not panel.db.proposals(panel.pid)

def test_new_project_cannot_supply_legacy_key(panel):
    with pytest.raises(RouteError,match='LEGACY_CONNECTION_SCOPE'):
        ui.assemble_runtime(panel,panel.home,panel.pid,normalize('CLAUDE + MUSE'),
            {'CLAUDE':'claude-test'},legacy_values={'CLAUDE':'fixture'})

def test_muse_only_no_vault(panel,monkeypatch):
    from app import cp07_pool_config
    class Forbidden:
        def __init__(self,*a,**kw):pytest.fail('Muse-only must not open vault')
    monkeypatch.setattr(cp07_pool_config,'PoolConfiguration',Forbidden)
    def accept(d):
        d.findChild(QComboBox,'cp07Mode').setCurrentText('MUSE ONLY')
        return QDialog.Accepted
    monkeypatch.setattr(QDialog,'exec',accept)
    ui.launch(panel)
    assert set(panel.cp07_sessions[panel.pid].endpoints)=={'MUSE'}

def test_missing_pool_no_single_key_fallback(panel,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(panel.home/'empty-local'))
    def accept(d):
        d.findChild(QComboBox,'cp07Mode').setCurrentText('CLAUDE + MUSE')
        return QDialog.Accepted
    monkeypatch.setattr(QDialog,'exec',accept)
    with pytest.raises(RouteError,match='CHOOSE_SAVED_API_MODEL'):ui.launch(panel)
    assert not panel.cp07_sessions and not panel.submitted

def test_old_owner_exact_compatibility(panel):
    policy=normalize('CLAUDE + MUSE',creativity='FAST')
    from app.cp07_unified_router import digest
    previous={'policy':policy,'connections':{'CLAUDE':{'model_id':'old-model','connection_id':'CLAUDE_'+digest({'model':'old-model','base':'https://api.nghimmo.com','output':32768})[:32]},
               'MUSE':{'model_id':'muse-spark','connection_id':'MUSE_'+digest({'base':'http://127.0.0.1:18610'})[:32]}}}
    rt=ui.assemble_runtime(panel,panel.home,panel.pid,policy,{'CLAUDE':'old-model'},previous=previous,
                          legacy_values={'CLAUDE':'fixture-key','base':'https://api.nghimmo.com','output':32768})
    assert connection_snapshot(rt)==previous['connections'] and not rt.pooled_endpoints

def test_gpt_confirmed_pre_send_usage_limit_only():
    def quota():raise UsageLimit('GPT USAGE_LIMIT_REVIEW')
    def unknown():raise ValueError('GPT pending')
    assert ui.gpt_ready(SimpleNamespace(check=quota)) is False
    with pytest.raises(ValueError,match='pending'):ui.gpt_ready(SimpleNamespace(check=unknown))
