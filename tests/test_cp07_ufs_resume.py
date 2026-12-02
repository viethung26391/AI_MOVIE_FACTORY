"""Recovery inputs are pinned; no provider is invoked by these tests."""
from types import SimpleNamespace
import pytest
from app import cp07_ufs_resume as r
from app import cp07_studio_candidate as c,cp07_ufs_choice as choice,cp07_ufs_setup as setup
from app import cp07_production_policy as policy,film_skill_recipe as recipe
from app.cp07_ufs_auto import VERSION

@pytest.fixture
def pending(tmp_path,monkeypatch):
    pol={'mode':'MUSE ONLY','enabled_providers':['MUSE'],'priority':['MUSE'],'creativity':'FAST'}
    flags={'studio_intelligence':True,'native_screenplay':False,'creative_markdown':False}
    cfg={'policy':pol,'legacy':{'engine':'GPT + MUSE','sha256':None},'runtime_flags':flags,
         'auto_fact_repair':True,'connections':{'MUSE':{'connection_id':'M1','model_id':'muse-spark'}},'ufs_auto_version':VERSION}
    saved={'recipe_id':'HH3D_US','recipe_bundle':b'fixture','recipe_inputs':{'che_do_chay':'AUTO_AZ','cong_thuc':'AUTO'}}
    project={'id':'P','idea':'Original'}
    ctx={'user_note':'Original note','project':project.copy()}
    record={'context':ctx,'config':cfg}
    monkeypatch.setattr(choice,'read_intent',lambda *_:record)
    monkeypatch.setattr(choice,'request_context',lambda p:{'user_note':p['user_note'],'project':p['project']})
    monkeypatch.setattr(choice,'verify_pending_history',lambda *a:None)
    monkeypatch.setattr(setup,'load_selection',lambda *a:saved)
    monkeypatch.setattr(recipe,'compile_research_recipe',lambda raw,rid,inputs,chosen:inputs)
    monkeypatch.setattr(policy,'legacy_snapshot',lambda *a:cfg['legacy'])
    return SimpleNamespace(path=tmp_path/'studio.db',project=lambda _:project),cfg,saved,project

def test_exact_recovery_options(pending):
    store,cfg,saved,_=pending
    opts,config=r.recovery_options(store,'P')
    assert opts==dict(saved,note='Original note',auto_fact_repair=True,auto_az=True)
    assert config==cfg
    assert r.runtime_binding(cfg)['connections']==cfg['connections']

@pytest.mark.parametrize('change,code',[('idea','INPUT_CHANGED'),('mode','CONFIG_CHANGED'),('flag','CONFIG_CHANGED'),('consent','CONSENT_CHANGED')])
def test_recovery_rejects_changes(pending,change,code):
    store,cfg,saved,project=pending
    if change=='idea':project['idea']='Different'
    if change=='mode':cfg['connections']={}
    if change=='flag':cfg['runtime_flags']['studio_intelligence']=False
    if change=='consent':saved['recipe_inputs']['che_do_chay']='STEP_REVIEW'
    with pytest.raises(ValueError,match=code):r.recovery_options(store,'P')

def test_recovery_missing_setup(pending,monkeypatch):
    store,*_=pending;monkeypatch.setattr(setup,'load_selection',lambda *_:None)
    with pytest.raises(ValueError,match='ORIGINAL_SETUP_REQUIRED'):r.recovery_options(store,'P')

def test_runtime_scope(pending,monkeypatch):
    _,cfg,*_=pending
    runtime=SimpleNamespace(policy=cfg['policy'],**cfg['runtime_flags'])
    monkeypatch.setattr(c,'connection_snapshot',lambda _:cfg['connections'])
    r.verify_runtime(cfg,runtime)
    runtime.native_screenplay=True
    with pytest.raises(ValueError,match='CONNECTION_CHANGED'):r.verify_runtime(cfg,runtime)
    runtime.native_screenplay=False
    monkeypatch.setattr(c,'connection_snapshot',lambda _: {})
    with pytest.raises(ValueError,match='CONNECTION_CHANGED'):r.verify_runtime(cfg,runtime)
