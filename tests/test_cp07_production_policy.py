"""P3 configuration persistence and fail-closed activation preview."""
import json
import pytest
from app.cp07_production_policy import StagedPolicyStore, normalize
from app.cp07_unified_router import RouteError, UnifiedTextRouter, TextEndpoint
from app.hf16_ai_router import MULTI_MODES, production_allowlist, set_policy, policy

@pytest.mark.parametrize('mode', MULTI_MODES)
def test_all_modes_saved_without_activation(tmp_path,mode):
    selected=['MUSE','CLAUDE'] if mode=='AUTO SMART PRO' else None
    order=[p for p in ('GPT','CLAUDE','GEMINI','MUSE') if p in production_allowlist(mode,selected)]
    set_policy(tmp_path,'P','MUSE ONLY')
    legacy=tmp_path/'hf16'/'P'/'ai_policy.json'
    original=legacy.read_bytes()
    store=StagedPolicyStore(tmp_path,'P')
    record=store.stage(mode,expected_revision=0,enabled_providers=selected,priority=order)
    assert record['status']=='STAGED_NOT_ACTIVE'
    assert store.load()==record
    assert store.route_preview('SCREENPLAY')['plan']['order']==order
    assert store.route_preview('FINAL_EDL')['plan']['order']==['MUSE']
    assert store.route_preview('EDL_RENDER')['plan']['order']==['LOCAL']
    assert legacy.read_bytes()==original and policy(tmp_path,'P')=='MUSE ONLY'
    assert store.activation_status()['status']=='BLOCKED'

def test_creativity_is_independent(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    for rev,level in enumerate(('FAST','PRO','CINEMA MAX')):
        record=store.stage('MUSE ONLY',expected_revision=rev,creativity=level)
        assert record['policy']['mode']=='MUSE ONLY'
        assert record['policy']['creativity']==level
    assert not (store.root/'ai_policy.json').exists()

def test_conflict_never_overwrites(tmp_path):
    a=StagedPolicyStore(tmp_path,'P')
    b=StagedPolicyStore(tmp_path,'P')
    first=a.stage('MUSE ONLY',expected_revision=0)
    with pytest.raises(RouteError,match='REVISION_CONFLICT'):
        b.stage('GPT + MUSE',expected_revision=0)
    assert b.load()==first

def test_changed_legacy_blocks_preview_and_restaging(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    first=store.stage('MUSE ONLY',expected_revision=0)
    set_policy(tmp_path,'P','MUSE ONLY')
    with pytest.raises(RouteError,match='LEGACY_POLICY_CHANGED'):
        store.route_preview('SCREENPLAY')
    with pytest.raises(RouteError,match='LEGACY_POLICY_CHANGED'):
        store.stage('GPT + MUSE',expected_revision=1)
    assert store.load()==first
    assert 'LEGACY_POLICY_CHANGED' in store.activation_status()['blockers']

def test_corrupt_policy_rejected(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    record=store.stage('MUSE ONLY',expected_revision=0)
    record['policy']['mode']='GPT + MUSE'
    store.path.write_text(json.dumps(record),encoding='utf-8')
    with pytest.raises(RouteError,match='INTEGRITY'):
        store.load()

def test_invalid_legacy_not_defaulted(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    (store.root/'ai_policy.json').write_text('{"engine":"bad"}',encoding='utf-8')
    with pytest.raises(RouteError,match='INVALID_LEGACY_POLICY'):
        store.stage('MUSE ONLY',expected_revision=0)

def test_projects_are_isolated(tmp_path):
    a=StagedPolicyStore(tmp_path,'P')
    b=StagedPolicyStore(tmp_path,'Q')
    a.stage('MUSE ONLY',expected_revision=0)
    assert b.load() is None
    b.stage('GPT + MUSE',expected_revision=0)
    assert a.load()['policy']['mode']=='MUSE ONLY'

def test_unknown_task_blocks_activation(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    store.stage('MUSE ONLY',expected_revision=0)
    def fail(*args):
        raise TimeoutError()
    router=UnifiedTextRouter(tmp_path,'P',{'MUSE':TextEndpoint('MUSE','M1','m',lambda:True,fail)})
    with pytest.raises(TimeoutError):
        router.run('R1','SCREENPLAY',{},'JSON',mode='MUSE ONLY')
    status=store.activation_status()
    assert status['unresolved_count']==1
    assert 'UNRESOLVED_UNIFIED_TASKS' in status['blockers']

def test_completed_task_integrity_checked(tmp_path):
    store=StagedPolicyStore(tmp_path,'P')
    store.stage('MUSE ONLY',expected_revision=0)
    router=UnifiedTextRouter(tmp_path,'P',{'MUSE':TextEndpoint('MUSE','M1','m',lambda:True,lambda *a:{'ok':True})})
    router.run('R1','SCREENPLAY',{},'JSON',mode='MUSE ONLY')
    assert store.activation_status()['unresolved_count']==0
    (router.root/'R1.result.json').write_text('{}',encoding='utf-8')
    assert store.activation_status()['unresolved_count']==1

@pytest.mark.parametrize('kwargs',[{'mode':'AUTO SMART PRO'},{'mode':'FULL MULTI-AI'},
                                  {'mode':'MUSE ONLY','creativity':'bad'},
                                  {'mode':'MUSE ONLY','priority':['GPT','MUSE']}])
def test_invalid_policy_rejected(kwargs):
    with pytest.raises(ValueError):
        normalize(**kwargs)
