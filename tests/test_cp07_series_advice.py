"""Explicit partition pilot with real durable router and fake endpoints."""
import pytest
from app.cp07_series_advice import run,PART_RESULT,SYNTH_RESULT
from app.cp07_series_partition import PLAN
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint,RouteError,digest
from test_cp07_series_memory import series

def fake(tmp_path,series,*,bad=None):
    db,pid,ids=series;calls=[]
    def invoke(task,ctx,instruction):
        calls.append((task,ctx))
        if 'manifest' in ctx:
            m=ctx['manifest']
            return {'schema':PLAN,'manifest_sha256':m['sha256'],'groups':[[u['unit_id']] for u in m['units']],
                    'reason':'Keep source units intact.'}
        if 'series_partition_part' in ctx:
            part=ctx['series_partition_part']
            rows=[{'unit_id':u['unit_id'],'unit_sha256':digest(u),'observation':'Planned evidence only.',
                   'uncertainty':'Not observed footage.'} for u in part['units']]
            if bad=='missing':rows=[]
            if bad=='unknown':raise RuntimeError('network outcome unknown')
            if bad=='stale':db.revise_scene(pid,ids[-1][0],'Changed','New script',60)
            return {'schema':PART_RESULT,'part_sha256':ctx['part_sha256'],'rows':rows}
        rows=ctx['series_advice']['part_advice']
        if bad=='synthesis':rows=rows[:-1]
        return {'schema':SYNTH_RESULT,'evidence_sha256':ctx['evidence_sha256'],'rows':rows}
    core=UnifiedTextRouter(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','model',lambda:True,invoke)})
    return core,calls

def execute(core,series,**kw):
    db,pid,_=series
    args=dict(context={'locked_dialogue':['Đừng đi!']},instruction='Preserve exact story.',
              mode='MUSE ONLY',required_episodes=['S01E01'])
    args.update(kw)
    return run(core,db.path,pid,'WORKFLOW1','S01E80',**args)

def test_complete_and_cache_reuse(tmp_path,series):
    core,calls=fake(tmp_path,series)
    result=execute(core,series)
    assert len(calls)==8 and len(result['synthesis']['rows'])==6
    assert result['state']=='ADVISORY_ONLY' and not result['final_direction_authorized']
    assert not result['raw_source_replaced'] and not result['dispatch_authorized']
    assert result['planner_provenance']['provider']=='MUSE'
    assert all(x[0]=='SHOT_DIRECTION' for x in calls)
    assert execute(core,series)==result and len(calls)==8

@pytest.mark.parametrize('bad',['missing','synthesis'])
def test_incomplete_never_accepted(tmp_path,series,bad):
    core,calls=fake(tmp_path,series,bad=bad)
    with pytest.raises(RouteError,match='ADVICE_COVERAGE'):execute(core,series)
    assert len(calls)==(2 if bad=='missing' else 8)

def test_unknown_no_resend(tmp_path,series):
    core,calls=fake(tmp_path,series,bad='unknown')
    with pytest.raises(RuntimeError):execute(core,series)
    with pytest.raises(RouteError,match='UNRESOLVED_OR_TERMINAL'):execute(core,series)
    assert len(calls)==2

def test_source_changed_during_part_no_synthesis(tmp_path,series):
    core,calls=fake(tmp_path,series,bad='stale')
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):execute(core,series)
    assert len(calls)==2

def test_workflow_identity_no_new_send(tmp_path,series):
    core,calls=fake(tmp_path,series)
    execute(core,series)
    with pytest.raises(RouteError,match='WORKFLOW_CHANGED_NO_RESEND'):
        execute(core,series,instruction='Different instruction')
    assert len(calls)==8

def test_small_budget_no_provider_call(tmp_path,series):
    core,calls=fake(tmp_path,series)
    with pytest.raises(RouteError,match='COMMON_TOO_LARGE'):execute(core,series,limit=100)
    assert not calls
