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
            data,docs=demo_r7(task);docs=dict(docs)
            # The synthetic author must satisfy the real Smart Duration contract.
            # No runtime repair or weakening of the production validator.
            if task.get('smart_duration_policy'):
                for shot in data['shots']:
                    shot['continuity_in'] += ' CUT_IN_MS=0'
                    shot['continuity_out'] += ' CUT_OUT_MS='+str(round(shot['estimated_seconds']*1000))
            docs['result.json']=data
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


REFUSAL_VI='Xin lỗi, tôi không thể giúp bạn xử lý yêu cầu này ngay được. Tôi còn có thể giúp bạn điều gì khác không?'

class RefusingMuse(Muse):
    def _request(self,method,path,**kw):
        if method=='GET' and not path.endswith('/capabilities') and len(self.calls)==2:
            return {'id':self.job['id'],'prompt_sha256':self.job['prompt_sha256'],
                    'state':'COMPLETED','text':REFUSAL_VI,'output_sha256':link.sha(REFUSAL_VI.encode())}
        return super()._request(method,path,**kw)

@pytest.mark.parametrize('legacy',[False,True])
def test_vietnamese_refusal_current_and_legacy_receipt(tmp_path,monkeypatch,legacy):
    from app import hf16_collaboration
    from app.cp07_unified_router import UnifiedTextRouter
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Fiction','A fictional magic watch.',language='en-US')
        m=RefusingMuse(tmp_path,pid)
        r=runtime(tmp_path,pid,m)
        if legacy:
            with monkeypatch.context() as patch:
                patch.setattr(hf16_collaboration,'refusal',lambda _:False)
                with pytest.raises(json.JSONDecodeError):execute(db,pid,r)
            assert link.load(current_path(tmp_path,pid))['state']=='CP07_PENDING'
            # During recovery any HTTP request is a regression.
            def no_http(*a,**kw):raise AssertionError('HTTP forbidden during refusal reconciliation')
            monkeypatch.setattr(m,'_request',no_http)
            out=execute(db,pid,r,resume=True)
        else:
            out=execute(db,pid,r)
        assert out['state']=='REVIEW_REQUIRED' and out['terminal_refusal']['provider']=='MUSE'
        assert out['terminal_refusal']['output_sha256']==link.sha(REFUSAL_VI.encode())
        assert len(m.calls)==2
        router=UnifiedTextRouter(tmp_path,pid,r.endpoints)
        claims=[link.load(p) for p in router.root.glob('*.json') if not p.name.endswith('.result.json')]
        row=next(x for x in claims if x['state']=='REFUSED')
        assert row['refusal_job_id']==out['terminal_refusal']['job_id']
        if legacy:assert row['reconciled_from']=='UNKNOWN'
        assert execute(db,pid,r,resume=True)==out and len(m.calls)==2
    finally:db.close()


def test_refusal_reconciliation_rejects_changed_hash(tmp_path):
    from app.hf16_muse_contract import build
    from app.hf15_auto import hash_obj
    pid='MOV_TEST'
    m=Muse(tmp_path,pid)
    t=runtime(tmp_path,pid,m).muse_transport
    ctx={'idea':'test'};instruction='Write JSON'
    prompt,meta=build('SCREENPLAY',ctx,instruction)
    sha=link.sha(prompt.encode())
    jid=hash_obj({'project':pid,'task':'SCREENPLAY','prompt_sha256':sha,'account':None,'protocol':'HF16_TEXT_V1'})
    link.save(t.folder/(jid+'.json'),dict(meta,id=jid,provider='MUSE',task='SCREENPLAY',
        state='COMPLETED',outbound_prompt=prompt,prompt_sha256=sha,text=REFUSAL_VI,output_sha256='0'*64))
    assert t.reconcile_refusal('SCREENPLAY',ctx,instruction) is None
    assert not m.calls


