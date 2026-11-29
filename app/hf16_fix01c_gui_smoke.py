"""Offline temporary GUI; no provider submission."""
import os,tempfile
from pathlib import Path
from unittest.mock import patch

def main():
    os.environ['HUNGPV_DISABLE_AUTO_GATEWAYS']='1';os.environ['QT_QPA_PLATFORM']='offscreen'
    with tempfile.TemporaryDirectory(prefix='hf16_fix01c_gui_') as td:
        os.environ['HUNGPV_MOVIE_HOME']=td
        from PySide6.QtWidgets import QApplication,QInputDialog
        from . import ui,managed_common as m
        from .storage import Store
        from .hf12_director import configure
        from .hf16_ai_router import policy
        ui.APP_HOME=Path(td);db=Store(Path(td)/'studio.db');pid=db.create_project('FIX01C test','Idea',language='vi-VN',target_sec=60);configure(db,pid);db.close()
        app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        with patch.object(m,'status',lambda *a,**k:{'jobs':[],'accounts':[]}),patch.object(m,'read_descriptor',lambda:{}):
            st=ui.Studio();st.auto_timer.stop();st.skill_timer.stop();st.gpt_panel.timer.stop();st.gateway_control.timer.stop();st.hf12_shell.timer.stop();st.resize(1280,800);st.show();app.processEvents()
            try:
                st.project_selector.setCurrentIndex(st.project_selector.findData(pid));shell=st.hf12_shell;shell.refresh();assert len(shell.buttons)==10
                with patch.object(QInputDialog,'getItem',return_value=('MUSE ONLY',True)):shell.choose_ai()
                assert policy(Path(td),pid)=='MUSE ONLY' and 'MUSE ONLY' in shell.mode_button.text()
                for b,t in shell.buttons:
                    shell.go(t);app.processEvents();assert b.isChecked(),t
                shell.go(12);assert shell.lab.isVisible();assert 'Chưa kiểm thử' in shell.lab.result.toPlainText()
                shell.go(11);assert shell.live_details.indexOf(shell.muse_receipts)>=0
                assert any(v in st.windowTitle() for v in ('FIX01C','FIX01D','FIX01E','FIX01F','FIX01G','FIX01H','FIX01I','FIX01J','FIX01K','FIX01L'))
                print('FIX01C GUI SMOKE PASS: 10 navigation items, project policy, Cinema Lab, Muse receipt tab. No AI call.')
            finally:st.close();app.processEvents()
if __name__=='__main__':main()
