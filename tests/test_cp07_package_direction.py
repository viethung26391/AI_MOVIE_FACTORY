"""P2 scoped direction and no-resend regressions, no network."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from app import gpt_gateway_link as link
from app.cp07_package_direction import make_context,checked_part,run_parts,task_id,TASKS,DOCS
from app.cp07_unified_router import RouteError
from test_cp07_package_pro import fixture

def inputs():
    plan,fragments=fixture()
    fragments[0]['payload']['result_fields']['environments'][0]['name']='Forest'
    fragments[1]['payload']['shots'][0]['continuity_out']='end'
    res={'project':{'title':'Test'},'skills':{'references':[]},
         'evidence':{'status':'NOT_REQUIRED'},'workflow':{n:'fixture contract' for ns in DOCS.values() for n in ns}}
    return plan,fragments,res

def test_scoped_context_and_copy_source():
    plan,frags,res=inputs()
    p=checked_part(plan,plan['stages'][0],frags[0],{})
    ctx,ins=make_context(plan,plan['stages'][1],{'GLOBAL':p},res)
    assert ctx['source_scene']['id']=='SC1'
    assert ctx['dialogue_locks']==plan['dialogue_locks']['SC1']
    assert ctx['global_design']==p['result_fields'] and 'single' in ins
    out=checked_part(plan,plan['stages'][1],frags[1],{'GLOBAL':p})
    assert out['scene']['script']==plan['draft']['scenes'][0]['script']
    assert 'script' not in frags[1]['payload']['scene']

def test_changed_source_or_speaker_rejected():
    plan,frags,res=inputs()
    p=checked_part(plan,plan['stages'][0],frags[0],{})
    bad=deepcopy(frags[1]);bad['payload']['scene']['script']='changed'
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):checked_part(plan,plan['stages'][1],bad,{'GLOBAL':p})
    bad=deepcopy(frags[1]);bad['payload']['scene']['dialogues'][0]['text']='changed'
    with pytest.raises(RouteError,match='DIALOGUE_CHANGED'):checked_part(plan,plan['stages'][1],bad,{'GLOBAL':p})

def test_all_stages_and_terminal_precheck(tmp_path,monkeypatch):
    plan,frags,res=inputs();calls=[]
    from app import hf16_muse_contract
    monkeypatch.setattr(hf16_muse_contract,'build',lambda *a:('fixture',{}))
    def invoke(tid,task,ctx,ins,**kw):
        calls.append((tid,task,kw))
        return frags[len(calls)-1]
    rt=SimpleNamespace(root=tmp_path,run=invoke)
    out=run_parts(plan,res,rt)
    assert len(out)==3 and [x[1] for x in calls]==['PACKAGE_MASTER_PLAN','PACKAGE_SCENE_DIRECTION','PACKAGE_DOCUMENTS']
    assert all(x[2]['mode']=='MUSE ONLY' for x in calls)
    link.save(tmp_path/(task_id(plan,1)+'.json'),{'state':'REFUSED'})
    with pytest.raises(RouteError,match='TERMINAL_NO_RESEND'):run_parts(plan,res,rt)
    assert len(calls)==3

def test_bad_fragment_stops_before_next_stage(tmp_path,monkeypatch):
    plan,frags,res=inputs();calls=[]
    from app import hf16_muse_contract
    monkeypatch.setattr(hf16_muse_contract,'build',lambda *a:('fixture',{}))
    def invoke(tid,task,*a,**kw):
        calls.append(task);return {'bad':'response'}
    with pytest.raises(RouteError,match='RESPONSE_IDENTITY'):
        run_parts(plan,res,SimpleNamespace(root=tmp_path,run=invoke))
    assert calls==['PACKAGE_MASTER_PLAN']

@pytest.mark.parametrize('task',list(TASKS.values()))
def test_real_task_registration(task):
    from app.hf16_muse_contract import build
    from app.cp07_unified_router import plan_route
    assert plan_route('MUSE ONLY',task)['order']==['MUSE']
    prompt,meta=build(task,{'example':'fixture'},'New direction only')
    assert task in prompt and meta['prompt_bytes']==len(prompt.encode())
