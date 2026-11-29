"""HF10 regression tests: no remote requests; fixture database only."""
import json,zipfile,io
from contextlib import closing
import pytest
from app.hf10_repair import repair_master_locks,preflight
from app.hf10_diagnostics import build
from app.production import inspect_production_zip
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

def unpack(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:return {n:z.read(n) for n in z.namelist()}

def test_master_repair_and_dry_run(tmp_path):
    db,pid,task,p,docs=setup(tmp_path)
    with closing(db):
        jobs=docs['production/image_jobs.json']['jobs']
        for j in jobs:
            if j['owner_type'] in ('storyboard','keyframe'):j['required_locked_asset_keys']=[]
        path=write_package(tmp_path/'broken.zip',p,docs);raw=path.read_bytes()
        assert preflight(db,pid,path)['ok'] is False
        fixed,changes=repair_master_locks(raw);assert len(changes)==2
        original,new=unpack(raw),unpack(fixed)
        assert all(original[n]==new[n] for n in original if n not in ('manifest.json','production/image_jobs.json'))
        target=tmp_path/'fixed.zip';target.write_bytes(fixed)
        inspect_production_zip(target)
        check=preflight(db,pid,target);assert check['ok'],check
        assert not db.proposals(pid) and not db.scenes(pid) and db.project(pid)['revision']==task['base_revision']
        assert repair_master_locks(fixed)==(fixed,[])

def test_no_invented_references(tmp_path):
    db,pid,task,p,docs=setup(tmp_path)
    with closing(db):
        for j in docs['production/image_jobs.json']['jobs']:
            if j['owner_type'] in ('storyboard','keyframe'):j.update(reference_asset_keys=[],depends_on_asset_keys=[],required_locked_asset_keys=[])
        raw=write_package(tmp_path/'missing.zip',p,docs).read_bytes()
        assert repair_master_locks(raw)==(raw,[])

def test_ambiguous_owner_rejected(tmp_path):
    db,pid,task,p,docs=setup(tmp_path)
    with closing(db):
        p['asset_slots'].append(dict(p['asset_slots'][0]));raw=write_package(tmp_path/'ambiguous.zip',p,docs).read_bytes()
        with pytest.raises(ValueError,match='AMBIGUOUS_KEYS'):repair_master_locks(raw)

def test_diagnostics_no_raw_values():
    raw=build({'paused':False},[{'category':'GPT2API','state':'FAILED','updated_at':'now','detail':'token=supersecret123 user@example.com C:\\private\\db','account_id':'ACCOUNT_PRIVATE','project_id':'PRIVATE_PROJECT'}])
    d=unpack(raw)['DIAGNOSTIC.json'].decode()
    for value in ('supersecret123','user@example.com','private\\db','ACCOUNT_PRIVATE','PRIVATE_PROJECT'):assert value not in d
