"""Pure policy tests; no provider calls or model-capability assertions."""
import pytest
from app.cp07_intelligence import preview,profile,PROFILES,TRANSPORT_LIMIT
from app.cp07_production_policy import normalize
from app.cp07_unified_router import RouteError,digest
from app.hf16_ai_router import MULTI_MODES,TASK_CAPABILITIES,production_allowlist

def plan(mode='FULL MULTI-AI',task='SCREENPLAY',**kw):
    allowed=production_allowlist(mode,['CLAUDE','MUSE'] if mode=='AUTO SMART PRO' else None)
    order=[p for p in ('CLAUDE','GPT','GEMINI','MUSE') if p in allowed]
    policy=normalize(mode,enabled_providers=sorted(allowed),priority=order)
    return preview(policy,task,{p:p.lower()+'-selected' for p in allowed},**kw)

@pytest.mark.parametrize('mode',MULTI_MODES)
def test_nine_modes_no_new_provider_or_model(mode):
    p=plan(mode)
    assert [r['provider'] for r in p['candidates']]==p['policy']['priority']
    assert all(r['model']==r['provider'].lower()+'-selected' for r in p['candidates'])
    assert p['requested_reasoning']=='high' and not p['dispatch_authorized']
    assert p['sha256']==digest({k:v for k,v in p.items() if k!='sha256'})

def test_all_text_tasks_explicit_profile():
    assert all(t in PROFILES for t,c in TASK_CAPABILITIES.items() if c['kind']=='TEXT')

@pytest.mark.parametrize('task,effort',[
    ('SCREENPLAY_MARKDOWN','high'),('SCREENPLAY_MAP','medium'),
    ('PACKAGE_MASTER_PLAN','high'),('PACKAGE_SCENE_DIRECTION','high'),
    ('PACKAGE_DOCUMENTS','medium'),
])
def test_native_profiles_preserve_scope(task,effort):
    p=plan(task=task)
    assert p['route']['order']==['MUSE']
    assert p['requested_reasoning']==effort
    assert p['optional_reference_budget_bytes']==0
    assert not p['dispatch_authorized']

def test_reasoning_auto_and_manual():
    assert profile('JSON_NORMALIZE')['target_reasoning']=='low'
    assert plan(task='RESEARCH_PLAN')['requested_reasoning']=='medium'
    assert plan(task='SHOT_DIRECTION')['requested_reasoning']=='high'
    assert plan(task='MIX_GAIN',reasoning='high')['requested_reasoning']=='high'
    assert all(r['reasoning_support']=='UNVERIFIED' for r in plan()['candidates'])
    with pytest.raises(RouteError,match='NOT_ROUTER_AUTHORIZED'):plan(task='JSON_NORMALIZE')

def test_muse_only_consultation_media_and_local():
    for task in ('SCENE_CONSULTATION','MEDIA_QC','VIDEO_GENERATION','FINAL_EDL'):
        p=plan(task=task);assert p['route']['order']==['MUSE']
        if task!='SCENE_CONSULTATION':
            assert p['requested_reasoning'] is None and p['optional_reference_budget_bytes']==0
    p=plan(task='EDL_RENDER');assert p['route']['order']==['LOCAL'] and p['candidates'][0]['model'] is None

def test_budget_no_mandatory_truncation_and_no_duplicate_capsule():
    assert plan(task='SCREENPLAY_PACKAGE')['optional_reference_budget_bytes']==0
    assert plan(reference_cap=2000)['optional_reference_budget_bytes']==2000
    assert plan(mandatory_bytes=TRANSPORT_LIMIT-20000)['optional_reference_budget_bytes']==2000
    p=plan(mandatory_bytes=TRANSPORT_LIMIT)
    assert p['state']=='MANDATORY_CONTEXT_TOO_LARGE' and p['optional_reference_budget_bytes']==0
    assert not p['mandatory_context_may_be_truncated']

def test_unknown_task_model_and_budget_fail_closed():
    with pytest.raises(RouteError,match='UNKNOWN_TASK'):plan(task='UNRECOGNIZED')
    with pytest.raises(RouteError,match='MODEL_SELECTION'):preview(normalize('MUSE ONLY'),'SCREENPLAY',{})
    with pytest.raises(RouteError,match='REASONING_INVALID'):plan(reasoning='extra')
    with pytest.raises(RouteError,match='BYTES_INVALID'):plan(mandatory_bytes=True)
    with pytest.raises(RouteError,match='REFERENCE_CAP'):plan(reference_cap=-1)

@pytest.mark.parametrize('mode',MULTI_MODES)
def test_master_reference_plan_profile_all_modes(mode):
    p=plan(mode,task='MASTER_REFERENCE_PLAN')
    assert p['family']=='DIRECTING' and p['requested_reasoning']=='high'
    assert p['optional_reference_budget_bytes']==68000
    assert p['route']['order']==p['policy']['priority']
    assert not p['dispatch_authorized']


@pytest.mark.parametrize('task,effort',[('UFS_CONCEPT_SELECTION','high'),('UFS_PUBLICATION_COPY','medium')])
def test_ufs_profiles_explicit_and_scoped(task,effort):
    p=plan('MUSE ONLY',task=task)
    assert p['requested_reasoning']==effort and p['optional_reference_budget_bytes']==0
    assert p['route']['order']==['MUSE'] and not p['dispatch_authorized']
