from types import SimpleNamespace
import sys
import pytest
from app import cp07_ufs_props as p,cp07_ufs_serial as serial

def row(i='PROP_CUP',desc='red cup',shot='SH1'):
    return {'id':i,'description':desc,'source_shot':shot,'input_sha256':'a'*64}

def test_preserve_first_identity():
    assert p.merge([row()],[row(desc='red cup in hand',shot='SH2')])==[row()]

def test_exact_alias_detection():
    rows=p.merge([],[row(),row('PROP_SECOND',' Red  Cup '),row('PROP_KEY','key')])
    assert p.aliases(rows)==[['PROP_CUP','PROP_SECOND']]

@pytest.mark.parametrize('change',[{'id':'CUP'},{'description':''},{'source_shot':'../outside'},{'input_sha256':'wrong'}])
def test_invalid(change):
    with pytest.raises(ValueError):p.merge([],[row()|change])

def test_registry_integrity(tmp_path):
    rows=[row()];body={'schema':p.VERSION,'project_id':'P','episode':'S01E01','owner_sha256':'owner','draft_sha256':'draft','rows':rows,'alias_groups':[],'missing_shots':[]}
    rec=dict(body,sha256=p.digest(body));receipt={'owner_sha256':'owner','draft_sha256':'draft','prop_registry_sha256':rec['sha256']}
    path=p.path_for(tmp_path,'P','S01E01');p.link.save(path,rec)
    assert p.read(tmp_path,'P','S01E01',receipt)==rec
    p.link.save(path,dict(rec,rows=[]))
    with pytest.raises(ValueError,match='CHANGED'):p.read(tmp_path,'P','S01E01',receipt)

def test_freeze_and_cross_season(tmp_path,monkeypatch):
    e1,e2='S01E01','S02E01';scenes=[{'id':'SC1','episode_id':e1},{'id':'SC2','episode_id':e2}]
    st=SimpleNamespace(path=tmp_path/'studio.db',scenes=lambda _:scenes,shots=lambda pid,sid:[{'id':'SH1'},{'id':'SH2'}])
    owner={'sha256':'owner'}
    fixture=SimpleNamespace(context_for=lambda st,pid,sh,memo:{'input_sha256':'a'*64 if sh['id']=='SH1' else 'b'*64},DirectionJournal=lambda _:SimpleNamespace(rows=lambda key:[{'state':'PASS','response':'{"props":[{"id":"PROP_CUP","description":"red cup"}]}'}] if key=='a'*64 else []),validate=lambda *_:[])
    monkeypatch.setitem(sys.modules,'app.hf16_direction',fixture)
    sha=p.freeze(st,'P',e1,owner,'draft')
    assert p.freeze(st,'P',e1,owner,'draft')==sha
    receipt={'owner_sha256':'owner','draft_sha256':'draft','prop_registry_sha256':sha}
    monkeypatch.setattr(serial,'read_receipt',lambda *a:receipt)
    rows,rec=p.previous(st,'P',e2,owner)
    assert rows==[row()] and rec['missing_shots']==['SH2']
    with pytest.raises(ValueError,match='NO_OVERWRITE'):p.freeze(st,'P',e1,owner,'different')
    monkeypatch.setattr(serial,'read_receipt',lambda *a:None)
    with pytest.raises(ValueError,match='PREDECESSOR_REQUIRED'):p.previous(st,'P',e2,owner)
