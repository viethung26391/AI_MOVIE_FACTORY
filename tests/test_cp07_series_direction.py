"""Explicit single-capsule path through real DirectionJournal and fake I/O."""
import pytest
from app.storage import Store
from app import hf16_direction as d
from app.cp07_series_direction import SeriesDirection
from app.cp07_direction_bridge import DirectionEndpointRouter
from app.cp07_unified_router import TextEndpoint,RouteError
from test_hf16_direction import plan

@pytest.fixture
def film(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Idea',mode='TV_SERIES',episodes=2)
    sc1=db.add_scene(pid,'S01E01','First','First story',60)
    db.add_shot(pid,sc1,'Earlier prompt',10)
    sc2=db.add_scene(pid,'S01E02','Second','Second story',60)
    sid=db.add_shot(pid,sc2,'Current prompt',10)
    ctx=d.context_for(db,pid,db.shot(pid,sid))
    try:yield db,pid,ctx,sc1
    finally:db.close()

def bridge(tmp_path,film,calls,*,limit=400000,ready=lambda:True,repair=False,enabled=True):
    db,pid,ctx,_=film
    def invoke(task,payload,instruction):
        calls.append((task,payload))
        return {'bad':True} if repair and payload['attempt']==0 else plan(payload['direction_input'])
    series=SeriesDirection(tmp_path,db.path,pid,limit=limit,include_local_evidence=False) if enabled else None
    return DirectionEndpointRouter(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','test',ready,invoke)},mode='MUSE ONLY',series=series)

def test_real_journal_receives_complete_context_and_correction(tmp_path,film):
    _,_,ctx,_=film;calls=[];j=d.DirectionJournal(tmp_path)
    out,prompt=j.run(ctx,bridge(tmp_path,film,calls,repair=True))
    assert out==plan(ctx) and prompt and len(calls)==2
    assert [x[0] for x in calls]==['SHOT_DIRECTION','DIRECTION_FIX']
    for _,p in calls:
        assert p['direction_input']==ctx
        assert p['series_context']['required_episode_ids']==['S01E01','S01E02']
        assert len(p['series_context']['episode_records'])==2
    assert j.run(ctx,bridge(tmp_path,film,calls,repair=True))[0]==out and len(calls)==2

def test_stale_series_cannot_reuse_journal_pass(tmp_path,film):
    db,pid,ctx,sc1=film;calls=[];j=d.DirectionJournal(tmp_path)
    j.run(ctx,bridge(tmp_path,film,calls))
    db.revise_scene(pid,sc1,'Changed','New prior story',60)
    with pytest.raises(RouteError,match='POLICY_CHANGED'):
        j.run(ctx,bridge(tmp_path,film,calls))
    assert len(calls)==1

def test_preflight_after_readiness_rejects_stale_source(tmp_path,film):
    db,pid,ctx,sc1=film;calls=[]
    def ready():
        db.revise_scene(pid,sc1,'Changed','New prior story',60)
        return True
    with pytest.raises(RouteError,match='SERIES_DIRECTION_SOURCE_CHANGED'):
        d.DirectionJournal(tmp_path).run(ctx,bridge(tmp_path,film,calls,ready=ready))
    assert not calls

def test_mandatory_oversize_no_direction_send(tmp_path,film):
    _,_,ctx,_=film;calls=[]
    with pytest.raises(RouteError,match='MANDATORY_TOO_LARGE'):
        d.DirectionJournal(tmp_path).run(ctx,bridge(tmp_path,film,calls,limit=100))
    assert not calls

def test_existing_disabled_route_not_changed(tmp_path,film):
    _,_,ctx,_=film;calls=[];j=d.DirectionJournal(tmp_path)
    j.run(ctx,bridge(tmp_path,film,calls,enabled=False))
    assert 'series_context' not in calls[0][1]
    with pytest.raises(RouteError,match='POLICY_CHANGED'):
        j.run(ctx,bridge(tmp_path,film,calls))
    assert len(calls)==1
