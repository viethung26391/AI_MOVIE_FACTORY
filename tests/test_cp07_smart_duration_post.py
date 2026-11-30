"""CP07 P2A: request-scoped timing and measured draft evidence, offline."""
import json,zipfile
from types import SimpleNamespace
import pytest
from app import cp07_smart_duration as sd,hf12_director as d,hf16_fix01j as j,hf15_render as r
from app import cp07_studio_candidate as candidate,gpt_gateway_link as link
from test_hf12_director import sample,plan

def smart(mode='AUTO SMART',**kwargs):
    inv=sample();inv['smart_duration_policy']=sd.policy(30,mode,**kwargs)
    return inv

@pytest.mark.parametrize('validator',[d.validate_edit,j.validate_edit])
def test_auto_advisory_and_legacy(validator):
    inv=smart();p=plan(inv);p['clips'][0]['out_ms']=5000
    assert validator(inv,p)[2]==27000
    inv.pop('smart_duration_policy')
    with pytest.raises(ValueError):validator(inv,p)

@pytest.mark.parametrize('validator',[d.validate_edit,j.validate_edit])
def test_explicit_range_and_best_effort(validator):
    inv=smart('FLEXIBLE',min_seconds=28,max_seconds=35);p=plan(inv)
    p['clips'][0]['out_ms']=5000
    with pytest.raises(ValueError,match='SMART_DURATION_FINAL_RANGE'):validator(inv,p)
    inv['p1_best_effort']=True
    assert validator(inv,p)[2]==27000

@pytest.mark.parametrize('validator',[d.validate_edit,j.validate_edit])
def test_dialogue_still_protected(validator):
    inv=smart();p=plan(inv)
    inv['shots'][0].update(locked_dialogue=[{}],aligned_dialogue=[{'start_ms':1000,'end_ms':7500}])
    p['clips'][0]['out_ms']=5000
    with pytest.raises(ValueError):validator(inv,p)

def test_measured_notes_are_not_qc():
    inv=smart('FIXED',tolerance_seconds=1);rec={'duration_ms':31001,'warnings':[]}
    assert sd.record_measured(inv,rec)['status']=='OUTSIDE_RANGE'
    assert len(rec['warnings'])==1
    sd.record_measured(inv,rec);assert len(rec['warnings'])==1
    assert sd.record_measured(smart(),{'duration_ms':25000})['status']=='ADVISORY'
    assert sd.record_measured(sample(),{'duration_ms':25000}) is None
    assert sd.record_measured(inv,{'duration_ms':30000})['status']=='IN_RANGE'

def test_director_instructions():
    req=d.director_request(smart())
    assert 'pacing preference' in req['instructions']
    assert 'Aim at target_ms' not in req['instructions']

def test_imported_policy_is_bound_not_settings(tmp_path,monkeypatch):
    store=SimpleNamespace(path=tmp_path/'store.db');marker=tmp_path/'owner.json'
    monkeypatch.setattr(candidate,'owner_path',lambda *a:marker)
    assert sd.imported_policy(store,'P') is None
    marker.touch();req=tmp_path/'REQUEST.zip';v=sd.policy(30,'FLEXIBLE',min_seconds=25,max_seconds=35)
    with zipfile.ZipFile(req,'w') as z:z.writestr('task.json',json.dumps({'smart_duration_policy':v}))
    rec={'state':'IMPORTED','request_path':str(req),'request_sha256':link.sha(req.read_bytes())}
    monkeypatch.setattr(candidate,'verified_checkpoint',lambda *a:({},rec))
    monkeypatch.setattr(candidate,'verified_draft',lambda *a:({},rec))
    assert sd.imported_policy(store,'P')==v
    req.write_bytes(b'changed')
    with pytest.raises(ValueError,match='REQUEST_HASH'):sd.imported_policy(store,'P')
    rec['state']='DRAFT_READY';assert sd.imported_policy(store,'P') is None

def test_frame_prepare_does_not_force_target(monkeypatch):
    from fractions import Fraction
    monkeypatch.setattr(r,'probe_frames',lambda path:(Fraction(25),250,160,240))
    inv=smart();p=plan(inv);p['clips'][0]['out_ms']=5000
    assert r.prepare(inv,p,mode='STRICT')[-1]==27000
    inv=smart('FIXED',tolerance_seconds=1)
    with pytest.raises(ValueError,match='SMART_DURATION_FINAL_RANGE'):r.prepare(inv,p,mode='AI_RECOMMENDED')
