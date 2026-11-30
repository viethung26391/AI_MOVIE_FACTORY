"""Existing QC layout, synthetic bytes only; no FFmpeg or provider call."""
import hashlib
import json
import pytest
from app.storage import Store
from app.cp07_series_adaptive import prepare,assert_candidate_current
from app.cp07_unified_router import RouteError
from app.cp07_series_memory import snapshot

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

@pytest.fixture
def qc(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Idea',mode='TV_SERIES',episodes=2)
    sid=db.add_scene(pid,'S01E01','First','Story',60)
    sh=db.add_shot(pid,sid,'Prompt',10)
    db.add_scene(pid,'S01E02','Second','Story',60)
    media=tmp_path/'private_source.mp4';media.write_bytes(b'synthetic media identity')
    db.set_shot_media(pid,sh,str(media),sha(media))
    db.mark_shot_qc(pid,sh,True,'Reviewed')
    prompt=hashlib.sha256(b'Prompt').hexdigest()
    folder=tmp_path/'hf16'/pid/'cinema_qc'/sh/(sha(media)+'_'+prompt[:16])
    folder.mkdir(parents=True)
    frame=folder/'frame_00.jpg';frame.write_bytes(b'synthetic frame identity')
    report=folder/'report.json'
    data={'schema':'HF16_CINEMA_QC_V1','shot_id':sh,'media_hash':sha(media),'prompt_hash':prompt,
          'status':'REVIEW_REQUIRED','decode':'PASS','technical':{'duration_seconds':10.,'has_audio':True},
          'flags':['FRAME_EVIDENCE_INCOMPLETE'],'frames':[{'file':frame.name,'sha256':sha(frame),'requested_seconds':0.}],
          'private_metadata':'DO_NOT_EXPORT'}
    report.write_text(json.dumps(data),encoding='utf-8')
    try:yield db,pid,sh,media,frame,report
    finally:db.close()

def make(tmp_path,qc,**kw):
    db,pid,*_=qc
    args=dict(episode_id='S01E02',provider='GEMINI',mode='FULL MULTI-AI',
              reference_cap=0,series_optional_bytes=0,include_local_evidence=True)
    args.update(kw)
    return prepare(tmp_path,db.path,pid,'SHOT_DIRECTION',{},'Keep exact story.',**args)

def extract(body):
    return body['context']['series_context']['episode_records'][0]['scenes'][0]['shots'][0]['actual_local_evidence']

def test_verified_source_and_frame_are_text_only(tmp_path,qc):
    db,pid,_,media,frame,report=qc
    body,r=make(tmp_path,qc)
    e=extract(body)
    assert e['state']=='LOCAL_QC_FILE_IDENTITIES_VERIFIED'
    assert e['source_sha256']==sha(media) and e['report_sha256']==sha(report)
    assert e['verified_frame_refs']==[{'requested_seconds':0.,'frame_sha256':sha(frame)}]
    assert e['recorded_qc_status']=='QC_PASS' and e['semantic_continuity']=='NOT_VERIFIED'
    assert e['approval']=='NOT_GRANTED_BY_THIS_CHECK'
    assert 'private_source' not in json.dumps(body) and 'DO_NOT_EXPORT' not in json.dumps(body)
    assert assert_candidate_current(db.path,pid,body,r,evidence_home=tmp_path)
    with pytest.raises(RouteError,match='HOME_REQUIRED'):assert_candidate_current(db.path,pid,body,r)

def test_media_change_invalidates_even_without_db_change(tmp_path,qc):
    db,pid,_,media,*_=qc
    body,r=make(tmp_path,qc)
    media.write_bytes(b'changed')
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_candidate_current(db.path,pid,body,r,evidence_home=tmp_path)
    fresh,_=make(tmp_path,qc)
    assert extract(fresh)['state']=='SOURCE_HASH_MISMATCH'

def test_frame_change_invalidates(tmp_path,qc):
    db,pid,_,_,frame,_=qc
    body,r=make(tmp_path,qc)
    frame.write_bytes(b'changed')
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_candidate_current(db.path,pid,body,r,evidence_home=tmp_path)
    fresh,_=make(tmp_path,qc)
    assert extract(fresh)['state']=='FRAME_HASH_MISMATCH'

def test_report_change_invalidates(tmp_path,qc):
    db,pid,_,_,_,report=qc
    body,r=make(tmp_path,qc)
    data=json.loads(report.read_text());data['flags'].append('ASR_UNCERTAIN')
    report.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_candidate_current(db.path,pid,body,r,evidence_home=tmp_path)

def test_wrong_identity_and_missing_report_not_approved(tmp_path,qc):
    _,_,_,_,_,report=qc
    data=json.loads(report.read_text());data['shot_id']='WRONG'
    report.write_text(json.dumps(data),encoding='utf-8')
    body,_=make(tmp_path,qc)
    assert extract(body)['state']=='REPORT_IDENTITY_MISMATCH'
    report.unlink()
    body,_=make(tmp_path,qc)
    assert extract(body)['state']=='NO_CURRENT_REPORT'

def test_scope_opt_in_and_no_raw_path(tmp_path,qc):
    db,pid,*_=qc
    body,r=make(tmp_path,qc,include_local_evidence=False)
    assert 'actual_local_evidence' not in json.dumps(body)
    assert assert_candidate_current(db.path,pid,body,r)
    s=snapshot(db.path,pid,evidence_home=tmp_path,evidence_episode_ids=['S01E02'])
    assert 'actual_local_evidence' not in s['episodes']['S01E01']['scenes'][0]['shots'][0]
    assert 'private_source' not in json.dumps(s)

def test_traversal_frame_rejected(tmp_path,qc):
    _,_,_,_,_,report=qc
    data=json.loads(report.read_text());data['frames'][0]['file']='../frame_00.jpg'
    report.write_text(json.dumps(data),encoding='utf-8')
    body,_=make(tmp_path,qc)
    assert extract(body)['state']=='FRAME_SCHEMA_INVALID'
