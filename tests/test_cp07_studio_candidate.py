"""Studio candidate uses actual native export/checkpoint/compiler, fake I/O."""
import json
import pytest
from app.storage import Store
from app import gpt_gateway_link as link,hf16_research as research
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_studio_candidate import execute,ensure_fresh,assert_legacy_allowed,owner_path,current_path
from app.cp07_production_policy import normalize
from app.hf16_ai_router import MuseText
from app.cp07_unified_router import RouteError
from examples.create_demo_r7_package import demo_r7
from test_hf16_research import plan
from pathlib import Path

class Muse:
    def __init__(self,home,pid,fail=False):self.home=home;self.pid=pid;self.calls=[];self.job=None;self.fail=fail
    def _request(self,method,path,**kw):
        if path.endswith('/capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
        if method=='POST':
            self.job=kw['json'];self.calls.append(path)
            if self.fail:raise TimeoutError()
            return {}
        assert self.job
        if len(self.calls)==1:result=plan(False)
        else:
            import zipfile
            owner=link.load(owner_path(self.home,self.pid))
            req=self.home/'hf16'/self.pid/'prepared_screenplay_pilot'/owner['request_id']/'REQUEST.zip'
            with zipfile.ZipFile(req) as z:task=json.loads(z.read('task.json'))
            data,docs=demo_r7(task);docs=dict(docs);docs['result.json']=data
            result={'files':{n:json.loads(v) if n.endswith('.json') and isinstance(v,str) else v for n,v in docs.items()}}
        raw=json.dumps(result);return {'id':self.job['id'],'prompt_sha256':self.job['prompt_sha256'],'state':'COMPLETED','text':raw,'output_sha256':link.sha(raw.encode())}

def runtime(home,pid,muse,cid='M1'):
    t=MuseText(muse,home,pid,home/'hf16'/pid/'runtime_studio'/'muse')
    return RuntimeEndpoints(home,pid,normalize('MUSE ONLY',creativity='FAST'),{'MUSE':{'connection_id':cid,'transport':t,'ready':lambda:True}})

def test_new_project_actual_export_and_checkpoint(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Fiction','A fictional magic watch.',language='en-US')
        m=Muse(tmp_path,pid);r=runtime(tmp_path,pid,m)
        out=execute(db,pid,r)
        assert out['state']=='DRAFT_READY',out
        assert out['creative_provider']=='MUSE' and len(m.calls)==2
        assert link.load(current_path(tmp_path,pid))==out
        assert db.one('SELECT path FROM package_requests WHERE request_id=?',(out['request_id'],))['path']==out['request_path']
        assert execute(db,pid,r,resume=True)==out and len(m.calls)==2
        assert not db.proposals(pid)
        with pytest.raises(RouteError,match='OWNS_PROJECT'):assert_legacy_allowed(tmp_path,pid)
        with pytest.raises(RouteError,match='EXISTING_REQUEST'):ensure_fresh(db,pid)
    finally:db.close()

def test_unknown_stays_same_request(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Fiction','A fictional magic watch.',language='en-US')
        m=Muse(tmp_path,pid,True);r=runtime(tmp_path,pid,m)
        with pytest.raises(TimeoutError):execute(db,pid,r)
        original=link.load(current_path(tmp_path,pid));assert original['state']=='CP07_PENDING'
        with pytest.raises(RouteError,match='NO_RESEND'):execute(db,pid,r,resume=True)
        with pytest.raises(RouteError,match='CONNECTION_OR_POLICY_CHANGED'):execute(db,pid,runtime(tmp_path,pid,m,'M2'),resume=True)
        assert link.load(current_path(tmp_path,pid))==original and len(m.calls)==1
    finally:db.close()

def test_existing_request_refused_without_send(tmp_path):
    from app.native import export_request
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Old','Existing film.')
        export_request(db,pid,tmp_path/'old.zip',workflow='V7',skill_v8=True)
        m=Muse(tmp_path,pid)
        with pytest.raises(RouteError,match='EXISTING_REQUEST'):execute(db,pid,runtime(tmp_path,pid,m))
        assert not m.calls and not owner_path(tmp_path,pid).exists()
    finally:db.close()


def test_studio_initial_dialogue_policy_revision_is_fresh(tmp_path):
    from app.dialogue_r7 import set_policy
    from app.hf12_director import configure
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New Studio','A fictional magic watch.',target_sec=30)
        set_policy(db,pid,'auto',allow_exception=True)
        configure(db,pid,100/3)
        assert db.project(pid)['revision']==1
        ensure_fresh(db,pid)
        assert db.project(pid)['revision']==1
        assert not owner_path(tmp_path,pid).exists()
        # Actual candidate execute also checks the same gate before exporting.
        m=Muse(tmp_path,pid,True)
        with pytest.raises(TimeoutError):execute(db,pid,runtime(tmp_path,pid,m))
        rec=link.load(current_path(tmp_path,pid))
        assert rec['base_revision']==1 and rec['state']=='CP07_PENDING' and len(m.calls)==1
    finally:db.close()


def test_revision_one_from_other_history_not_fresh(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Old','Existing film.')
        db.add_character(pid,'Existing master','Description')
        assert db.project(pid)['revision']==1
        with pytest.raises(RouteError,match='NEW_PROJECT_ONLY'):ensure_fresh(db,pid)
    finally:db.close()


def test_second_dialogue_edit_not_initial_revision(tmp_path):
    from app.dialogue_r7 import set_policy
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New','Film.')
        set_policy(db,pid,'auto')
        set_policy(db,pid,'normal')
        with pytest.raises(RouteError,match='NEW_PROJECT_ONLY'):ensure_fresh(db,pid)
    finally:db.close()


def test_initial_qc_configuration_is_not_execution_history(tmp_path):
    from app.dialogue_r7 import set_policy
    from app.hf16_fix01j import configure
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New','Film.')
        set_policy(db,pid,'auto')
        configure(tmp_path,pid,{'enabled':True})
        ensure_fresh(db,pid)
        p=tmp_path/'fix01j'/pid/'old_receipt.json'
        p.write_text('{}')
        with pytest.raises(RouteError,match='EXISTING_HISTORY'):ensure_fresh(db,pid)
    finally:db.close()


def test_revision_one_with_unrelated_event_not_fresh(tmp_path):
    from app.dialogue_r7 import set_policy
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New','Film.')
        set_policy(db,pid,'auto')
        with db.transaction():db._event(pid,'OLD_EXECUTION','history')
        with pytest.raises(RouteError,match='NEW_PROJECT_ONLY'):ensure_fresh(db,pid)
    finally:db.close()
