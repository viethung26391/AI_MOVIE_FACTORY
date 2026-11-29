"""Windows Qt stress regression. Temporary project, no HTTP, no Muse generation."""
import os,sys,tempfile,time,traceback
from pathlib import Path
from unittest.mock import patch
from .gui_test_wait import cooperative_wait

def main():
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    os.environ.pop('HUNGPV_CANVAS_SAFE_MODE',None)
    with tempfile.TemporaryDirectory(prefix='hungpv_hf02_') as folder:
        home=Path(folder);os.environ['HUNGPV_MOVIE_HOME']=str(home)
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PIL import Image
        from . import ui,native
        from .storage import Store
        from .bridge import import_result
        from examples.create_demo_native_package import demo_plan,write_package
        ui.APP_HOME=home;app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        db=Store(home/'studio.db');pid=db.create_project('HF02','Temp',mode='AFFILIATE',target_sec=10);rid=native.export_request(db,pid,home/'req.zip');plan,docs=demo_plan(pid,rid);db.apply_proposal(pid,import_result(db,write_package(home/'result.zip',plan,docs)))
        scene=db.scenes(pid)[0];db.approve(pid,scene['id'],'A','test');masters=[s for s in native.rows(db,pid) if s['role']=='master'];assert masters
        for i,s in enumerate(masters):
            p=home/f'master{i}.png';Image.new('RGB',(1200,1600),(90+i,120,200)).save(p);db.register_media_asset(pid,s['owner_type'],s['owner_id'],p);db.approve_master(pid,native.KINDS[s['owner_type']],s['owner_id'],str(p))
        for i in range(35):
            p=home/f'other{i}.png';Image.new('RGB',(800,1000),(100,i,150)).save(p);s=masters[0];db.register_media_asset(pid,s['owner_type'],s['owner_id'],p)
        db.close();errors=[];old=sys.excepthook;sys.excepthook=lambda t,v,b:errors.append(''.join(traceback.format_exception(t,v,b)));st=None
        def no_http(*a,**kw):raise AssertionError('HTTP forbidden')
        def wait_for(fn,secs=12):
            end=time.monotonic()+secs
            while time.monotonic()<end:
                if fn():return
                cooperative_wait(40)
            assert fn(),'Timeout'
        try:
            with patch('requests.sessions.Session.request',no_http),patch.object(ui.Studio,'error',lambda self,e:errors.append(str(e))):
                st=ui.Studio(legacy_workspace=True);st.auto_timer.stop();st.progress_timer.stop();st.canvas.direct_timer.stop();st.resize(1500,900);st.show();st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);app.processEvents();cv=st.canvas
                assert cv.pid==pid and cv.sc==scene['id'];node=cv.items[masters[0]['owner_id']];cv.view.set_zoom(1);cv.view.centerOn(node)
                wait_for(lambda:all(native.get_slot(st.store,pid,s['slot_id'])['selected_asset_id'] for s in masters))
                assert cv.items[masters[0]['owner_id']] is node,'Unchanged topology should preserve Node'
                wait_for(lambda:node.pix is not None)
                assert not st.store.many('SELECT * FROM muse_jobs');assert (home/'backups'/'before_master_reuse'/(pid+'.sqlite3')).exists()
                for _ in range(15):
                    cv.refresh(True);cv.fit();cv.view.zoom_by(1.15);cv.mode.setCurrentIndex(1);app.processEvents();cv.mode.setCurrentIndex(2);app.processEvents();cv.mode.setCurrentIndex(0);st.tabs.setCurrentIndex(0);app.processEvents();st.tabs.setCurrentIndex(1);app.processEvents()
                assert cv.items and not errors,errors
                wait_for(lambda:cv.runtime.scan is None and not cv.runtime.pending)
                print('CANVAS HF02 GUI STRESS OK — Master reuse / thumbnails / repeated navigation / no Muse',flush=True)
        finally:
            if st is not None:st.close();app.processEvents()
            sys.excepthook=old
        assert not errors,errors
if __name__=='__main__':main()
