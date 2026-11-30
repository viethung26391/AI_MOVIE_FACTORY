"""P3B2A offline contract on real Store; no provider calls."""
import pytest
from app.storage import Store
from app.cp07_series_memory import snapshot
from app.cp07_series_adaptive import prepare,assert_candidate_current
from app.cp07_adaptive_capsule import size
from app.cp07_unified_router import RouteError,digest

@pytest.fixture
def project(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Story',mode='TV_SERIES',episodes=80)
    ids=[]
    for i in range(1,81):
        sid=db.add_scene(pid,f'S01E{i:02d}',f'Episode {i}','Story '+('x'*300),60)
        db.add_shot(pid,sid,'Prompt',10)
        ids.append(sid)
    try:yield db,pid,ids
    finally:db.close()

def make(tmp_path,project,**kw):
    db,pid,_=project
    args=dict(episode_id='S01E80',provider='GPT',mode='FULL MULTI-AI',reference_cap=0)
    args.update(kw)
    return prepare(tmp_path,db.path,pid,'SHOT_DIRECTION',{'locked_dialogue':['Đừng đi!']},
                   'Keep exact story.',**args)

def test_combined_envelope_and_current(tmp_path,project):
    db,pid,_=project
    body,r=make(tmp_path,project,required_episodes=['S01E01'],series_optional_bytes=3000)
    sc=body['context']['series_context']
    assert len(sc['episode_index'])==80
    assert sc['required_episode_ids']==['S01E01','S01E79','S01E80']
    assert body['context']['locked_dialogue']==['Đừng đi!']
    assert r['body_bytes']==size(body) and r['body_sha256']==digest(body)
    assert not r['dispatch_authorized']
    assert assert_candidate_current(db.path,pid,body,r)

def test_joint_budget_and_no_truncation(tmp_path,project):
    body,r=make(tmp_path,project,series_optional_bytes=0)
    limit=r['body_bytes']
    b,r2=make(tmp_path,project,envelope_limit=limit,series_optional_bytes=100000)
    assert b==body and r2['body_bytes']==limit
    with pytest.raises(RouteError,match='MANDATORY_TOO_LARGE'):
        make(tmp_path,project,envelope_limit=limit-1)

def test_approval_revision_and_stale_candidate(tmp_path,project):
    db,pid,ids=project
    db.approve(pid,ids[-1],'A','Reviewed exact screenplay')
    body,r=make(tmp_path,project,series_optional_bytes=0)
    scene=body['context']['series_context']['episode_records'][-1]['scenes'][0]
    assert [a['gate'] for a in scene['recorded_approval_evidence']]==['A']
    assert scene['recorded_approval_evidence'][0]['note']=='Reviewed exact screenplay'
    db.revise_scene(pid,ids[-1],'Edited','New story',60)
    fresh=snapshot(db.path,pid)
    assert fresh['episodes']['S01E80']['scenes'][0]['recorded_approval_evidence']==[]
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_candidate_current(db.path,pid,body,r)

def test_tampered_candidate(tmp_path,project):
    db,pid,_=project
    body,r=make(tmp_path,project,series_optional_bytes=0)
    body['instruction']='Tampered'
    with pytest.raises(RouteError,match='SERIES_ADAPTIVE_BODY'):
        assert_candidate_current(db.path,pid,body,r)

def test_provider_policy(tmp_path,project):
    with pytest.raises(ValueError,match='PROVIDER_NOT_ALLOWED'):
        make(tmp_path,project,mode='MUSE ONLY')

def test_gemini_text_only(tmp_path,project):
    db,pid,_=project
    body,r=make(tmp_path,project,provider='GEMINI',series_optional_bytes=0)
    assert assert_candidate_current(db.path,pid,body,r)
