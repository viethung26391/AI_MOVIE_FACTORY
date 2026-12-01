"""SR03 checkpoint tests; real local files/SQLite and fake network only."""
import json
import pytest
from app import hf16_cp07_recovery as h,gpt_gateway_link as link
from app.cp07_unified_router import UnifiedTextRouter,RouteError,digest
from app import cp07_native_output as n
from test_cp07_native_recovery import RetryClient,posts

def run(r):return r.run('T','SCENE_CONSULTATION',{},'schema',mode='MUSE ONLY')

@pytest.fixture
def interrupted(tmp_path,monkeypatch):
    c=RetryClient();c.done=True
    native=n.NativeMuseJSON(c,tmp_path,'P')
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':native.endpoint('M1','muse-spark',lambda:True)})
    save=link.save
    def crash(path,obj):
        if path==r.root/'T.result.json':raise OSError('interrupted before result')
        return save(path,obj)
    with monkeypatch.context() as m:
        m.setattr(link,'save',crash)
        with pytest.raises(OSError,match='interrupted'):
            run(r)
    rec=link.load(r.root/'T.json')
    assert rec['pending_result_sha256']==digest({'ok':True})
    assert not (r.root/'T.result.json').exists()
    return c,native,r

def test_recover_missing_result_exact_get_only(interrupted):
    c,native,r=interrupted
    count=len(c.calls)
    assert run(r)=={'ok':True}
    assert c.calls[count:]==[('GET','/v1/hf16/text/jobs/'+c.req['id'])]
    assert len(posts(c))==1
    assert run(UnifiedTextRouter(native.home,'P',{}))=={'ok':True}

@pytest.mark.parametrize('damage',['failed_safe_retry','wrong_hash','wrong_connection','wrong_model','bad_local_result','missing_claim'])
def test_recovery_does_not_resend_or_use_unverified_bytes(interrupted,damage):
    c,native,r=interrupted
    if damage=='failed_safe_retry':c.done=False
    elif damage=='wrong_hash':
        rec=link.load(r.root/'T.json');rec['pending_result_sha256']='b'*64;link.save(r.root/'T.json',rec)
    elif damage in ('wrong_connection','wrong_model'):
        r=UnifiedTextRouter(native.home,'P',{'MUSE':native.endpoint('OTHER' if damage=='wrong_connection' else 'M1','OTHER' if damage=='wrong_model' else 'muse-spark',lambda:True)})
    elif damage=='bad_local_result':link.save(r.root/'T.result.json',{'wrong':True})
    else:(native.root/'T'/'request.json').unlink()
    count=len(c.calls)
    with pytest.raises(RouteError,match='NO_RESEND'):run(r)
    assert len(posts(c))==1
    if damage in ('wrong_connection','wrong_model','bad_local_result','missing_claim'):
        assert len(c.calls)==count
    assert link.load(r.root/'T.json')['state']!='COMPLETED'

def checkpoint():return {'run_id':'RUN','project_id':'P','episode':'E','mode':'film','shot_ids':['A','B'],
                          'budget':20,'paid_submits':3,'refresh_ids':[]}

@pytest.mark.parametrize('kind',['missing','broken','wrong_project','wrong_episode','wrong_mode','wrong_shots','wrong_budget'])
def test_explicit_resume_invalid_does_not_create_or_replace(tmp_path,kind):
    p=tmp_path/'run.json';obj=checkpoint()
    if kind=='broken':p.write_text('{bad',encoding='utf-8')
    elif kind!='missing':
        changes={'wrong_project':{'project_id':'X'},'wrong_episode':{'episode':'X'},
                 'wrong_mode':{'mode':'master'},'wrong_shots':{'shot_ids':['A']},
                 'wrong_budget':{'budget':-1}}
        obj.update(changes[kind]);link.save(p,obj)
    before=p.read_bytes() if p.exists() else None
    with pytest.raises(ValueError,match='NO_RESUME'):
        h.load_resume_checkpoint(p,'P','E','film',['A','B'])
    assert (p.read_bytes() if p.exists() else None)==before

def test_resume_exact_scope(tmp_path):
    p=tmp_path/'run.json';obj=checkpoint();link.save(p,obj)
    assert h.load_resume_checkpoint(p,'P','E','film',['A','B'])==obj

