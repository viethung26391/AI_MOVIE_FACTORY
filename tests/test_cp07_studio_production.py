"""Actual native import and R8 master/film admission with synthetic endpoints."""
import json
import pytest
from app.storage import Store
from app import gpt_gateway_link as link,hf14_policy as hp,hf16_fix01j as j,r8_engine as engine
from app.bridge import import_result
from app.cp07_studio_candidate import execute,current_path,authorize_production,verified_draft
from app.cp07_unified_router import RouteError
from app.contracts import ContractError
from test_cp07_studio_candidate import Muse,runtime
from test_r8_engine import FakeMuse,pump

@pytest.fixture
def candidate(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Fiction','A fictional magic watch.',language='en-US')
        m=Muse(tmp_path,pid);rt=runtime(tmp_path,pid,m);out=execute(db,pid,rt)
        assert out['state']=='DRAFT_READY',out
        yield db,pid,rt,out
    finally:db.close()

def apply(db,pid,rec,source='MUSE2API'):
    prop=import_result(db,rec['result_path'],source,expected_pid=pid,repair_episode=True)
    db.apply_proposal(pid,prop)
    link.save(current_path(db.path.parent,pid),dict(rec,state='IMPORTED'))
    return prop

def approve(db,pid,prop):
    _,sha,_=hp.screenplay(db,pid,prop)
    link.save(db.path.parent/'hf14'/pid/'script_review.json',{'proposal':prop,'sha256':sha})

def test_real_import_and_master_engine(tmp_path,candidate):
    db,pid,rt,rec=candidate
    prop=apply(db,pid,rec)
    with pytest.raises(RouteError,match='SCRIPT_APPROVAL_REQUIRED'):authorize_production(db,pid,rt,'master')
    approve(db,pid,prop)
    with pytest.raises(RouteError,match='RUNTIME_SESSION_REQUIRED'):engine.Engine(db,tmp_path,pid,'','master',FakeMuse())
    cl=FakeMuse()
    e=engine.Engine(db,tmp_path,pid,'','master',cl,production_runtime=rt)
    assert pump(e)[0]=='COMPLETE'
    assert len(cl.calls)>0

def test_film_requires_cp06_and_bound_endpoints(tmp_path,candidate):
    db,pid,rt,rec=candidate;prop=apply(db,pid,rec);approve(db,pid,prop)
    with pytest.raises(RouteError,match='SCRIPT_FIRST_REQUIRED'):
        engine.Engine(db,tmp_path,pid,'','film',FakeMuse(),production_runtime=rt,allow_refs=True)
    j.configure(tmp_path,pid,{'enabled':True,'auto_muse_qc':True,'unattended':True})
    with pytest.raises(ValueError,match='MEDIA_QC'):
        engine.Engine(db,tmp_path,pid,'','film',FakeMuse(),production_runtime=rt)
    e=engine.Engine(db,tmp_path,pid,'','film',FakeMuse(),production_runtime=rt,allow_refs=True)
    assert e.direction_gpt.mode=='MUSE ONLY' and e.post_endpoint.policy['mode']=='MUSE ONLY'
    assert not e.client.calls

def test_wrong_source_and_hash_refused(tmp_path,candidate):
    db,pid,rt,rec=candidate
    with pytest.raises(ContractError,match='CP07'):
        import_result(db,rec['result_path'],'GPT2API',expected_pid=pid)
    assert not db.proposals(pid)
    from pathlib import Path
    p=Path(rec['result_path']);p.write_bytes(p.read_bytes()+b'changed')
    with pytest.raises(RouteError,match='DRAFT_HASH'):verified_draft(tmp_path,pid)

def test_changed_runtime_refused(tmp_path,candidate):
    db,pid,rt,rec=candidate;prop=apply(db,pid,rec);approve(db,pid,prop)
    other=runtime(tmp_path,pid,Muse(tmp_path,pid),'M2')
    with pytest.raises(RouteError,match='CONNECTION_OR_POLICY_CHANGED'):authorize_production(db,pid,other,'master')


def test_readonly_admission_keeps_strict_engine_qc_gate(tmp_path,candidate):
    from app.cp07_studio_candidate import verify_production_inputs
    from app.cp07_system_preflight import enable_authorized_qc
    db,pid,rt,rec=candidate
    prop=apply(db,pid,rec)
    with pytest.raises(RouteError,match='SCRIPT_APPROVAL_REQUIRED'):
        verify_production_inputs(db,pid,rt,'film')
    approve(db,pid,prop)
    cfg=j.settings(tmp_path,pid)
    assert verify_production_inputs(db,pid,rt,'film') is rt
    assert j.settings(tmp_path,pid)==cfg
    with pytest.raises(RouteError,match='SCRIPT_FIRST_REQUIRED'):
        authorize_production(db,pid,rt,'film')
    enable_authorized_qc(tmp_path,pid,cfg)
    assert authorize_production(db,pid,rt,'film') is rt
