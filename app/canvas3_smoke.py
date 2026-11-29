"""Qt passive Node and right inspector regression on temporary DB; mocked generation, no HTTP or Muse credits."""
import os,sys,tempfile,traceback
from pathlib import Path
from unittest.mock import patch
from .gui_test_wait import cooperative_wait, wait_until

def main():
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    with tempfile.TemporaryDirectory(prefix='hungpv_canvas3_') as folder:
        home=Path(folder);os.environ['HUNGPV_MOVIE_HOME']=str(home)
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from . import ui,native
        from .storage import Store
        from .bridge import import_result
        from examples.create_demo_native_package import demo_plan,write_package
        ui.APP_HOME=home;app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        db=Store(home/'studio.db');pid=db.create_project('Canvas 3 test','Temporary data',mode='AFFILIATE',target_sec=10);rid=native.export_request(db,pid,home/'req.zip');plan,docs=demo_plan(pid,rid);db.apply_proposal(pid,import_result(db,write_package(home/'result.zip',plan,docs)));scene=db.scenes(pid)[0];db.approve(pid,scene['id'],'A','Test only');cid=db.characters(pid)[0]['id'];db.close()
        errors=[];calls=[];old=sys.excepthook;sys.excepthook=lambda t,v,b:errors.append(''.join(traceback.format_exception(t,v,b)))
        def no_http(*args,**kw):raise AssertionError('HTTP disabled')
        def fake_submit(self,p,s,spec,refs):
            calls.append((p,s['slot_id']));job=self.store.save_job(p,s['slot_id'],'AUTO_POOL','image')
            import json
            with self.store.transaction():self.store.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(job,p,s['slot_id'],json.dumps({k:a['asset_id'] for k,a in refs.items()}),''))
            self.store.update_job(job,'UNKNOWN')
        st=None
        try:
            with patch('requests.sessions.Session.request',no_http),patch.object(ui.Studio,'native_submit',fake_submit),patch.object(ui.Studio,'confirm',lambda *_:True),patch.object(ui.Studio,'info',lambda *_:None),patch.object(ui.Studio,'error',lambda _,msg:errors.append(str(msg))):
                st=ui.Studio(legacy_workspace=True);st.auto_timer.stop();st.canvas_timer.stop();st.progress_timer.stop();st.canvas.direct_timer.stop();st.resize(1500,900);st.show();st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);app.processEvents();cv=st.canvas
                assert cv.pid==pid and cv.sc==scene['id'];assert cv.scene_pick.count()==3
                st.muse_token.setText('TEST_ONLY');st.muse_browser_confirm.setChecked(True)
                node=cv.items[cid];expected=node.data['action'];assert expected['code']=='image';cv.view.set_zoom(1);cv.view.centerOn(node);app.processEvents()
                point=cv.view.mapFromScene(node.mapToScene(node.boundingRect().center()));assert cv.view.viewport().rect().contains(point)
                QTest.mouseClick(cv.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                cooperative_wait(100)
                assert cv.selected and cv.selected['id']==cid
                assert not calls and not st.store.many('SELECT * FROM muse_jobs')
                for _ in range(30):
                    QTest.mouseClick(cv.view.viewport(),Qt.LeftButton,Qt.NoModifier,point);cooperative_wait(5)
                # QTest.mouseDClick may leave a synthetic press outstanding on
                # Windows/offscreen. Complete the actual press/release sequence.
                QTest.mouseDClick(cv.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                QTest.mouseRelease(cv.view.viewport(),Qt.LeftButton,Qt.NoModifier,point)
                def diagnostic():
                    from .canvas_direct import Plan
                    planned=Plan(st.store,pid)
                    return {'calls':calls,'errors':errors,'mouse_buttons':str(QApplication.mouseButtons()),
                            'safe':cv.safe_to_update(),'pending':cv._refresh_pending,
                            'selection_pending':cv.selection_timer.isActive(),
                            'node_action':cv.items[cid].data['action'],
                            'db_action':planned.for_node('character',cid,planned.scope(cv.ep,cv.sc,cv.sh)[2]),
                            'jobs':st.store.many('SELECT id,shot_id,status FROM muse_jobs WHERE project_id=?',(pid,))}
                wait_until(lambda:cv.safe_to_update() and not cv.selection_timer.isActive(),details=diagnostic)
                assert cv.items[cid] is node and cv.selected['id']==cid and not calls
                cv.primary_btn.click()
                assert calls==[(pid,expected['target'])],calls
                job=st.store.one('SELECT id,status FROM muse_jobs WHERE project_id=? AND shot_id=?',(pid,expected['target']))
                assert job and job['status']=='UNKNOWN',diagnostic()
                def shows_job(status):
                    a=cv.items[cid].data['action'];b=(cv.selected or {}).get('action',{})
                    return all((x.get('code'),x.get('target'),x.get('job_status'))==('job',job['id'],status) for x in (a,b))
                wait_until(lambda:shows_job('unknown') and not cv._refresh_pending,details=diagnostic)
                assert cv.items[cid] is node and not errors,diagnostic()
                # A normal refresh while busy must not be lost. No production
                # timer or explicit refresh is allowed to hide this regression.
                cv.action_busy=True
                try:
                    st.store.update_job(job['id'],'running',provider_jobid='test_only')
                    cv.refresh()
                    assert cv._refresh_pending,diagnostic()
                    assert shows_job('unknown'),diagnostic()
                finally:cv.action_busy=False
                wait_until(lambda:shows_job('running'),details=diagnostic)
                assert cv.items[cid] is node and cv.selected['id']==cid and len(calls)==1 and not errors,diagnostic()
                cv.fit();before=cv.view.transform().m11();cv.view.zoom_by(1.15);assert cv.view.transform().m11()>=before
                cv.mode.setCurrentIndex(1);assert cv.list.count()==1;cv.mode.setCurrentIndex(0)
                cv.auto_scope=(pid,cv.ep,cv.sc,cv.sh);cv.auto_left=2;cv.stop_auto();cv.auto_tick();assert len(calls)==1 and cv.auto_scope is None
                print('CANVAS HF04 INSPECTOR GUI SMOKE OK — passive clicks, inspector-only mocked submit, no Muse calls',flush=True)
        finally:
            if st is not None:st.close();app.processEvents()
            sys.excepthook=old
        assert not errors,errors
if __name__=='__main__':main()
