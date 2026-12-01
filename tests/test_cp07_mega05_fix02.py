"""FIX02 focused offline regression; no live requests."""
import pytest
from app.hf14_policy import sheet_prompt
from app.hf16_legacy_recovery import refusal_recorded,permit
from app.cp07_mega05_fix02 import preflight
from app.cp07_unified_router import RouteError
from test_cp07_muse_live_acceptance import Fake

@pytest.mark.parametrize('role,prompt',[
 ('pro_character_expression','Four expressive poses of a mother bird'),
 ('pro_character_turnaround','Three full-body views in the requested layout'),
 ('pro_environment_layout','Overhead map of a nest and forest creek'),
 ('pro_environment_views','Six views of the same forest')])
def test_authored_master_prompt_unchanged(role,prompt):
    assert sheet_prompt(role,prompt,'GPT')==prompt

def test_legacy_layout_generic():
    assert 'street, counter, door and interior' not in sheet_prompt('pro_environment_layout','forest')

def test_readonly_preflight():
    c=Fake(['SESSION_OK_RECORDED','PROXY_COOLDOWN'])
    try:
        r=preflight(c,10)
        assert r['state']=='READ_ONLY_PASS' and r['paid_jobs_submitted']==0
        assert not r['remote_generation_verified'] and len(c.calls)==5
    finally:c.session.close()

def test_busy_wait_not_fake_ready():
    c=Fake(['BUSY'])
    try:assert preflight(c,10)['state']=='WAITING_OBSERVED_CAPACITY'
    finally:c.session.close()

def test_contract_failure_no_admission():
    c=Fake(['SESSION_OK_RECORDED'],'/v1/hf15/capabilities')
    try:
        with pytest.raises(RouteError,match='MUSE_PREFLIGHT_REQUIRED'):preflight(c,10)
    finally:c.session.close()

@pytest.mark.parametrize('job',[
 {'error':'REFUSED','response_json':'{}'},
 {'error':'','response_json':'{"gateway_raw":{"error":"REFUSED"}}'}])
def test_refusal_latch(tmp_path,job):
    assert refusal_recorded(job)
    assert not permit(tmp_path,'P',job)

@pytest.mark.parametrize('raw',['null','[]','"text"','{bad json'])
def test_refusal_latch_malformed_receipt(raw):
    assert refusal_recorded({'error':'REFUSED','response_json':raw})
    assert not refusal_recorded({'error':'PROXY_ERROR','response_json':raw})

def test_refusal_latch_missing_receipt():
    assert refusal_recorded({'error':'REFUSED'})