def test_merge_preserves_other_valid_routes_and_filters_invalid():
    def route(s,status):return {'shot_id':s,'media_hash':s+'h','prompt_hash':s+'p','status':status}
    old={'scoped_post_route':{'A':route('A','SMART_POST_EDL_READY'),'B':route('B','LOCAL_RETRY_REQUIRED'),'C':route('C','REQUESTED')}}
    state={'scoped_post_route':{s:dict(old['scoped_post_route'][s]) for s in ('A','B')},'new_qc_ids':['A']}
    shots=[{'id':s,'media_hash':s+'h','status':'QC_PASS'} for s in 'ABC']
    assert h.classify_route(old['scoped_post_route']['B'],shots[1],'Bp')['status']=='RECOVERABLE_REQUESTED'
    assert h.merge_pending_post(state,old,shots,lambda sh:sh['id']+'p',validated_only=True)==['B']
    assert state['scoped_post_route']['A']==old['scoped_post_route']['A']
    assert set(state['scoped_post_route'])=={'A','B'} and state['new_qc_ids']==['A','B']

def test_engine_resume_real_sqlite_counts_and_checkpoint(tmp_path):
    from app.storage import Store
    from app.r8_engine import Engine,checkpoint as path_for
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('SR03 fixture','A fictional scene')
        before=Engine(db,tmp_path,pid,'','master',None,budget=4)
        before.say('paused','PAUSED')
        j=db.save_job(pid,'fixture','AUTO_POOL','image')
        db.update_job(j,'UNKNOWN',error='fixture')
        resumed=Engine(db,tmp_path,pid,'','master',None,budget=4,resume=True)
        assert resumed.state['resumed_from_run_id']==before.run_id
        assert resumed.state['paid_submits']==1 and resumed.state['budget']==4
        assert len(db.jobs(pid))==1
        assert link.load(path_for(tmp_path,pid))['run_id']==before.run_id
        with pytest.raises(ValueError,match='SCOPE_MISMATCH'):
            Engine(db,tmp_path,pid,'OTHER','master',None,resume=True)
        assert len(db.jobs(pid))==1
    finally:db.close()

def test_acceptance_get_only_guard():
    from app.cp07_sr03_acceptance import GetOnly,JOB
    class C:
        def _request(self,*a,**kw):return {'ok':True}
    c=GetOnly(C())
    with pytest.raises(RouteError,match='GET_ONLY'):c._request('POST','/v1/hf16/text/jobs')
    with pytest.raises(RouteError,match='GET_ONLY'):c._request('GET','/v1/hf16/text/jobs/other')
    assert c._request('GET','/v1/hf16/text/jobs/'+JOB)=={'ok':True}
    assert c.calls==1


@pytest.mark.parametrize('point',['BEFORE_RESULT','AFTER_RESULT'])
def test_real_child_exit_harness_before_deployment(tmp_path,point):
    import subprocess,sys
    from pathlib import Path
    from app import cp07_sr03_acceptance as s
    from app.cp07_unified_router import plan_route
    case=tmp_path/'run_fixture'/point
    case.mkdir(parents=True)
    receipt,result,_=s.paths(case)
    record={'schema':'CP07_UNIFIED_TEXT_V1','identity':s.identity(),
            'task_id':s.PROBE_TASK,'plan':plan_route(s.MODE,s.TASK),
            'state':'SEND_CLAIMED','provider':'MUSE','connection_id':'SR01_LOCAL',
            'model_id':'muse-spark','decisions':[]}
    link.save(receipt,record)
    link.save(case/'seed.json',{'schema':s.SCHEMA,'point':point,'value':s.EXPECTED})
    child=subprocess.run([sys.executable,'-B','-m','app.cp07_sr03_acceptance',
                          '--crash-worker',str(case),'--crash-at',point],
                         cwd=str(Path(s.__file__).resolve().parents[1]),timeout=45)
    assert child.returncode==s.CASES[point]
    prior=link.load(receipt)
    assert prior['state']=='SEND_CLAIMED' and prior['pending_result_sha256']==digest(s.EXPECTED)
    assert result.is_file()==(point=='AFTER_RESULT')
    if point=='AFTER_RESULT':
        router=UnifiedTextRouter(case,s.PROBE_PID,{})
        assert router.run(s.PROBE_TASK,s.TASK,s.PROBE_CONTEXT,s.PROBE_PROMPT,mode=s.MODE)==s.EXPECTED
        assert link.load(receipt)['state']=='COMPLETED'
