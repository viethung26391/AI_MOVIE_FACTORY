"""Studio opt-in and completed-direction progress reuse (offline)."""
import json
import pytest
from app import hf16_direction as d
from app.cp07_series_direction import SeriesDirection,planned_digest
from app.cp07_series_memory import snapshot
from app.cp07_studio_candidate import check_intelligence_owner
from app.cp07_unified_router import RouteError,TextEndpoint
from app.cp07_direction_bridge import DirectionEndpointRouter
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_production_policy import normalize
from app.hf16_ai_router import MuseText
from test_cp07_shared_muse_health import Local
from test_cp07_series_direction import film
from test_hf16_direction import plan

def make_bridge(tmp_path,film,calls):
    db,pid,ctx,_=film
    def invoke(task,payload,instruction):
        calls.append(task)
        return plan(payload['direction_input'])
    series=SeriesDirection(tmp_path,db.path,pid,include_local_evidence=False,
                           automatic_partition=True,allow_completed_progress_reuse=True)
    return DirectionEndpointRouter(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','test',lambda:True,invoke)},mode='MUSE ONLY',series=series)

def test_completed_direction_survives_production_only_revision(tmp_path,film):
    db,pid,ctx,sc=film;calls=[];j=d.DirectionJournal(tmp_path)
    obj,_=j.run(ctx,make_bridge(tmp_path,film,calls))
    before=snapshot(db.path,pid)
    prior=db.shots(pid,sc)[0]
    f=tmp_path/'prior.mp4';f.write_bytes(b'fixture')
    import hashlib
    db.set_shot_media(pid,prior['id'],str(f),hashlib.sha256(f.read_bytes()).hexdigest())
    after=snapshot(db.path,pid)
    assert before['sha256']!=after['sha256'] and planned_digest(before)==planned_digest(after)
    assert j.run(ctx,make_bridge(tmp_path,film,calls))[0]==obj and calls==['SHOT_DIRECTION']

def test_creative_edit_still_rejected(tmp_path,film):
    db,pid,ctx,sc=film;calls=[];j=d.DirectionJournal(tmp_path)
    j.run(ctx,make_bridge(tmp_path,film,calls))
    db.revise_scene(pid,sc,'Changed title','New script',60)
    with pytest.raises(RouteError,match='POLICY_CHANGED'):
        j.run(ctx,make_bridge(tmp_path,film,calls))
    assert calls==['SHOT_DIRECTION']

def test_pending_direction_never_rebound(tmp_path,film):
    db,pid,ctx,sc=film;calls=[];j=d.DirectionJournal(tmp_path)
    b=make_bridge(tmp_path,film,calls)
    from dataclasses import replace
    b.core.endpoints['MUSE']=replace(b.core.endpoints['MUSE'],ready=lambda:False)
    with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):j.run(ctx,b)
    prior=db.shots(pid,sc)[0]
    f=tmp_path/'prior.mp4';f.write_bytes(b'fixture')
    import hashlib
    db.set_shot_media(pid,prior['id'],str(f),hashlib.sha256(f.read_bytes()).hexdigest())
    with pytest.raises(RouteError,match='POLICY_CHANGED'):j.run(ctx,make_bridge(tmp_path,film,calls))
    assert not calls

def test_runtime_opt_in_and_owner(tmp_path,film):
    db,pid,ctx,_=film
    client=Local({'states':[],'gets':[],'forks':0,'fail':False,'sends':[]})
    t=MuseText(client,tmp_path,pid,tmp_path/'hf16'/pid/'muse')
    rt=RuntimeEndpoints.from_pool(tmp_path,pid,normalize('MUSE ONLY'),
        {'MUSE':{'connection_id':'M1','transport':t,'ready':lambda:True}}, {},
        shared_muse_health=True,studio_intelligence=True)
    try:
        assert rt.production_direction(db).series.automatic_partition
        assert rt.production_direction(db).series.allow_completed_progress_reuse
        assert rt.production_direction(db).series.include_local_evidence
        check_intelligence_owner({'studio_intelligence':True},rt)
        with pytest.raises(RouteError,match='OWNER_CHANGED'):check_intelligence_owner({},rt)
        assert not client.data['gets'] and not client.data['sends']
    finally:client.session.close()
