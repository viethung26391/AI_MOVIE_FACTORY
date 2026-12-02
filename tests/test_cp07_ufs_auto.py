import pytest
from app import cp07_ufs_auto as a,cp07_ufs_auto_master as m

def test_explicit_mode_only():
    assert not a.requested({})
    assert a.requested({'che_do_chay':'AUTO_AZ'})
    assert not a.requested({'che_do_chay':'STEP_REVIEW'})
    with pytest.raises(ValueError,match='RUN_MODE'):a.requested({'che_do_chay':'unknown'})

def test_historical_owner_not_automatically_authorized():
    owner={'ufs_recipe_plan':{'preview':{'recipe_inputs':{'che_do_chay':'AUTO_AZ'}}}}
    assert not a.enabled(owner)
    owner['ufs_auto_version']=a.VERSION
    assert a.enabled(owner)
    owner['ufs_recipe_plan']['preview']['recipe_inputs']['che_do_chay']='STEP_REVIEW'
    assert not a.enabled(owner)

@pytest.mark.parametrize('verdict',['USE','REPAIR','UNCERTAIN'])
def test_review_exact_decision(verdict):
    value={'candidate_sha256':'a'*64,'decision':verdict,'reason':'Observed evidence'}
    assert m.validate_report(value,'a'*64)==value

@pytest.mark.parametrize('change',[{'candidate_sha256':'b'*64},{'decision':'PASS'},{'reason':''},{'human_approved':True}])
def test_review_rejects_invalid_or_fake_human_approval(change):
    value={'candidate_sha256':'a'*64,'decision':'USE','reason':'Observed evidence'}|change
    with pytest.raises(ValueError,match='MASTER_REVIEW_SCHEMA'):m.validate_report(value,'a'*64)
