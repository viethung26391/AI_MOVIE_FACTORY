"""GUI test only. Temporary DB, fake Gateway, never submit AI/media."""
import os,tempfile,json,time
from pathlib import Path
from unittest.mock import patch

def main():
    os.environ['HUNGPV_DISABLE_AUTO_GATEWAYS']='1';os.environ['QT_QPA_PLATFORM']='offscreen'
    with tempfile.TemporaryDirectory(prefix='hf16_p3_gui_') as td:
        os.environ['HUNGPV_MOVIE_HOME']=td
        from PySide6.QtWidgets import QApplication,QSplitter,QPushButton
        from . import ui,managed_common as m
        from .storage import Store
        from .hf12_director import configure
        from .gpt_gateway_link import save
        ui.APP_HOME=Path(td);db=Store(Path(td)/'studio.db');pid=db.create_project('P3 test','Saved idea',language='en-US',target_sec=180);configure(db,pid);db.close()
        folder=Path(td)/'gpt2api_link'/pid/('a'*32);folder.mkdir(parents=True)
        save(folder.parent/'current.json',{'project_id':pid,'request_id':'R1','request_path':str(folder/'REQUEST.zip'),'state':'RESEARCH_BLOCKED','validation_error':'RESEARCH_INSUFFICIENT'})
        save(folder/'research_status.json',{'state':'RESEARCH_BLOCKED','round':2,'source_count':10,'fact_count':1,'error_count':4,'missing':['T01'],'topics':[{'id':'T01','scope':'Part 1','accepted':1,'min_facts':2,'study_count':0,'study_required':False}],'inherited_error_count':3,'new_error_count':1,'revalidated_count':0,'errors':[],'rejected':[]})
        app=QApplication.instance() or QApplication([]);app.setStyle('Fusion')
        def status(*a,**k):return {'jobs':[],'accounts':[]}
        def action(desc,name,**data):
            assert name=='monitor';time.sleep(.04);return {'state':'COMPLETED','output':json.dumps({'incomplete':data['job_id']}),'prompt':'TEST','diagnostics':{}}
        with patch.object(m,'status',status),patch.object(m,'read_descriptor',lambda:{}),patch.object(m,'action',action),patch.object(ui.Studio,'confirm',lambda *_:True):
            st=ui.Studio();st.auto_timer.stop();st.gpt_panel.timer.stop();st.gateway_control.timer.stop();st.hf12_shell.timer.stop();st.resize(1500,900);st.show();app.processEvents()
            try:
                st.hf12_shell.go(0);st.tabs.widget(0).setCurrentIndex(0);app.processEvents();st.refresh_progress()
                assert st.p3_project_readout.idea.toPlainText()=='Saved idea' and '180s' in st.p3_project_readout.summary.text()
                assert st.progress_table.isVisible() and st.p3_project_readout.isVisible() and st.p3_project_research.isVisible()
                assert 'RESEARCH_INSUFFICIENT' in st.p3_project_research.state.text()
                assert 'cũ 3, mới 1' in st.p3_project_research.counts.text() and 'Part 1: 1/2' in st.p3_project_research.topics.text()
                st.tabs.widget(0).setCurrentIndex(1);app.processEvents();st.refresh_progress();assert st.p3_gateway_readout.isVisible() and st.p3_gateway_research.isVisible()
                st.hf12_shell.go(11);app.processEvents();pane=st.hf12_shell.live_reader;st.hf12_shell.live_details.setCurrentWidget(pane);app.processEvents();pane.set_job('old');pane.set_job('new')
                end=time.monotonic()+5
                while time.monotonic()<end and 'new' not in pane.output.toPlainText():app.processEvents();pane.refresh();time.sleep(.02)
                assert 'new' in pane.output.toPlainText() and 'old' not in pane.output.toPlainText()
                assert any('PHỤC HỒI KỊCH BẢN' in b.text() for b in st.gpt_panel.findChildren(QPushButton))
                qc=st.hf12_shell.cinema_qc;qc.refresh();assert qc.shots.count()==0 and 'Chưa có video' in qc.detail.toPlainText()
                assert st.hf12_shell.flow_tabs.indexOf(qc)>=0
                print('HF16 P3.2 GUI SMOKE OK — project, inline monitor, recovery button and Cinema QC; mocked only')
            finally:st.close();app.processEvents()
if __name__=='__main__':main()
