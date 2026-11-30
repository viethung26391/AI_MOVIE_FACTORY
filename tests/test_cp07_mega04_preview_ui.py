"""MEGA04 CP07 preview candidates in existing output view; offline only."""
from types import SimpleNamespace
from pathlib import Path
import pytest
from app import cp07_output_collector as c
from app.cp07_unified_router import RouteError
from test_cp07_film_delivery import setup
from test_cp07_postproduction_bridge import picture

def store(tmp_path):
    return SimpleNamespace(path=tmp_path/'studio.db',project=lambda pid:{'revision':1,'language':'vi-VN'},scenes=lambda pid:[{'episode_id':'E'}])

def test_preview_candidate_and_click_verification(tmp_path,picture):
    rec,_=setup(tmp_path,picture)
    rows=c.current_preview_rows(tmp_path,'P',1,['E','E'])
    assert len(rows)==1 and rows[0]['state']=='CANDIDATE_VERIFY_ON_OPEN'
    assert c.current_preview_rows(tmp_path,'P',2,['E'])==[]
    out=c.open_current_preview(store(tmp_path),tmp_path,'P','E',1,rows[0]['sha256'])
    assert out['primary']['path']==rec['picture'] and out['approval']=='NOT_GRANTED'
    with pytest.raises(RouteError,match='REVISION_CHANGED'):
        c.open_current_preview(store(tmp_path),tmp_path,'P','E',2,rows[0]['sha256'])
    Path(rec['picture']).write_bytes(b'changed')
    assert c.current_preview_rows(tmp_path,'P',1,['E'])
    with pytest.raises(RouteError,match='ARTIFACT_HASH'):
        c.open_current_preview(store(tmp_path),tmp_path,'P','E',1,rows[0]['sha256'])

def test_existing_workspace_preview_buttons(tmp_path,picture,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication,QWidget,QListWidgetItem
    from PySide6.QtCore import Qt
    from app import r8_ui
    app=QApplication.instance() or QApplication([])
    rec,_=setup(tmp_path,picture)
    class Studio(QWidget):
        def __init__(self):
            super().__init__();self.store=store(tmp_path);self.pid='P'
        def safe(self,fn):return fn()
        def require_pid(self):return self.pid
    st=Studio();ws=r8_ui.Workspace(st,tmp_path,QWidget());ws.timer.stop()
    opened=[]
    monkeypatch.setattr(r8_ui,'QDesktopServices',SimpleNamespace(openUrl=lambda url:opened.append(url.toLocalFile())))
    ws._preview_rows={r['episode']:r for r in c.current_preview_rows(tmp_path,'P',1,['E'])}
    item=QListWidgetItem('CP07');item.setData(Qt.UserRole,'CP07:E');ws.final_list.addItem(item);ws.final_list.setCurrentRow(0)
    ws.show_final()
    assert ws.play_btn.isEnabled() and not ws.approve_film.isEnabled() and not ws.music_btn.isEnabled()
    assert ws.current_film() is None
    ws.play();assert len(opened)==1 and Path(opened[0]).resolve(strict=True)==Path(rec['picture']).resolve(strict=True)
    opened.clear();ws.folder()
    assert len(opened)==1 and Path(opened[0]).resolve(strict=True)==Path(rec['picture']).resolve(strict=True).parent
    assert 'MP4 đã xác minh' in ws.final_msg.text()
    st.close()
