"""Automatic partition at real journal with deterministic fake provider."""
import pytest
from app import hf16_direction as d
from app.storage import Store
from app.cp07_series_direction import SeriesDirection
from app.cp07_direction_bridge import DirectionEndpointRouter
from app.cp07_unified_router import TextEndpoint,RouteError,digest
from app.cp07_series_partition import PLAN
from app.cp07_series_advice import PART_RESULT,SYNTH_RESULT
from test_hf16_direction import plan

@pytest.fixture
def longfilm(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Idea',mode='TV_SERIES',episodes=2)
    # Force complete history beyond 100KB while each atomic scene fits.
    for i in range(8):
        sc=db.add_scene(pid,'S01E01','Prior '+str(i),'Story '+str(i)+' '+('x'*20000),60)
        db.add_shot(pid,sc,'Past prompt',10)
    sc=db.add_scene(pid,'S01E02','Current','Current script',60)
    sid=db.add_shot(pid,sc,'Current prompt',10)
    ctx=d.context_for(db,pid,db.shot(pid,sid))
    try:yield db,pid,ctx
    finally:db.close()

def endpoint(tmp_path,longfilm,calls,*,ready=lambda:True,bad=None,limit=100000,automatic=True):
    db,pid,ctx=longfilm
    def invoke(task,payload,instruction):
        if 'manifest' in payload:
            calls.append('PLAN');m=payload['manifest']
            return {'schema':PLAN,'manifest_sha256':m['sha256'],'groups':[[u['unit_id']] for u in m['units']],
                    'reason':'Preserve whole units'}
        if 'series_partition_part' in payload:
            calls.append('PART')
            if bad=='unknown':raise TimeoutError('unknown')
            rows=[{'unit_id':u['unit_id'],'unit_sha256':digest(u),'observation':'Planned context.',
                   'uncertainty':'Not verified footage.'} for u in payload['series_partition_part']['units']]
            if bad=='missing':rows=[]
            return {'schema':PART_RESULT,'part_sha256':payload['part_sha256'],'rows':rows}
        if 'series_advice' in payload:
            calls.append('SYNTH')
            return {'schema':SYNTH_RESULT,'evidence_sha256':payload['evidence_sha256'],
                    'rows':payload['series_advice']['part_advice']}
        calls.append(('FINAL',task,payload))
        if bad=='repair' and payload['attempt']==0:return {'bad':True}
        return plan(payload['direction_input'])
    series=SeriesDirection(tmp_path,db.path,pid,limit=limit,include_local_evidence=False,automatic_partition=automatic)
    return DirectionEndpointRouter(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','model',ready,invoke)},mode='MUSE ONLY',series=series)

def test_automatic_partition_final_and_repair_reuses_advice(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[];j=d.DirectionJournal(tmp_path)
    obj,_=j.run(ctx,endpoint(tmp_path,longfilm,calls,bad='repair'))
    assert obj==plan(ctx) and calls.count('PLAN')==1 and calls.count('SYNTH')==1
    final=[x for x in calls if isinstance(x,tuple)]
    assert [x[1] for x in final]==['SHOT_DIRECTION','DIRECTION_FIX']
    for _,_,p in final:
        assert p['direction_input']==ctx
        c=p['series_context'];assert c['schema']=='CP07_DIRECTION_PARTITION_CONTEXT_V1'
        assert c['target_scene']['script']=='Current script'
        assert len(c['advisory_rows'])==11
        assert c['basis']=='AI_ADVICE_NOT_RAW_HISTORY_OR_VERIFIED_FOOTAGE'
    before=len(calls)
    assert j.run(ctx,endpoint(tmp_path,longfilm,calls))[0]==obj and len(calls)==before

def test_single_still_used_when_fits(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[]
    d.DirectionJournal(tmp_path).run(ctx,endpoint(tmp_path,longfilm,calls,limit=400000))
    assert len(calls)==1 and calls[0][0]=='FINAL'
    assert calls[0][2]['series_context']['schema']=='CP07_SERIES_CONTEXT_V1'

def test_disabled_does_not_partition(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[]
    with pytest.raises(RouteError,match='MANDATORY_TOO_LARGE'):
        d.DirectionJournal(tmp_path).run(ctx,endpoint(tmp_path,longfilm,calls,automatic=False))
    assert not calls

def test_unknown_part_no_resend_no_final(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[];j=d.DirectionJournal(tmp_path)
    with pytest.raises(TimeoutError):j.run(ctx,endpoint(tmp_path,longfilm,calls,bad='unknown'))
    with pytest.raises(RouteError,match='UNRESOLVED_OR_TERMINAL_NO_RESEND'):
        j.run(ctx,endpoint(tmp_path,longfilm,calls))
    assert calls==['PLAN','PART']

def test_missing_advice_no_final(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[]
    with pytest.raises(RouteError,match='ADVICE_COVERAGE'):
        d.DirectionJournal(tmp_path).run(ctx,endpoint(tmp_path,longfilm,calls,bad='missing'))
    assert calls==['PLAN','PART']

def test_waiting_provider_resumes_same_workflow(tmp_path,longfilm):
    _,_,ctx=longfilm;calls=[];j=d.DirectionJournal(tmp_path)
    with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):
        j.run(ctx,endpoint(tmp_path,longfilm,calls,ready=lambda:False))
    assert not calls
    obj,_=j.run(ctx,endpoint(tmp_path,longfilm,calls))
    assert obj==plan(ctx) and calls.count('PLAN')==1
