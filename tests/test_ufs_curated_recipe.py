"""Pure recipe selection and scoped reference tests. No production authority."""
import pytest
from app import film_skill_recipe as r
from test_film_skill_recipe import descriptor


def library():
    d=descriptor()['library_data']
    d['phimbo_drama_engines']=list(r.DRAMA_CRAFT)
    return d


@pytest.mark.parametrize('recipe,inputs,key',[
    ('HH3D_US',{'nhom_concept':'A','cong_thuc':'WIN_01'},'WIN_01'),
    ('LATMAT_VN',{'motif':'C'},'C'),
    ('PHIMBO_VN',{'drama_engine':'Công sức và ranh giới'},'Công sức và ranh giới')])
def test_explicit_selection_returns_substantive_craft(recipe,inputs,key):
    got=r.catalog_choice(recipe,library(),inputs)
    assert got['state']=='USER_SELECTED' and got['selected']['id']==key
    assert len(got['selected']['guidance'])>60 and got['choices']==[]


def test_missing_choice_uses_filtered_proposal_not_preset():
    got=r.catalog_choice('HH3D_US',library(),{'nhom_concept':'B'})
    assert got['state']=='AI_PROPOSAL_REQUIRED' and got['selected'] is None
    assert [x['id'] for x in got['choices']]==library()['hh3d_concept_map']['B']
    assert r.catalog_choice('GENERAL_FILM',library(),{})['state']=='NOT_APPLICABLE'


@pytest.mark.parametrize('recipe,inputs',[
    ('HH3D_US',{'nhom_concept':'A','cong_thuc':'WIN_12'}),
    ('HH3D_US',{'nhom_concept':'Z'}),
    ('HH3D_US',{'cong_thuc':['WIN_01','WIN_02']}),
    ('LATMAT_VN',{'motif':'Z'}),
    ('PHIMBO_VN',{'drama_engine':'unknown'})])
def test_invalid_specialized_selection_rejected(recipe,inputs):
    with pytest.raises(ValueError,match='RECIPE_'):
        r.catalog_choice(recipe,library(),inputs)


def test_catalog_drift_not_silently_mapped_by_position():
    d=library();d['phimbo_drama_engines'][0]='different'
    with pytest.raises(ValueError,match='CURATED_CATALOG_MISMATCH'):
        r.catalog_choice('PHIMBO_VN',d,{})


def test_each_recipe_has_distinct_guide_for_every_stage():
    assert set(r.SPECIALIZED)==r.A_IDS
    assert all(set(v)==r.STAGE_IDS for v in r.SPECIALIZED.values())
    for stage in r.STAGE_IDS:
        assert len({v[stage][0] for v in r.SPECIALIZED.values()})==4
        assert len({v[stage][1] for v in r.SPECIALIZED.values()})==4
    assert len({r.digest(v) for v in r.EXTRA_DEPENDENCIES.values()})==4


def stage_plan(selected=True):
    p={'schema':'UFS_RESEARCH_RECIPE_PLAN_V1','version':r.CRAFT_VERSION,'status':'UNBOUND_RESEARCH_PLAN',
       'recipe_id':'HH3D_US','dispatch_authorized':False,
       'catalog_selection':r.catalog_choice('HH3D_US',library(),{'cong_thuc':'WIN_01'} if selected else {}),
       'stages':{s:{'stage':s,'guidance_en':g[0],'binding_status':r.UNBOUND,'dispatch_authorized':False}
                 for s,g in r.SPECIALIZED['HH3D_US'].items()}}
    return dict(p,sha256=r.digest(p))


def test_stage_reference_only_selected_stage_and_choice():
    p=stage_plan();out=r.stage_reference(p,'video')
    assert out['contract']==p['stages']['video'] and out['dispatch_authorized'] is False
    assert out['specialization']['id']=='WIN_01' and 'stages' not in out
    assert 'WIN_02' not in str(out) and 'script_review' not in str(out)
    out['contract']['stage']='changed'
    assert p['stages']['video']['stage']=='video'


def test_unresolved_choice_only_available_to_concept():
    p=stage_plan(False)
    out=r.stage_reference(p,'concept')
    assert len(out['specialization']['choices'])==12
    with pytest.raises(ValueError,match='PROPOSAL_NOT_RESOLVED'):
        r.stage_reference(p,'video')


def test_modified_plan_rejected():
    p=stage_plan();p['stages']['video']['guidance_en']='changed'
    with pytest.raises(ValueError,match='PLAN_HASH'):
        r.stage_reference(p,'video')


def test_no_fake_authority_even_if_plan_rehashed():
    p=stage_plan();p.pop('sha256');p['stages']['video']['dispatch_authorized']=True
    p['sha256']=r.digest(p)
    with pytest.raises(ValueError,match='PLAN_AUTHORITY'):
        r.stage_reference(p,'video')
