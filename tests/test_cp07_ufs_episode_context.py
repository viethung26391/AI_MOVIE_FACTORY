import pytest
from app import cp07_ufs_episode_context as c

E1='S01E01';E2='S01E02';E3='S02E01'

@pytest.mark.parametrize('current,configured,expected,previous',[(E1,[],[],None),(E2,[],[E1],E1),(E3,[],[E2],E2),(E3,[E1],[E1,E2],E2),(E3,[E2],[E2],E2)])
def test_dependencies(current,configured,expected,previous):
    assert c.dependencies([E3,E1,E2],current,configured)==(expected,previous)

def test_missing_scope():
    with pytest.raises(ValueError,match='TARGET_MISSING'):c.dependencies([E1],E2,[])
    with pytest.raises(ValueError,match='DEPENDENCY_MISSING'):c.dependencies([E1],E1,[E2])

@pytest.fixture
def evidence(monkeypatch):
    receipt={'owner_sha256':'owner','sha256':'receipt','delivery_sha256':'delivery','draft_sha256':'picture','render_revision':12,'completion':'COMPLETE_WITH_NOTES'}
    observed={'state':'RECORDED_CP06_REVIEW_SOURCE_MATCHED','picture_sha256':'picture','render_revision':12,'revision':14,'muse_status':'REPAIR'}
    source={'episodes':{E2:{'recorded_cp06_evidence':observed}}}
    monkeypatch.setattr(c,'read_receipt',lambda *_:receipt)
    return receipt,observed,source

def test_first_never_reads_receipt(monkeypatch):
    monkeypatch.setattr(c,'read_receipt',lambda *_:pytest.fail('unexpected read'))
    assert c.predecessor_context(None,'P','owner',{},E1,None)['state']=='FIRST_EPISODE'

def test_cross_season_verified_note(evidence):
    receipt,observed,source=evidence
    got=c.predecessor_context(None,'P','owner',source,E3,E2)
    assert got['previous_episode_id']==E2 and got['receipt_sha256']=='receipt'
    assert got['completion']=='COMPLETE_WITH_NOTES'
    observed['revision']=30
    assert c.predecessor_context(None,'P','owner',source,E3,E2)==got

def test_uncertain_review_is_not_pass(evidence):
    _,observed,source=evidence;observed['state']='REMOTE_REVIEW_NOT_COMPLETED'
    got=c.predecessor_context(None,'P','owner',source,E3,E2)
    assert got['recorded_review_state']=='REMOTE_REVIEW_NOT_COMPLETED'
    assert got['completion']=='COMPLETE_WITH_NOTES'

@pytest.mark.parametrize('key,value',[('picture_sha256','other'),('render_revision',13)])
def test_mismatched_evidence(evidence,key,value):
    _,observed,source=evidence;observed[key]=value
    with pytest.raises(ValueError,match='PREDECESSOR_CHANGED'):c.predecessor_context(None,'P','owner',source,E3,E2)

def test_wrong_owner_or_absent_receipt(evidence,monkeypatch):
    _,_,source=evidence
    with pytest.raises(ValueError,match='PREDECESSOR_REQUIRED'):c.predecessor_context(None,'P','other',source,E3,E2)
    monkeypatch.setattr(c,'read_receipt',lambda *_:None)
    with pytest.raises(ValueError,match='PREDECESSOR_REQUIRED'):c.predecessor_context(None,'P','owner',source,E3,E2)

def test_missing_observation_scope(evidence):
    with pytest.raises(ValueError,match='EVIDENCE_SCOPE'):c.predecessor_context(None,'P','owner',{},E3,E2)
