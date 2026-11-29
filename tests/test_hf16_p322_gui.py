"""Offline GUI test using a real imported proposal in temporary storage."""
import os
from pathlib import Path
import pytest
from test_r8_engine import make
from app import hf16_screenplay_review as review

def test_screenplay_gui(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen');monkeypatch.setenv('HUNGPV_DISABLE_AUTO_GATEWAYS','1')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from app.hf14_ui import Screenplay
    db,pid=make(tmp_path)
    class St:
        store=db;workers=[]
        def r8_busy(self):return False
        def safe(self,*a):raise AssertionError('No action in read-only test')
    st=St();st.pid=pid
    app=QApplication.instance() or QApplication([]);w=Screenplay(st);w.resize(1200,720);w.show();w.refresh();app.processEvents()
    try:
        assert w.current[2]=='APPLIED' and w.tree.topLevelItemCount()>0 and w.doc.toPlainText()
        sh=w.tree.topLevelItem(0).child(0);assert sh is not None;w.tree.setCurrentItem(sh);app.processEvents();assert 'Hành động' in w.detail.toPlainText() or 'Camera' in w.detail.toPlainText()
        assert w.snapshot['identity']['current_revision']==db.project(pid)['revision']
        assert w.approve.isEnabled()
    finally:w.close();db.close()
