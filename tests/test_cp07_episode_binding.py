"""Historical evidence binding on existing Store and CP06 fixture."""
import json
import pytest
from app.cp07_episode_binding import capture,finish_binding,KEY
from app.cp07_series_adaptive import assert_candidate_current
from app.cp07_unified_router import RouteError
from test_cp07_series_observed import observed,make,extract

def stamp(fixture):
    db,pid,_,_,_,ref,_=fixture
    draft=json.loads(ref.read_text())
    rev=draft['revision']
    before=capture(db.path,pid,'S01E01',rev)
    draft[KEY]=finish_binding(db.path,pid,'S01E01',rev,before,draft)
    ref.write_text(json.dumps(draft),encoding='utf-8')
    return rev

def test_unrelated_episode_revision_keeps_prior_evidence(tmp_path,observed):
    db,pid,*_=observed
    old=stamp(observed)
    db.add_scene(pid,'S01E02','New scene','More story',60)
    body,r=make(tmp_path,observed)
    c=extract(body)[1]
    assert c['state']=='RECORDED_CP06_REVIEW_SOURCE_MATCHED'
    assert c['historical_reuse'] and c['render_revision']==old
    assert c['revision']==db.project(pid)['revision'] and c['episode_binding']=='VERIFIED'
    assert assert_candidate_current(db.path,pid,body,r,evidence_home=tmp_path)

def test_same_episode_edit_invalidates(tmp_path,observed):
    db,pid,shot,*_=observed
    stamp(observed)
    sid=db.shot(pid,shot)['scene_id']
    db.revise_scene(pid,sid,'Changed title','New script',60)
    assert extract(make(tmp_path,observed)[0])[1]['state']=='EPISODE_CONTEXT_OR_BINDING_CHANGED'

def test_draft_tamper_rejected(tmp_path,observed):
    stamp(observed)
    *_,ref,r=observed
    draft=json.loads(ref.read_text())
    draft['muse_review']['issues'][0]['observation']='Changed claim'
    ref.write_text(json.dumps(draft),encoding='utf-8')
    assert extract(make(tmp_path,observed)[0])[1]['state']=='EPISODE_CONTEXT_OR_BINDING_CHANGED'

def test_capture_must_precede_unchanged_completion(observed):
    db,pid,shot,_,_,ref,_=observed
    draft=json.loads(ref.read_text());rev=draft['revision']
    before=capture(db.path,pid,'S01E01',rev)
    with db.transaction():
        db.db.execute('UPDATE shots SET prompt=? WHERE project_id=? AND id=?',('Changed prompt',pid,shot))
    assert db.project(pid)['revision']==rev
    with pytest.raises(RouteError,match='CONTEXT_CHANGED'):
        finish_binding(db.path,pid,'S01E01',rev,before,draft)

def test_legacy_draft_remains_current_only(tmp_path,observed):
    db,pid,*_=observed
    assert extract(make(tmp_path,observed)[0])[1]['episode_binding']=='LEGACY_CURRENT_REVISION_ONLY'
    db.add_scene(pid,'S01E02','New scene','More story',60)
    assert extract(make(tmp_path,observed)[0])[1]['state']=='NO_CURRENT_REVISION_DRAFT'

def test_newer_unbound_draft_does_not_fall_back(tmp_path,observed):
    db,pid,_,_,_,ref,_=observed
    stamp(observed)
    db.add_scene(pid,'S01E02','New scene','More story',60)
    rev=db.project(pid)['revision']
    latest=ref.parent.parent/str(rev)/'draft_ref.json'
    latest.parent.mkdir()
    draft=json.loads(ref.read_text());draft.pop(KEY)
    draft['revision']=rev;draft['plan']['revision']=rev
    draft['muse_review']['issues'][0]['observation']='Newest review'
    latest.write_text(json.dumps(draft),encoding='utf-8')
    db.add_scene(pid,'S01E02','Another scene','More story',60)
    assert extract(make(tmp_path,observed)[0])[1]['state']=='NO_CURRENT_REVISION_DRAFT'

def test_historical_render_bytes_still_checked(tmp_path,observed):
    db,pid,_,_,pic,*_=observed
    stamp(observed)
    db.add_scene(pid,'S01E02','New scene','More story',60)
    pic.write_bytes(b'changed')
    assert extract(make(tmp_path,observed)[0])[1]['state']=='RENDER_HASH_MISMATCH'
