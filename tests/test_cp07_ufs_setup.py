"""Local Skill First selection integrity, no provider."""
import pytest
from app import cp07_ufs_setup as s, film_skill_recipe as r

def test_setup_round_trip_and_locked_selection(tmp_path,monkeypatch):
    raw=b'fixture only'
    monkeypatch.setattr(r,'audit_bundle',lambda raw:{'library_data':{}})
    monkeypatch.setattr(r,'preview_selection',lambda *a:None)
    monkeypatch.setattr(r,'catalog_choice',lambda *a:None)
    monkeypatch.setattr(r,'read_pinned_bundle',lambda p:p.read_bytes())
    prepared=s.prepare(tmp_path,raw,'GENERAL_FILM',{})
    s.save_selection(tmp_path,'P',prepared)
    assert s.load_selection(tmp_path,'P')=={'recipe_bundle':raw,'recipe_id':'GENERAL_FILM','recipe_inputs':{}}
    assert s.load_selection(tmp_path,'OTHER') is None
    with pytest.raises(ValueError,match='ALREADY_LOCKED'):s.save_selection(tmp_path,'P',prepared)
    rec=s.link.load(s.selection_path(tmp_path,'P'));rec['recipe_id']='HH3D_US'
    s.link.save(s.selection_path(tmp_path,'P'),rec)
    with pytest.raises(ValueError,match='INTEGRITY'):s.load_selection(tmp_path,'P')

def test_setup_refuses_changed_cache(tmp_path,monkeypatch):
    monkeypatch.setattr(r,'audit_bundle',lambda raw:{'library_data':{}})
    monkeypatch.setattr(r,'preview_selection',lambda *a:None)
    monkeypatch.setattr(r,'catalog_choice',lambda *a:None)
    monkeypatch.setattr(r,'read_pinned_bundle',lambda p:p.read_bytes())
    s.prepare(tmp_path,b'one','GENERAL_FILM',{})
    with pytest.raises(ValueError,match='CACHE_CHANGED'):s.prepare(tmp_path,b'two','GENERAL_FILM',{})


def test_descriptor_creative_fields_validate():
    data={'recipes':{'LATMAT_VN':{'o_nhap':[{'id':'vung_giong','kieu':'chon_nhanh','lua_chon':['AUTO','Nam']},
        {'id':'lich_chieu','kieu':'schedule','lua_chon':[]}]}}}
    s.validate_creative_fields(data,'LATMAT_VN',{'vung_giong':'Nam','lich_chieu':'E01 = 20:00'})
    with pytest.raises(ValueError,match='INVALID_CHOICE'):s.validate_creative_fields(data,'LATMAT_VN',{'vung_giong':'invalid'})
    with pytest.raises(ValueError,match='UNKNOWN_FIELD'):s.validate_creative_fields(data,'LATMAT_VN',{'audio_mode':'dialogue'})
    with pytest.raises(ValueError,match='INVALID_TEXT'):s.validate_creative_fields(data,'LATMAT_VN',{'lich_chieu':['20:00']})


def test_setup_write_failure_rolls_back_new_project(tmp_path,monkeypatch):
    from app.storage import Store
    store=Store(tmp_path/'studio.db')
    def fail(*a):raise OSError('fixture')
    monkeypatch.setattr(s,'save_selection',fail)
    try:
        with pytest.raises(OSError):store.create_project('Test','Idea',ufs_setup={'recipe_id':'GENERAL_FILM','recipe_inputs':{},'fixture':True})
        assert store.projects()==[]
        assert store.many('SELECT * FROM events WHERE kind=?',('PROJECT_CREATED',))==[]
    finally:store.close()
