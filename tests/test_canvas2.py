from pathlib import Path
import json
import pytest
from PIL import Image
from app.canvas_actions import zoom_target,approve_master_image,master_record
from app.storage import Store
from app import canvas_model,native
from app.bridge import import_result
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

def test_zoom_recovers_from_fit_outside_bounds():
    assert zoom_target(12)==3
    assert zoom_target(.001)==.1
    assert zoom_target(zoom_target(12),1/1.15)<3
    assert zoom_target(zoom_target(.001),1.15)>.1
    assert zoom_target(3,1.15)==3
    assert zoom_target(.1,.5)==.1
    assert zoom_target(float('nan'))==1

def img(tmp,name='a.webp',color='orange'):
    p=tmp/name;Image.new('RGB',(160,100),color).save(p);return p

def test_legacy_approval_uses_actual_gallery_when_path_blank(tmp_path):
    db=Store(tmp_path/'db');pid=db.create_project('P','I');sid=db.add_environment(pid,'Sân','Mô tả');p=img(tmp_path)
    aid=db.register_media_asset(pid,'environment',sid,p)
    assert db.environments(pid)[0]['master_path']==''
    assert approve_master_image(db,pid,'environments',sid,aid,'')=='legacy'
    assert db.environments(pid)[0]['master_path']==str(p) and db.environments(pid)[0]['status']=='APPROVED'
    assert db.asset(pid,aid)['approved']==1
    rev=db.project(pid)['revision'];assert approve_master_image(db,pid,'environments',sid,aid,'')=='already';assert db.project(pid)['revision']==rev
    db.close()

def test_wrong_owner_hash_or_corrupt_rejected(tmp_path):
    db=Store(tmp_path/'db');pid=db.create_project('P','I');sid=db.add_environment(pid,'Sân','Mô tả');other=db.add_environment(pid,'Khác','Mô tả');p=img(tmp_path);aid=db.register_media_asset(pid,'environment',sid,p)
    with pytest.raises(ValueError,match='không thuộc'):approve_master_image(db,pid,'environments',other,aid)
    img(tmp_path,color='green')
    with pytest.raises(ValueError,match='SHA-256'):approve_master_image(db,pid,'environments',sid,aid)
    p.write_bytes(b'not image')
    with pytest.raises(OSError):approve_master_image(db,pid,'environments',other,path=str(p))
    assert all(x['status']=='DRAFT' for x in db.environments(pid));db.close()

def test_native_candidate_locks_and_no_silent_replacement(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    slot=next(s for s in native.rows(db,pid) if s['role']=='master' and s['owner_type']=='character');owner=slot['owner_id'];a=img(tmp_path,'native.png');aid=db.register_media_asset(pid,'character',owner,a)
    job=db.save_job(pid,slot['slot_id'],'AUTO_POOL','image')
    with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(job,pid,slot['slot_id'],'{}',aid))
    assert approve_master_image(db,pid,'characters',owner,aid)=='native'
    assert native.resolve(db,pid,slot['slot_id'])['asset_id']==aid
    b=img(tmp_path,'other.png','blue');bid=db.register_media_asset(pid,'character',owner,b)
    with pytest.raises(ValueError,match='đã khóa'):approve_master_image(db,pid,'characters',owner,bid)
    assert native.resolve(db,pid,slot['slot_id'])['asset_id']==aid;db.close()

def test_legacy_approved_master_reuses_without_forging_native_provenance(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    slot=next(s for s in native.rows(db,pid) if s['role']=='master' and s['owner_type']=='environment');owner=slot['owner_id'];a=img(tmp_path);aid=db.register_media_asset(pid,'environment',owner,a)
    assert approve_master_image(db,pid,'environments',owner,aid)=='reused'
    assert native.resolve(db,pid,slot['slot_id'])['asset_id']==aid
    assert not db.one('SELECT 1 FROM native_attempts WHERE slot_id=?',(slot['slot_id'],));db.close()

def test_graph_previews_actual_assets_without_master_path(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    sc=db.scenes(pid)[0];sh=db.shots(pid)[0];eid=sc['environment_id'];a=img(tmp_path);db.register_media_asset(pid,'environment',eid,a);b=img(tmp_path,'key.png','red');db.register_media_asset(pid,'keyframe',sh['id'],b)
    ns,es=canvas_model.graph(db,pid,sc['episode_id'],sc['id']);by={n['id']:n for n in ns};assert by[eid]['path']==str(a);assert by[sh['id']]['preview_path']==str(b);assert by[sh['id']]['duration']==sh['duration_sec'];assert (eid,sc['id']) in es
    db.close()
