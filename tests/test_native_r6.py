import json, zipfile
from pathlib import Path
import pytest
from PIL import Image
from app.storage import Store
from app import native
from app.bridge import import_result
from app.production import inspect_production_zip
from app.contracts import ContractError
from examples.create_demo_native_package import demo_plan,write_package

def setup(tmp_path):
    db=Store(tmp_path/'data'/'studio.db');pid=db.create_project('Film','Test native',mode='AFFILIATE',target_sec=10)
    req=tmp_path/'req.zip';rid=native.export_request(db,pid,req)
    with zipfile.ZipFile(req) as z:
        m=json.loads(z.read('manifest.json')); assert m['schema_version']=='3.0'
        assert 'START_HERE.md' in z.namelist() and 'workflow/SKILL_ROUTER.json' in z.namelist()
        assert len([x for x in z.namelist() if x.startswith('workflow/skills/')])==13
        assert json.loads(z.read('task.json'))['operation']=='CREATE_PROJECT'
    plan,docs=demo_plan(pid,rid);return db,pid,plan,docs

def candidate(db,pid,s,root):
    s,spec,refs=native.prepare(db,pid,s['slot_id'])
    j=db.save_job(pid,s['slot_id'],'AUTO_POOL','image')
    p=root/(j+'.png');Image.new('RGB',(96,96),(len(list(root.glob('*.png')))*25,80,100)).save(p)
    aid=db.register_media_asset(pid,s['owner_type'],s['owner_id'],p,s['role'])
    with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(j,pid,s['slot_id'],json.dumps({k:a['asset_id'] for k,a in refs.items()}),aid))
    db.update_job(j,'DOWNLOADED',media_path=str(p));native.select_candidate(db,pid,s['slot_id'],aid)
    return p

def test_end_to_end_logical_slots(tmp_path):
    db,pid,plan,docs=setup(tmp_path);out=write_package(tmp_path/'out.zip',plan,docs)
    m,p=inspect_production_zip(out);assert p['assets']==[]
    prop=import_result(db,out);assert db.scenes(pid)==[]
    db.apply_proposal(pid,prop);slots=native.rows(db,pid);assert len(slots)==4
    with pytest.raises(ContractError):native.prepare(db,pid,slots[0]['slot_id'])
    sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','approved script')
    with pytest.raises(ContractError):native.prepare(db,pid,slots[3]['slot_id'])
    with pytest.raises(ValueError):db.approve(pid,sc['id'],'B','not ready')
    for s in slots: candidate(db,pid,s,tmp_path)
    sh=db.shots(pid)[0];refs=native.shot_assets(db,pid,sh);assert [a['role'] for a in refs]==['first_keyframe','master','master']
    db.approve(pid,sc['id'],'B','reviewed')
    assert db.gates(db.scene(pid,sc['id']))['B']
    assert len(json.loads(db.shot(pid,sh['id'])['reference_asset_ids']))==3
    # DB survives restart and project switch.
    other=db.create_project('Other','Different');assert not native.rows(db,other)
    db.close();db=Store(tmp_path/'data'/'studio.db');assert len(native.rows(db,pid))==4
    # The existing locked asset is exported for future episodes.
    req=tmp_path/'next.zip';native.export_request(db,pid,req)
    with zipfile.ZipFile(req) as z:
        assert json.loads(z.read('task.json'))['operation']=='CONTINUE_EPISODE'
        assert len(json.loads(z.read('context/locked_assets.json')))==2
    # Tampering invalidates reference even after Gate B.
    Path(refs[0]['local_path']).write_bytes(b'changed')
    with pytest.raises(ContractError):native.shot_assets(db,pid,db.shot(pid,sh['id']))
    db.close()

@pytest.mark.parametrize('mutation',['cycle','missing_producer','wrong_owner','wrong_ref_order','bad_candidate','unknown_dialogue','wrong_duration','missing_board'])
def test_reject_bad_plan(tmp_path,mutation):
    db,pid,p,docs=setup(tmp_path);js=docs['production/image_jobs.json']['jobs']
    if mutation=='cycle':js[0]['depends_on_asset_keys']=['frame_one']
    if mutation=='missing_producer':js.pop()
    if mutation=='wrong_owner':p['asset_slots'][0]['owner_key']='shop'
    if mutation=='wrong_ref_order':p['shots'][0]['reference_asset_keys'].reverse()
    if mutation=='bad_candidate':js[0]['candidate_count']=3
    if mutation=='unknown_dialogue':p['shots'][0]['audio']['dialogue_ids']=['missing']
    if mutation=='wrong_duration':p['shots'][0]['estimated_seconds']=7
    if mutation=='missing_board':docs['production/storyboard_plan.json']['scenes'][0]['panels']=[]
    out=write_package(tmp_path/'out.zip',p,docs)
    with pytest.raises(ContractError):import_result(db,out)
    assert not db.proposals(pid);db.close()

def test_stale_request_rejected(tmp_path):
    db,pid,p,docs=setup(tmp_path);db.add_character(pid,'Other','edit after request')
    with pytest.raises(ContractError):import_result(db,write_package(tmp_path/'out.zip',p,docs))
    db.close()


def test_locked_master_text_context_keeps_registry_and_manual_zip(tmp_path):
    from app.asset_reuse import request_master_inventory,reviewed_master
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Master','A reviewed reference.')
        cid=db.add_character(pid,'An','Character DNA')
        path=tmp_path/'master.png';Image.new('RGB',(96,96),'red').save(path)
        db.register_media_asset(pid,'character',cid,path,'master')
        db.approve_master(pid,'characters',cid,str(path))
        actual=reviewed_master(db,pid,'character',cid)
        rows,files=request_master_inventory(db,pid,text_only=True)
        assert files=={} and rows==[{k:actual[k] for k in ('asset_id','owner_type','owner_id','sha256','role')}|{'storage':'LOCAL_NATIVE_REGISTRY'}]
        assert str(path) not in json.dumps(rows)
        manual,files=request_master_inventory(db,pid)
        assert files=={manual[0]['path']:path}
        assert manual[0]['sha256']==rows[0]['sha256']
        path.write_bytes(b'tampered')
        assert request_master_inventory(db,pid,text_only=True)==([], {})
    finally:db.close()
