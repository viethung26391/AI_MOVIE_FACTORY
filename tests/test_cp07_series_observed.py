"""Real Studio rows, synthetic source/render bytes. No provider calls."""
import json
import hashlib
import pytest
from app.storage import Store
from app.cp07_series_adaptive import prepare,assert_candidate_current
from app.cp07_unified_router import RouteError

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

@pytest.fixture
def observed(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Idea',mode='TV_SERIES',episodes=2)
    sid=db.add_scene(pid,'S01E01','First','Story',60)
    shot=db.add_shot(pid,sid,'Prompt',10)
    db.add_scene(pid,'S01E02','Second','Story',60)
    src=tmp_path/'private_source.mp4';src.write_bytes(b'synthetic source')
    db.set_shot_media(pid,shot,str(src),sha(src))
    db.mark_shot_qc(pid,shot,True,'Reviewed')
    ph=hashlib.sha256(b'Prompt').hexdigest()
    v={'shot_id':shot,'sha256':sha(src),'visual_status':'REPAIR','speech_status':'UNCERTAIN',
       'observations':[{'start_ms':100,'end_ms':500,'observation':'Prop changes hand','confidence':'medium'}]}
    q={'contract':'FIX01L_SMART_POST_V1','media_hash':sha(src),'prompt_hash':ph,'duration_ms':10000,'video_report':v}
    r={'media_hash':sha(src),'prompt_hash':ph,'fix01k_p1':q,'private':'DO_NOT_EXPORT'}
    with db.transaction():
        db.db.execute('INSERT INTO r7_audio VALUES(?,?,?,?,?,?)',(pid,shot,sha(src),ph,json.dumps(r),'2026-11-30'))
    rev=db.project(pid)['revision'];folder=tmp_path/'fix01j'/pid/'edit'/'S01E01'/str(rev)
    folder.mkdir(parents=True)
    pic=tmp_path/'hf12'/pid/'drafts'/'S01E01'/'test'/'picture.mp4'
    pic.parent.mkdir(parents=True);pic.write_bytes(b'synthetic render')
    issue={'start_ms':100,'end_ms':500,'observation':'Cut seam visible'}
    note={'shot_id':shot,'source_sha256':sha(src),'film_start_ms':100,'film_end_ms':500,'source_start_ms':100,'source_end_ms':500,
          'mapping':'FRAME_DERIVED_MS','origin':'MUSE','observation':'Cut seam visible'}
    draft={'schema':'HF12_DRAFT_V1','project_id':pid,'episode':'S01E01','revision':rev,'editorial_engine':'SCRIPT_FIRST_FINAL_EDITOR_V1',
           'picture':str(pic),'sha256':sha(pic),'duration_ms':10000,
           'plan':{'project_id':pid,'episode':'S01E01','revision':rev,'clips':[{'shot_id':shot,'sha256':sha(src)}]},
           'muse_review':{'sha256':sha(pic),'status':'REPAIR','issues':[issue]},
           'cp07_post_review':{'schema':'CP07_CP06_POST_REVIEW_V1','picture_sha256':sha(pic),'duration_ms':10000,
                               'muse_status':'REPAIR','approval':'NOT_GRANTED','notes':[note]}}
    ref=folder/'draft_ref.json';ref.write_text(json.dumps(draft),encoding='utf-8')
    try:yield db,pid,shot,src,pic,ref,r
    finally:db.close()

def make(tmp_path,observed):
    db,pid,*_=observed
    return prepare(tmp_path,db.path,pid,'SHOT_DIRECTION',{},'Preserve story.',episode_id='S01E02',
                   provider='GEMINI',mode='FULL MULTI-AI',reference_cap=0,series_optional_bytes=0,include_local_evidence=True)

def extract(body):
    ep=body['context']['series_context']['episode_records'][0]
    return ep['scenes'][0]['shots'][0]['recorded_muse_evidence'],ep['recorded_cp06_evidence']

def test_muse_and_cp06_text_evidence(tmp_path,observed):
    db,pid,shot,*_=observed
    body,receipt=make(tmp_path,observed);m,c=extract(body)
    assert m['state']=='RECORDED_MUSE_OBSERVATIONS_SOURCE_MATCHED'
    assert m['observations'][0]['observation']=='Prop changes hand'
    assert m['script_context_revision']=='NOT_CERTIFIED'
    assert c['state']=='RECORDED_CP06_REVIEW_SOURCE_MATCHED'
    assert c['recorded_mapped_notes'][0]['shot_id']==shot
    assert c['mapping_basis']=='RECORDED_NOT_RECOMPUTED'
    assert 'private_source' not in json.dumps(body) and 'DO_NOT_EXPORT' not in json.dumps(body)
    assert assert_candidate_current(db.path,pid,body,receipt,evidence_home=tmp_path)

def test_render_change_rejects_candidate(tmp_path,observed):
    db,pid,_,_,pic,*_=observed
    body,receipt=make(tmp_path,observed);pic.write_bytes(b'changed')
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_candidate_current(db.path,pid,body,receipt,evidence_home=tmp_path)
    assert extract(make(tmp_path,observed)[0])[1]['state']=='RENDER_HASH_MISMATCH'

def test_missing_old_revision_not_promoted(tmp_path,observed):
    db,pid,*_=observed
    db.add_scene(pid,'S01E02','Later edit','Changed',60)
    assert extract(make(tmp_path,observed)[0])[1]['state']=='NO_CURRENT_REVISION_DRAFT'

def test_remote_failure_not_observation(tmp_path,observed):
    db,pid,shot,src,_,_,r=observed
    r['fix01k_p1']['video_report']['origin']='LOCAL_CHECK_NOT_COMPLETED'
    with db.transaction():
        db.db.execute('UPDATE r7_audio SET report=? WHERE project_id=? AND shot_id=?',(json.dumps(r),pid,shot))
    assert extract(make(tmp_path,observed)[0])[0]['state']=='REMOTE_REVIEW_NOT_COMPLETED'

def test_post_note_wrong_source(tmp_path,observed):
    *_,ref,r=observed
    draft=json.loads(ref.read_text());draft['cp07_post_review']['notes'][0]['source_sha256']='0'*64
    ref.write_text(json.dumps(draft),encoding='utf-8')
    assert extract(make(tmp_path,observed)[0])[1]['state']=='POST_NOTES_SOURCE_MISMATCH'

def test_proxy_remains_limited(tmp_path,observed):
    *_,ref,r=observed
    draft=json.loads(ref.read_text());draft['muse_review']['origin']='SEGMENTED_PROXY_REVIEW_NOT_FULL_FILM'
    ref.write_text(json.dumps(draft),encoding='utf-8')
    assert extract(make(tmp_path,observed)[0])[1]['coverage']=='SEGMENTED_PROXY_ONLY'
