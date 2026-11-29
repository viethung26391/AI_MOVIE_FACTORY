"""Offline layout test: fixed header/menu, Lab controls within visible viewport."""
import os,tempfile
from pathlib import Path
from unittest.mock import patch

def main():
    os.environ['HUNGPV_DISABLE_AUTO_GATEWAYS']='1';os.environ['QT_QPA_PLATFORM']='offscreen'
    with tempfile.TemporaryDirectory(prefix='hf16_fix01d_gui_') as td:
        os.environ['HUNGPV_MOVIE_HOME']=td
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QPoint
        from . import ui,managed_common as m
        from .storage import Store
        from .hf12_director import configure
        ui.APP_HOME=Path(td);db=Store(Path(td)/'studio.db');pid=db.create_project('FIX01D test','Idea',language='vi-VN',target_sec=60);configure(db,pid);db.close()
        app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        with patch.object(m,'status',lambda *a,**k:{'jobs':[],'accounts':[]}),patch.object(m,'read_descriptor',lambda:{}):
            st=ui.Studio();st.auto_timer.stop();st.skill_timer.stop();st.gpt_panel.timer.stop();st.gateway_control.timer.stop();st.hf12_shell.timer.stop();st.show()
            try:
                shell=st.hf12_shell;st.project_selector.setCurrentIndex(st.project_selector.findData(pid));app.processEvents()
                assert st.workspace_scroll is None and len(shell.buttons)==10
                assert shell.live_details.indexOf(shell.pool_pane)>=0
                expected_pool_headers=('Account ID','Trạng thái','Chờ (s)','Lỗi Proxy','Đang dùng','Image','Video')
                pool_table=shell.pool_pane.table
                assert pool_table.columnCount()==len(expected_pool_headers),('Account Pool columns',pool_table.columnCount(),len(expected_pool_headers))
                actual_pool_headers=tuple(pool_table.horizontalHeaderItem(i).text() for i in range(pool_table.columnCount()))
                assert actual_pool_headers==expected_pool_headers,('Account Pool headers',actual_pool_headers,expected_pool_headers)
                assert st.r8.legacy_media_btn.text()=='XỬ LÝ MEDIA JOB LỖI'
                assert st.r8.manage_muse_btn.text()=='QUẢN LÝ MUSE'
                for w,h in [(1280,800),(1600,900)]:
                    st.resize(w,h);app.processEvents()
                    for button,t in shell.buttons:
                        shell.go(t);app.processEvents();assert button.isChecked() and button.isVisible(),t
                        for node in (shell.mode_button,shell.buttons[0][0],shell.buttons[-1][0]):
                            origin=node.mapTo(st,QPoint(0,0));assert origin.y()>=0 and origin.y()+node.height()<=st.height(),(t,node.text(),origin.y())
                    # Locate production using its actual navigation mapping rather than assuming a tab index.
                    for nav,t in shell.buttons:
                        if 'Sản xuất phim' in nav.text():shell.go(t);break
                    app.processEvents()
                    for control in (st.r8.scene_run,st.r8.shot_run):
                        p=control.mapTo(st,QPoint(0,0));assert control.isVisible() and p.y()>=0 and p.y()+control.height()<=st.height(),control.text()
                    shell.go(12);app.processEvents();lab=shell.lab
                    for control in lab.controls:
                        p=control.mapTo(st,QPoint(0,0));assert control.isVisible() and p.y()>=0 and p.y()+control.height()<=st.height(),control.text()
                    assert lab.controls[-1].mapTo(st,QPoint(0,0)).y()<lab.result.mapTo(st,QPoint(0,0)).y()
                    # changing hidden legacy tab while direction test running must not steal Lab.
                    with patch.object(st.r8,'busy',return_value=True):shell.tab_changed(2)
                    assert shell.stack.currentIndex()==6
                print('FIX01D GUI GEOMETRY PASS — 10 nav items and 8 Lab controls at two sizes; no AI call.')
            finally:st.close();app.processEvents()
if __name__=='__main__':main()
