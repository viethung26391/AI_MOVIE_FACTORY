"""Real Qt startup test, isolated from production data and HTTP requests."""
import os, sys, tempfile, traceback
from pathlib import Path
from unittest.mock import patch

def main():
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    with tempfile.TemporaryDirectory(prefix='hungpv_startup_test_') as folder:
        home=Path(folder)
        os.environ['HUNGPV_MOVIE_HOME']=str(home)
        from PySide6.QtWidgets import QApplication,QScrollArea
        from . import ui
        from .storage import Store
        ui.APP_HOME=home
        app=QApplication.instance() or QApplication([])
        app.setStyle('Fusion')
        issues=[]
        previous_hook=sys.excepthook
        sys.excepthook=lambda typ,val,tb:issues.append(''.join(traceback.format_exception(typ,val,tb)))
        def no_network(*args,**kwargs):raise AssertionError('HTTP disabled in startup smoke test')
        def fail_message(self,msg):issues.append(str(msg))
        def run_window(pid=None):
            st=None
            try:
                st=ui.Studio(legacy_workspace=True);st.auto_timer.stop();st.progress_timer.stop();st.canvas_timer.stop()
                st.resize(1340,850);st.show();app.processEvents()
                assert st.tabs.count()==4 and len(st.legacy_pages)==10
                page=st.legacy_pages[9];assert isinstance(page,QScrollArea)
                content=page.widget();assert content is not None
                assert content.layout().indexOf(st.theme_button)>=0
                assert st.theme_button.parentWidget() is content
                assert st.property('studioTheme')=='dark'
                st.open_legacy(9);app.processEvents();assert st.theme_button.isVisible()
                st.theme_button.click();app.processEvents();assert st.property('studioTheme')=='light'
                st.theme_button.click();app.processEvents();assert st.property('studioTheme')=='dark'
                for i in range(10):st.open_legacy(i);app.processEvents()
                st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);app.processEvents()
                for i in (1,2,0):st.canvas.mode.setCurrentIndex(i);app.processEvents()
                if pid:
                    assert st.pid==pid
                    assert any(n.data['kind']=='shot' for n in st.canvas.items.values())
                assert not issues,'\n'.join(issues)
            finally:
                if st is not None:st.close();app.processEvents()
            assert not issues,'\n'.join(issues)
        try:
            with patch.object(ui.Studio,'error',fail_message),patch('requests.sessions.Session.request',no_network):
                run_window()
                print('PASS: empty database / 4 tabs / settings / theme / navigation',flush=True)
                db=Store(home/'studio.db')
                try:
                    pid=db.create_project('Startup smoke test','Temporary data')
                    cid=db.add_character(pid,'Character','Sample')
                    eid=db.add_environment(pid,'Environment','Sample')
                    sid=db.add_scene(pid,'S01E01','Scene 1','Sample',10,[cid],eid)
                    db.add_shot(pid,sid,'Sample prompt',10,[cid],eid)
                finally:db.close()
                run_window(pid)
                print('PASS: existing project / Canvas / Storyboard / Library / theme',flush=True)
                print('STARTUP GUI SMOKE OK (temporary data only)',flush=True)
        finally:sys.excepthook=previous_hook

if __name__=='__main__':main()
