from types import SimpleNamespace
import sys
import pytest
from app import cp07_ufs_batch_run as run

@pytest.fixture
def scope(tmp_path,monkeypatch):
    manifest={'batch_id':'BATCH_'+'A'*20,'sha256':'manifest','members':[{'project_id':'P1','index':1},{'project_id':'P2','index':2}]}
    store=SimpleNamespace(path=tmp_path/'studio.db')
    runtime=SimpleNamespace(policy={'mode':'MUSE ONLY','enabled_providers':['MUSE'],'priority':['MUSE'],'creativity':'FAST'},studio_intelligence=True,native_screenplay=False,creative_markdown=False)
    config={'policy':runtime.policy,'connections':{'MUSE':{'connection_id':'M1','model_id':'muse-spark'}},'runtime_flags':{'studio_intelligence':True,'native_screenplay':False,'creative_markdown':False},'auto_fact_repair':True}
    record=run.signed({'schema':run.VERSION,'batch_sha256':'manifest','config':config,'attempts':3,'first_note':'original','authorization':'USER_OPT_IN_ENTIRE_BATCH'})
    monkeypatch.setattr(run.batch,'read_member',lambda st,pid:(manifest,manifest['members'][int(pid[-1])-1]))
    monkeypatch.setitem(sys.modules,'app.cp07_production_policy',SimpleNamespace(normalize=lambda **k:k))
    monkeypatch.setattr(run,'runtime_config',lambda rt,repair:dict(config,auto_fact_repair=repair,policy=rt.policy))
    monkeypatch.setattr(run,'proof',lambda st,pid,m,g:run.signed({'project_id':pid,'result':'verified'}))
    return store,runtime,manifest,record


def authorize(scope):
    st,rt,m,g=scope
    p=run.batch.paths(st.path.parent,m['batch_id'])/'authorization.json';run.link.save(p,g)
    return st,rt,m,g


def test_no_grant_no_automatic_authority(scope):
    st,rt,*_=scope
    assert run.admission(st,'P1',rt,True,'original') is None
    assert run.complete(st,'P1') is None


def test_exact_order_and_completion(scope):
    st,rt,m,g=authorize(scope)
    assert run.admission(st,'P1',rt,True,'original')==g
    with pytest.raises(ValueError,match='ACTIVE_MEMBER'):run.admission(st,'P2',rt,True,'')
    assert run.complete(st,'P1')['next_project_id']=='P2'
    assert run.admission(st,'P2',rt,True,'')==g
    with pytest.raises(ValueError,match='ACTIVE_MEMBER'):run.admission(st,'P1',rt,True,'original')
    assert run.complete(st,'P2')['next_project_id'] is None
    assert run.next_member(st,m,g) is None


def test_config_and_note_never_silently_change(scope):
    st,rt,m,g=authorize(scope)
    with pytest.raises(ValueError,match='NOTE_CHANGED'):run.admission(st,'P1',rt,True,'different')
    with pytest.raises(ValueError,match='RUNTIME_CHANGED'):run.admission(st,'P1',rt,False,'original')
    assert run.admission(st,'P1',rt,True,'',resume=True)==g


def test_completion_gap_and_tamper(scope):
    st,rt,m,g=authorize(scope)
    p=run.done_path(st.path.parent,m,'P2');run.link.save(p,run.proof(st,'P2',m,g))
    with pytest.raises(ValueError,match='COMPLETION_GAP'):run.next_member(st,m,g)
    p.unlink();run.complete(st,'P1')
    run.link.save(run.done_path(st.path.parent,m,'P1'),{'state':'COMPLETE'})
    with pytest.raises(ValueError,match='COMPLETION_CHANGED'):run.next_member(st,m,g)


def test_missing_output_never_commits(scope,monkeypatch):
    st,rt,m,g=authorize(scope)
    def fail(*a):raise ValueError('missing thumbnail')
    monkeypatch.setattr(run,'proof',fail)
    with pytest.raises(ValueError,match='missing thumbnail'):run.complete(st,'P1')
    assert not run.done_path(st.path.parent,m,'P1').exists()
    assert run.next_member(st,m,g)=='P1'


def test_grant_hash_tamper(scope):
    st,rt,m,g=authorize(scope);p=run.batch.paths(st.path.parent,m['batch_id'])/'authorization.json'
    bad=dict(g,attempts=30);run.link.save(p,bad)
    with pytest.raises(ValueError,match='GRANT_CHANGED'):run.read_grant(st,'P1')