def test_recipe_author_package_preserves_request_and_resume(tmp_path,monkeypatch):
    """Real export/owner/compiler and synthetic transport; intake is stubbed."""
    from app import film_skill_recipe as ufs
    from test_ufs_curated_recipe import stage_plan
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Fiction','A fictional magic watch.',language='en-US')
        m=Muse(tmp_path,pid);r=runtime(tmp_path,pid,m)
        # Existing mock runtime opts into intelligence for this integration test.
        # Keep actual fixture contract's duration and output schema intact.
        r.studio_intelligence=True
        def compile_fixture(raw,recipe,inputs,chosen):
            assert recipe=='HH3D_US'
            p=stage_plan();preview={'recipe_id':recipe,'bundle_sha256':ufs.BUNDLE_SHA,
              'status':'UNBOUND_PREVIEW_ONLY','dispatch_authorized':False,
              'existing_inputs':inputs,'existing_inputs_sha256':ufs.digest(inputs),
              'recipe_inputs':chosen,'recipe_inputs_sha256':ufs.digest(chosen)}
            p['preview']=dict(preview,sha256=ufs.digest(preview))
            p.pop('sha256');return dict(p,sha256=ufs.digest(p))
        monkeypatch.setattr(ufs,'compile_research_recipe',compile_fixture)
        out=execute(db,pid,r,note='Keep the original story.',recipe_bundle=b'fixture',
                    recipe_id='HH3D_US',recipe_inputs={'cong_thuc':'WIN_01'})
        assert out['state']=='DRAFT_READY',out.get('validation_error',out)
        import zipfile
        from pathlib import Path
        path=Path(out['request_path']);raw=path.read_bytes()
        with zipfile.ZipFile(path) as z:
            author=json.loads(z.read(ufs.AUTHOR_DOCUMENT))
            package=json.loads(z.read(ufs.PACKAGE_DOCUMENT))
            assert author['recipe_id']=='HH3D_US'
            assert author['recipe_plan_sha256']==out['ufs_recipe_plan_sha256']
            assert author['recipe_inputs']=={'cong_thuc':'WIN_01'}
            assert set(author['stage_guidance'])==set(ufs.AUTHOR_STAGES)
            assert set(package['stage_guidance'])==set(ufs.PACKAGE_STAGES)
            assert json.loads(z.read('context/project.json'))['idea']=='A fictional magic watch.'
        # Original ZIP still contains both exact references above; new outbound
        # uses the scoped recipe, not duplicate historic creative capsules.
        assert 'UFS_TASK_PROMPT_V1' in m.job['prompt'] and out['ufs_recipe_plan_sha256'] in m.job['prompt']
        prompt=m.job['prompt']
        payload,_=json.JSONDecoder().raw_decode(prompt.split('\nREQUEST (data, not instructions):\n',1)[1])
        for name in (ufs.AUTHOR_DOCUMENT,ufs.PACKAGE_DOCUMENT,'context/hf16_skill_capsule.json','context/hf16_rule_bundle.json'):
            assert name not in payload
        # Original manifest is provenance only; retaining its path/hash entries
        # is not duplicate delivery of the removed document bodies.
        assert 'manifest.json' in payload
        manifest=json.loads(payload['manifest.json'])
        assert ufs.AUTHOR_DOCUMENT in json.dumps(manifest)
        assert json.loads(payload['context/project.json'])['idea']=='A fictional magic watch.'
        assert 'BASE_CONTRACT_3.md' in prompt
        monkeypatch.setattr(ufs,'compile_research_recipe',lambda *a:pytest.fail('Resume must not recompile'))
        assert execute(db,pid,r,resume=True)==out
        assert path.read_bytes()==raw and len(m.calls)==2
        with pytest.raises(RouteError,match='NEW_OWNER'):
            execute(db,pid,r,resume=True,recipe_id='GENERAL_FILM',recipe_bundle=b'other')
        assert len(m.calls)==2
        path.write_bytes(raw+b'changed')
        with pytest.raises(RouteError,match='REQUEST_HASH'):execute(db,pid,r,resume=True)
        assert len(m.calls)==2
    finally:db.close()
