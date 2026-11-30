"""Real Studio Store, 80 synthetic episodes, no provider calls."""
import json
import pytest
from app.storage import Store
from app.cp07_series_memory import snapshot,capsule,assert_current
from app.cp07_unified_router import RouteError,digest
from app.cp07_adaptive_capsule import size

@pytest.fixture
def series(tmp_path):
    db=Store(tmp_path/'studio.db')
    pid=db.create_project('Series','Long arc',mode='TV_SERIES',episodes=80,target_sec=60)
    c=db.add_character(pid,'Lan','Exact character description')
    e=db.add_environment(pid,'House','Exact location description')
    ids=[]
    for i in range(1,81):
        ep=f'S01E{i:02d}'
        sc=db.add_scene(pid,ep,'Episode '+str(i),'Story '+str(i)+' '+('x'*300),60,[c],e)
        sh=db.add_shot(pid,sc,'Prompt '+str(i),10,[c],e)
        prod={'dialogue_lock':[{'text':'Lời thoại '+str(i),'speaker_key':c}],
              'continuity_in':'Incoming '+str(i),'continuity_out':'Outgoing '+str(i),
              'private_path':'DO_NOT_COPY_RAW_METADATA'}
        with db.transaction():
            db.db.execute('UPDATE shots SET production_json=? WHERE project_id=? AND id=?',(json.dumps(prod),pid,sh))
        ids.append((sc,sh))
    try:yield db,pid,ids
    finally:db.close()

def test_80_episode_index_exact_and_bounded(series):
    db,pid,ids=series;s=snapshot(db.path,pid)
    assert len(s['episodes'])==80 and s['project']['episodes']==80
    body,r=capsule(s,'S01E80',optional_budget_bytes=0)
    assert len(body['episode_index'])==80 and r['required_episode_ids']==['S01E79','S01E80']
    assert len(body['episode_records'])==2 and r['optional_bytes']==0
    assert body['episode_records'][-1]['scenes'][0]['shots'][0]['dialogue_lock'][0]['text']=='Lời thoại 80'
    assert body['episode_records'][-1]['scenes'][0]['shots'][0]['planned_detail']['continuity_in']=='Incoming 80'
    assert 'DO_NOT_COPY_RAW_METADATA' not in json.dumps(body)
    assert r['body_bytes']==size(body) and r['body_sha256']==digest(body)

def test_explicit_early_dependency_kept(series):
    db,pid,_=series;s=snapshot(db.path,pid)
    body,r=capsule(s,'S01E80',required_episodes=['S01E01'],optional_budget_bytes=0)
    assert r['required_episode_ids']==['S01E01','S01E79','S01E80']
    assert [x['episode_id'] for x in body['episode_records']]==r['required_episode_ids']
    assert len(r['omitted_earlier_episode_ids'])==77

def test_optional_whole_episodes_and_exact_budget(series):
    db,pid,_=series;s=snapshot(db.path,pid)
    base,r0=capsule(s,'S01E40',optional_budget_bytes=0)
    body,r=capsule(s,'S01E40',optional_budget_bytes=3000,limit=r0['body_bytes']+3000)
    assert r['optional_episode_ids'] and r['optional_bytes']<=3000
    for ep in body['episode_records']:assert ep==s['episodes'][ep['episode_id']]
    assert all(x<'S01E40' for x in r['optional_episode_ids'])
    assert len(r['not_requested_future_episode_ids'])==40

def test_required_over_budget_never_truncated(series):
    db,pid,_=series;s=snapshot(db.path,pid)
    with pytest.raises(RouteError,match='MANDATORY_TOO_LARGE'):capsule(s,'S01E80',limit=100)
    with pytest.raises(RouteError,match='DEPENDENCY_MISSING'):capsule(s,'S01E80',required_episodes=['S01E99'])

def test_source_changed_even_without_revision_bump(series):
    db,pid,ids=series;s=snapshot(db.path,pid)
    assert assert_current(db.path,s)
    with db.transaction():db.db.execute('UPDATE shots SET qc_note=? WHERE project_id=? AND id=?',('Changed QC',pid,ids[0][1]))
    assert db.project(pid)['revision']==s['project']['revision']
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):assert_current(db.path,s)

def test_revision_change_and_tampered_snapshot(series):
    db,pid,ids=series;s=snapshot(db.path,pid)
    db.revise_scene(pid,ids[0][0],'New title','New script',60)
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):assert_current(db.path,s)
    s['episodes']['S01E01']['scenes'][0]['script']='tampered'
    with pytest.raises(RouteError,match='SNAPSHOT_INTEGRITY'):capsule(s,'S01E80')

def test_missing_predecessor_is_not_invented(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Gap','Idea',mode='TV_SERIES',episodes=3)
        db.add_scene(pid,'S01E01','First','Story',60)
        db.add_scene(pid,'S01E03','Third','Story',60)
        body,r=capsule(snapshot(db.path,pid),'S01E03',optional_budget_bytes=0)
        assert body['previous_episode_id']=='S01E02' and body['previous_episode_state']=='MISSING'
        assert r['required_episode_ids']==['S01E03']
        assert r['omitted_earlier_episode_ids']==['S01E01']
    finally:db.close()

def test_scope_and_no_db_mutation(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        a=db.create_project('A','Idea A');b=db.create_project('B','PRIVATE_OTHER_PROJECT')
        db.add_scene(a,'S01E01','First','Story',60)
        db.add_scene(b,'S01E01','Other','PRIVATE_OTHER_SCRIPT',60)
        before=db.project(a);s=snapshot(db.path,a);body,r=capsule(s,'S01E01')
        assert 'PRIVATE_OTHER' not in json.dumps(body)
        assert db.project(a)==before and db.project(b)['idea']=='PRIVATE_OTHER_PROJECT'
        assert not r['dispatch_authorized']
    finally:db.close()
