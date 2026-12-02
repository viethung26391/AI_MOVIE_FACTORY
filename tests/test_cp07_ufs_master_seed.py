"""Actual Store integration regressions; no provider calls."""
from pathlib import Path
from PIL import Image
import pytest
from app.storage import Store
from app import cp07_ufs_master_seed as s,cp07_ufs_setup as setup,film_skill_recipe as r
from app.cp07_studio_candidate import ensure_fresh
from app.asset_reuse import reviewed_master
from app.dialogue_r7 import voice_profiles

@pytest.fixture
def source(tmp_path):
    store=Store(tmp_path/'studio.db')
    pid=store.create_project('Original','A character and an environment.')
    c=store.add_character(pid,'An','Locked character description')
    e=store.add_environment(pid,'House','Locked environment description')
    for typ,table,oid in [('character','characters',c),('environment','environments',e)]:
        p=tmp_path/(oid+'.png');Image.new('RGB',(32,32),'red').save(p)
        store.register_media_asset(pid,typ,oid,p,'master')
        store.approve_master(pid,table,oid,str(p))
    with store.transaction():
        store.db.execute('INSERT INTO r7_voice VALUES(?,?,?)',(pid,c,'{"f0_target_hz":130}'))
    try:yield store,pid,c,e
    finally:store.close()

def selected(source):
    st,pid,c,e=source
    return s.normalize_selection(st,'LATMAT_VN',[(pid,'character',c),(pid,'environment',e)])

def prepared(rows):
    return {'bundle_sha256':r.BUNDLE_SHA,'recipe_id':'LATMAT_VN','recipe_inputs':{'dna_refs':rows}}

def test_create_and_verify_actual_registry(source,monkeypatch):
    st,old,c,e=source;before=st.project(old);rows=selected(source)
    original=reviewed_master(st,old,'character',c)
    p=prepared(rows)
    new=st.create_project('New','New story',ufs_setup=p)
    s.verify_initial_registry(st,new,rows)
    monkeypatch.setattr(setup,'load_selection',lambda home,pid:p)
    ensure_fresh(st,new)
    copied=reviewed_master(st,new,'character','CHAR_001')
    assert copied['sha256']==original['sha256'] and copied['local_path']!=original['local_path']
    assert copied['source_asset_key']==original['asset_id']
    assert voice_profiles(st,new)=={'CHAR_001':{'f0_target_hz':130}}
    assert st.project(old)==before and reviewed_master(st,old,'character',c)==original
    Path(copied['local_path']).write_bytes(b'changed')
    with pytest.raises(ValueError,match='UFS_SEED_FILE_CHANGED'):ensure_fresh(st,new)

def test_source_revision_change_rolls_back_project(source):
    st,old,c,e=source;rows=selected(source)
    st.approve_master(old,'characters',c,st.characters(old)[0]['master_path'])
    before=st.projects()
    with pytest.raises(ValueError,match='UFS_SEED_SOURCE_CHANGED'):
        st.create_project('New','New story',ufs_setup=prepared(rows))
    assert st.projects()==before

def test_avatar_and_duplicate_constraints(source):
    st,pid,c,e=source
    with pytest.raises(ValueError,match='AVATAR_TYPE'):s.normalize_selection(st,'HH3D_US',[(pid,'environment',e)])
    with pytest.raises(ValueError,match='DUPLICATE'):s.normalize_selection(st,'LATMAT_VN',[(pid,'character',c)]*2)
