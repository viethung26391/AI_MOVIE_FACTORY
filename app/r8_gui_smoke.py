"""Windows R8 smoke: temp DB, real Qt, fake Muse. Never sends HTTP."""
import os,sys,tempfile,time,traceback,json,zipfile,threading
from pathlib import Path
from unittest.mock import patch
from .gui_test_wait import cooperative_wait, wait_until

def main():
    os.environ['HUNGPV_DISABLE_AUTO_GATEWAYS']='1';os.environ.setdefault('QT_QPA_PLATFORM','offscreen');os.environ.pop('HUNGPV_CANVAS_SAFE_MODE',None)
    with tempfile.TemporaryDirectory(prefix='hungpv_r8_gui_') as td:
        home=Path(td);os.environ['HUNGPV_MOVIE_HOME']=str(home)
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PIL import Image
        from . import ui,native,r8_ui,pro_master,asset_reuse
        from .storage import Store
        from .bridge import import_result
        from examples.create_demo_r7_package import demo_r7
        from examples.create_demo_native_package import write_package
        ui.APP_HOME=home;app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        from contextlib import closing
        with closing(Store(home/'studio.db')) as db:
            pid=db.create_project('R8 Smoke','temp',language='none')
            native.export_request(db,pid,home/'req.zip',workflow='V7')
            with zipfile.ZipFile(home/'req.zip') as z:
                task=json.loads(z.read('task.json'))
            p,docs=demo_r7(task)
            db.apply_proposal(pid,import_result(db,write_package(home/'res.zip',p,docs)))
        calls=[];pool_calls=[];sessions=[];lock=threading.Lock();errors=[];old=sys.excepthook;sys.excepthook=lambda t,v,b:errors.append(''.join(traceback.format_exception(t,v,b)))
        class FakeSession:
            def __init__(self):self.close_count=0
            def close(self):self.close_count+=1
        class Fake:
            def __init__(self,*a,**kw):
                self.session=FakeSession();sessions.append(self.session)
            def health(self):return {}
            def accounts(self):
                pool_calls.append('accounts')
                return [{'id':'TEST_MUSE_01','enabled':True,'ok':True,'cookie_count':1}]
            def pool_health(self):
                pool_calls.append('pool_health')
                return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[
                    {'account_id':'TEST_MUSE_01','state':'SESSION_OK_RECORDED','busy':False,'media_health':{}}]}
            def image(self,prompt,**kw):
                with lock:calls.append(kw);jid='task_test_'+str(len(calls))
                return {'jobid':jid,'status':'completed','result':{'assets':[{'type':'image','assetId':'/v1/media/'+jid}]}}
            def download(self,url,path,kind):Image.new('RGB',(160,220),(int(url.rsplit('_',1)[-1])*30,120,160)).save(path);return str(path)
            def video(self,*a,**kw):raise AssertionError('No video submit in GUI smoke')
        def no_http(*a,**kw):raise AssertionError('HTTP disabled')
        def diagnostic():
            if st is None:return {'errors':errors,'calls':len(calls)}
            jobs=st.store.many('SELECT id,shot_id,status,provider_jobid,error FROM muse_jobs WHERE project_id=?',(pid,))
            snap=st.r8.snapshot
            return {'errors':errors,'calls':len(calls),'busy':st.r8.busy(),'jobs':jobs,
                    'pool_calls':list(pool_calls),'status':snap.get('status'),'message':snap.get('message'),
                    'pool_view':snap.get('pool_view'),'engine_errors':snap.get('errors',[])}
        def wait(fn,timeout=25):
            wait_until(fn,timeout,details=diagnostic,interval_ms=50)
        st=None
        try:
            with patch('requests.sessions.Session.request',no_http),patch.object(r8_ui,'MuseClient',Fake),patch.object(ui.Studio,'confirm',lambda *_:True),patch.object(ui.Studio,'error',lambda _,e:errors.append(str(e))),patch.object(ui.Studio,'info',lambda *_:None):
                st=ui.Studio();st.auto_timer.stop();st.progress_timer.stop();st.gpt_panel.timer.stop();st.gateway_control.timer.stop();st.resize(1500,900);st.show();app.processEvents();ws=st.r8
                assert st.tabs.count()==6 and st.pid==pid;assert ws.owners.count()==2
                shell=st.hf12_shell;assert shell.library.count()>=1;
                shell.go(8);app.processEvents();assert shell.stack.currentWidget() is shell.creative
                creative=shell.creative
                # Current Creative form defaults to 100% shot reserve, not the old 33%.
                # Exercise both explicit settings rather than assuming the old default.
                assert creative.seconds.value()==30 and creative.reserve.value()==100
                assert creative.bar.maximum()==60 and creative.bar.value()==30,creative.summary.text()
                assert '60s nguồn' in creative.summary.text(),creative.summary.text()
                creative.reserve.setValue(33);app.processEvents()
                assert creative.bar.maximum()==40 and creative.bar.value()==30,creative.summary.text()
                assert '40s nguồn' in creative.summary.text(),creative.summary.text()
                creative.reserve.setValue(100);app.processEvents()
                assert creative.bar.maximum()==60,creative.summary.text()
                # UFS uses its own AI-selected source coverage, not legacy reserve.
                assert creative.skill_first.recipe.count()==5
                assert creative.skill_first.recipe.findData('GENERAL_FILM')>=0
                creative.skill_first.recipe.setCurrentIndex(creative.skill_first.recipe.findData('GENERAL_FILM'));app.processEvents()
                assert not creative.reserve.isEnabled()
                assert 'AI quyết định nguồn' in creative.summary.text()
                assert creative.bar.maximum()==1 and creative.bar.value()==0
                creative.skill_first.recipe.setCurrentIndex(0);app.processEvents()
                assert creative.reserve.isEnabled() and creative.bar.maximum()==60
                shell.go(7);app.processEvents()
                # The stack contains the QScrollArea, not its embedded Editor.
                assert shell.stack.currentWidget() is shell.editor_scroll
                assert shell.editor_scroll.widget() is shell.editor
                assert shell.editor.isVisible() and shell.editor.timeline.isVisible()
                assert not shell.editor.plan.isVisible()
                shell.go(10);app.processEvents();assert shell.stack.currentIndex()==4
                shell.go(11);app.processEvents();assert shell.stack.currentIndex()==5
                # Exercise both scope choices through the existing refresh path.
                assert shell.unified_scope is not None
                initial_scope=shell.unified_scope
                initial_choice=shell.live_scope.currentIndex()
                assert shell.live_scope.count()>=2
                shell.live_scope.setCurrentIndex(1 if initial_choice==0 else 0)
                shell.refresh();app.processEvents()
                # With a single project both choices legitimately yield the same IDs.
                assert shell.unified_scope is not None and shell.unified_scope[0]==initial_scope[0]
                shell.live_scope.setCurrentIndex(initial_choice);shell.refresh();app.processEvents()
                assert not errors,errors
                st.muse_token.setText('TEST');st.muse_browser_confirm.setChecked(True)
                st.tabs.setCurrentIndex(1);app.processEvents();ws.create_master.click();wait(lambda:not ws.busy())
                assert not errors,errors
                # HF14 generates two anchors and four sheets in one run, before approval.
                slots=native.rows(st.store,pid)
                roots=[s for s in slots if asset_reuse.is_master(s)]
                sheets=[s for s in slots if pro_master.is_sheet(s)]
                assert len(roots)==2 and len(sheets)==4,diagnostic()
                assert len(calls)==6,diagnostic()
                assert 'accounts' in pool_calls and 'pool_health' in pool_calls,diagnostic()
                assert ws.snapshot.get('pool_view',{}).get('eligible',{}).get('image')==1,diagnostic()
                jobs=st.store.jobs(pid)
                assert len(jobs)==6 and all(j['status'].upper()=='DOWNLOADED' for j in jobs),diagnostic()
                assert {j['shot_id'] for j in jobs}=={s['slot_id'] for s in roots+sheets},diagnostic()
                assert all(not s['selected_asset_id'] for s in roots+sheets),diagnostic()
                for sheet in sheets:
                    parent,anchor=pro_master.draft_anchor(st.store,pid,sheet)
                    candidates=pro_master.candidates(st.store,pid,sheet)
                    assert len(candidates)==1 and not parent['selected_asset_id'],diagnostic()
                    attempt=st.store.one('SELECT inputs FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,sheet['slot_id'],candidates[0]['asset_id']))
                    assert json.loads(attempt['inputs'])[parent['slot_id']]==anchor['asset_id'],diagnostic()
                # Repeating create before approval must not resubmit existing drafts.
                ws.create_master.click();wait(lambda:not ws.busy());assert len(calls)==6 and not errors,diagnostic()
                # Exercise individual anchor and both sheet approvals for one owner.
                ws.owners.setCurrentRow(0);ws.show_owner();app.processEvents()
                typ,oid=ws.selected_owner();assert ws.approve_master.isEnabled() and not ws.candidates.currentData()[2],diagnostic()
                ws.approve_master.click();wait(lambda:not ws.busy());assert not errors,diagnostic()
                assert asset_reuse.owner(st.store,pid,typ,oid)['status']=='APPROVED',diagnostic()
                for _ in range(2):
                    ws.show_owner();app.processEvents()
                    assert ws.approve_master.isEnabled() and ws.candidates.currentData()[2],diagnostic()
                    ws.approve_master.click();wait(lambda:not ws.busy());assert not errors,diagnostic()
                locked={s['slot_id']:s['selected_asset_id'] for s in native.rows(st.store,pid) if s['selected_asset_id'] and s['owner_id']==oid and s['owner_type']==typ}
                assert len(locked)==3,diagnostic()
                # Batch approval must finish the remaining owner without changing locks.
                assert ws.approve_all.isEnabled();ws.approve_all.click();wait(lambda:not ws.busy())
                assert not errors and pro_master.all_ready(st.store,pid),diagnostic()
                assert all(o['status']=='APPROVED' for o in st.store.characters(pid)+st.store.environments(pid)),diagnostic()
                assert all(native.get_slot(st.store,pid,sid)['selected_asset_id']==aid for sid,aid in locked.items()),diagnostic()
                assert len(calls)==6,diagnostic()
                ws.create_master.click();wait(lambda:not ws.busy());assert len(calls)==6 and not errors,diagnostic()
                st.tabs.setCurrentIndex(2);app.processEvents();shell.flow.refresh();assert shell.flow.tree.topLevelItemCount()>=8;shell.flow_tabs.setCurrentWidget(st.canvas);app.processEvents();cv=st.canvas;assert cv.simple_mode and not cv.primary_btn.isVisible() and not cv.approve_btn.isVisible();assert cv.items
                node=next(iter(cv.items.values()));cv.view.set_zoom(1);cv.view.centerOn(node);app.processEvents();point=cv.view.mapFromScene(node.mapToScene(node.boundingRect().center()))
                for _ in range(20):QTest.mouseClick(cv.view.viewport(),Qt.LeftButton,Qt.NoModifier,point);cooperative_wait(5)
                assert len(calls)==6 and not errors,errors
                # The worker owns its client and must close the session even
                # when a repeated Create has no missing resources.
                assert len(sessions)==3 and all(x.close_count==1 for x in sessions),[x.close_count for x in sessions]
                print('R8 HF14 GUI SMOKE OK — six tabs, 2 anchors + 4 draft sheets in one run, individual/batch approval, exact references, no duplicate jobs, Production Flow and passive Canvas; fake Muse, temporary data only',flush=True)
        finally:
            if st:
                if st.r8.busy():st.r8.pause();wait(lambda:not st.r8.busy())
                st.close();app.processEvents()
            sys.excepthook=old
        assert not errors,errors
if __name__=='__main__':main()
