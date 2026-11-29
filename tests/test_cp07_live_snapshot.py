"""Read-only bounded metadata projection and real receipt states."""
import json
from pathlib import Path
import pytest
from app import gpt_gateway_link as link
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint
from app.cp07_live_snapshot import snapshot
from app.ai_exchange_ledger import Ledger

def test_actual_router_and_exchange_no_payload(tmp_path):
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':TextEndpoint('CLAUDE','C1','claude-test',lambda:True,lambda *a:{'private':'DO_NOT_DISPLAY'})})
    r.run('T1','SCREENPLAY',{'secret':'HIDDEN_PROMPT'},'private',mode='CLAUDE + MUSE')
    l=Ledger(tmp_path,'P')
    x=l.begin('GEMINI','SCRIPT_DOCTOR','gemini-test',{'prompt':'HIDDEN_PROMPT','api_key':'SECRET_KEY'})
    l.transition(x['exchange_id'],'SENT_CONFIRMED')
    data=snapshot(tmp_path,['P'])
    assert len(data['jobs'])==2
    assert {x['provider'] for x in data['jobs']}=={'CLAUDE','GEMINI'}
    assert data['summary']['GEMINI']['unresolved']==1
    assert all(x['server_running']=='NOT_VERIFIED' for x in data['jobs'])
    raw=json.dumps(data)
    assert not any(x in raw for x in ('HIDDEN_PROMPT','SECRET_KEY','DO_NOT_DISPLAY'))
    assert snapshot(tmp_path,['OTHER'])['jobs']==[]

def test_claim_is_not_running_and_waiting_unassigned(tmp_path):
    r=UnifiedTextRouter(tmp_path,'P',{})
    with pytest.raises(ValueError,match='NO_READY_PROVIDER'):
        r.run('T1','SCREENPLAY',{},'JSON',mode='MUSE ONLY')
    data=snapshot(tmp_path,['P'])
    assert data['unassigned']==1 and data['summary']['MUSE']['unresolved']==0
    assert data['jobs'][0]['provider']=='UNASSIGNED'

def test_unknown_and_stale(tmp_path):
    def fail(*a):raise TimeoutError()
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':TextEndpoint('MUSE','M1','muse',lambda:True,fail)})
    with pytest.raises(TimeoutError):r.run('T1','SCREENPLAY',{},'JSON',mode='MUSE ONLY')
    p=r.root/'T1.json';before=p.read_bytes()
    data=snapshot(tmp_path,['P'],now=p.stat().st_mtime+121)
    assert data['jobs'][0]['state']=='UNKNOWN' and data['jobs'][0]['stale_claim']
    assert p.read_bytes()==before

def test_invalid_and_result_ignored(tmp_path):
    root=tmp_path/'hf16'/'P'/'unified_text_v1';root.mkdir(parents=True)
    (root/'bad.json').write_text('{',encoding='utf-8')
    link.save(root/'T1.result.json',{'secret':'NEVER_DISPLAY'})
    assert snapshot(tmp_path,['P'])['invalid_receipts']==1
    assert snapshot(tmp_path,['P'])['jobs']==[]

def test_bounded_scan(tmp_path):
    root=tmp_path/'hf16'/'P'/'unified_text_v1';root.mkdir(parents=True)
    for i in range(10):link.save(root/(str(i)+'.json'),{})
    data=snapshot(tmp_path,['P'],limit=2,scan_limit=3)
    assert data['truncated'] and data['scanned_entries']==3

def test_metadata_sanitized(tmp_path):
    r=UnifiedTextRouter(tmp_path,'P',{'GPT':TextEndpoint('GPT','G1','sk-secret-test',lambda:True,lambda *a:{})})
    r.run('T1','SCREENPLAY',{},'JSON',mode='GPT + MUSE')
    data=snapshot(tmp_path,['P'])
    assert data['jobs'][0]['model']=='—'

def test_read_only_pane_offscreen(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from app.cp07_live_ui import MultiAIPane
    app=QApplication.instance() or QApplication([])
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':TextEndpoint('MUSE','M1','muse',lambda:True,lambda *a:{})})
    r.run('T1','SCREENPLAY',{},'JSON',mode='MUSE ONLY')
    pane=MultiAIPane()
    pane.tick(tmp_path,('P',),visible=True)
    # Use the real snapshot but avoid wall-clock assumptions about worker scheduling.
    pane.poller.snapshot=snapshot(tmp_path,['P']);pane.poller.stale=False
    pane.poller.tick=lambda _:None
    pane.tick(tmp_path,('P',),visible=True)
    assert pane.table.rowCount()==1 and pane.table.item(0,1).text()=='MUSE'
    assert 'Không phải số Job live' in pane.summary.text()
    pane.close()
