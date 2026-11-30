"""Lossless local partition candidates on real 80-episode Store fixtures."""
import pytest
from app.cp07_series_memory import snapshot
from app.cp07_series_partition import manifest,pack,assert_current,PLAN
from app.cp07_unified_router import RouteError,digest
from app.cp07_adaptive_capsule import size
from test_cp07_series_memory import series

def options(**kw):
    out=dict(required_episodes=['S01E01'],task='SHOT_DIRECTION',
             context={'locked_dialogue':['Đừng đi!']},instruction='Preserve the screenplay.')
    out.update(kw);return out

def make_plan(m,groups=None):
    return {'schema':PLAN,'manifest_sha256':m['sha256'],'reason':'Separate intact source units.',
            'groups':groups if groups is not None else [[u['unit_id']] for u in m['units']]}

def test_exact_mandatory_coverage_and_reconstruction(series):
    db,pid,_=series;s=snapshot(db.path,pid);kw=options()
    m=manifest(s,'S01E80',**kw);plan=make_plan(m)
    parts,r=pack(s,'S01E80',plan,**kw)
    assert m['required_episode_ids']==['S01E01','S01E79','S01E80']
    units=[u for p in parts for u in p['units']]
    assert len(units)==6
    for ep in m['required_episode_ids']:
        head=next(u for u in units if u['episode_id']==ep and u['kind']=='EPISODE_HEADER')
        scenes={u['value']['id']:u['value'] for u in units if u['episode_id']==ep and u['kind']=='SCENE'}
        assert dict(head['value'],scenes=[scenes[x] for x in head['scene_ids']])==s['episodes'][ep]
    assert len(parts[0]['common']['episode_index'])==80
    assert parts[0]['original_task']['caller_context']==kw['context']
    assert parts[0]['original_task']['target_instruction']==kw['instruction']
    assert all(x['body_bytes']==size(p) and x['body_sha256']==digest(p) for p,x in zip(parts,r['parts']))
    assert all(not p['dispatch_authorized'] for p in parts)
    assert r['approval_state']=='SUPPLIED_PLAN_NOT_AI_APPROVAL_VERIFIED'
    assert assert_current(db.path,pid,parts,r,plan,episode_id='S01E80',**kw)

@pytest.mark.parametrize('kind',['missing','duplicate','foreign','empty'])
def test_bad_plan_rejected(series,kind):
    db,pid,_=series;s=snapshot(db.path,pid);kw=options()
    m=manifest(s,'S01E80',**kw);plan=make_plan(m)
    if kind=='missing':plan['groups'].pop()
    if kind=='duplicate':plan['groups'].append(plan['groups'][0])
    if kind=='foreign':plan['groups'][0]=['S01E70/HEADER']
    if kind=='empty':plan['groups'].append([])
    with pytest.raises(RouteError,match='PARTITION_'):pack(s,'S01E80',plan,**kw)

def test_exact_size_and_group_overflow(series):
    db,pid,_=series;s=snapshot(db.path,pid);kw=options()
    m=manifest(s,'S01E80',**kw)
    parts,_=pack(s,'S01E80',make_plan(m),**kw)
    limit=max(size(p) for p in parts)
    small=options(limit=limit)
    m2=manifest(s,'S01E80',**small)
    parts,r=pack(s,'S01E80',make_plan(m2),**small)
    assert max(size(p) for p in parts)==limit
    with pytest.raises(ValueError,match='PARTITION_GROUP_TOO_LARGE'):
        pack(s,'S01E80',make_plan(m2,[[x['unit_id'] for x in m2['units']]]),**small)
    tiny=options(limit=100)
    m3=manifest(s,'S01E80',**tiny)
    with pytest.raises(RouteError,match='ATOMIC_UNIT_TOO_LARGE'):
        pack(s,'S01E80',make_plan(m3),**tiny)

def test_stale_plan_and_candidate_rejected(series):
    db,pid,ids=series;s=snapshot(db.path,pid);kw=options()
    m=manifest(s,'S01E80',**kw);plan=make_plan(m)
    parts,r=pack(s,'S01E80',plan,**kw)
    parts[-1]['units'][0]['value']['script']='tampered'
    with pytest.raises(RouteError,match='CANDIDATE_CHANGED'):
        assert_current(db.path,pid,parts,r,plan,episode_id='S01E80',**kw)
    db.revise_scene(pid,ids[-1][0],'Edited','New script',60)
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):
        assert_current(db.path,pid,parts,r,plan,episode_id='S01E80',**kw)
    with pytest.raises(RouteError,match='PLAN_BINDING'):
        pack(snapshot(db.path,pid),'S01E80',plan,**kw)

def test_instruction_and_budget_bound_to_plan(series):
    db,pid,_=series;s=snapshot(db.path,pid);kw=options()
    plan=make_plan(manifest(s,'S01E80',**kw))
    with pytest.raises(RouteError,match='PLAN_BINDING'):
        pack(s,'S01E80',plan,**options(instruction='Changed instruction'))
    with pytest.raises(RouteError,match='PLAN_BINDING'):
        pack(s,'S01E80',plan,**options(limit=100000))
