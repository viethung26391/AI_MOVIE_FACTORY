import pytest
from app import cp07_ufs_setup as s


@pytest.mark.parametrize('recipe',['HH3D_US','LATMAT_VN','PHIMBO_VN','GENERAL_FILM'])
def test_project_is_single_source_for_explicit_episode_count(recipe):
    inputs={'so_tap':80,'che_do_chay':'AUTO_AZ'}
    s.verify_project_inputs(recipe,inputs,80)
    s.verify_project_inputs(recipe,{},80)
    assert inputs=={'so_tap':80,'che_do_chay':'AUTO_AZ'}
    with pytest.raises(ValueError,match='COUNT_CONFLICT'):s.verify_project_inputs(recipe,inputs,20)


@pytest.mark.parametrize('invalid',[True,0,-1,1001,'80',None,3.5])
def test_bad_episode_selection(invalid):
    with pytest.raises(ValueError,match='COUNT_INVALID'):s.verify_project_inputs('PHIMBO_VN',{'so_tap':invalid},80)


def test_custom_uses_existing_episode_selector():
    s.verify_project_inputs('PHIMBO_VN',{'so_tap':'CUSTOM'},80)
    with pytest.raises(ValueError,match='COUNT_INVALID'):s.verify_project_inputs('GENERAL_FILM',{'so_tap':'CUSTOM'},80)


@pytest.mark.parametrize('inputs,code',[({'so_bo':2},'USE_CREATE_PROJECT_BATCH'),({'che_do_chay':'AUTO'},'RUN_MODE_INVALID'),({'strict_serial':'false'},'SERIAL_MODE_INVALID')])
def test_mode_invalid_before_dispatch(inputs,code):
    with pytest.raises(ValueError,match=code):s.verify_project_inputs('PHIMBO_VN',inputs,80)


def test_setup_descriptor_checks_numeric_and_run_mode():
    data={'recipes':{'PHIMBO_VN':{'o_nhap':[{'id':'so_tap','kieu':'chon_nhanh','lua_chon':[6,12,24,'CUSTOM']},{'id':'che_do_chay','kieu':'chon_nhanh','lua_chon':['AUTO_AZ','STEP_REVIEW']}]}}}
    s.validate_creative_fields(data,'PHIMBO_VN',{'so_tap':80,'che_do_chay':'AUTO_AZ'})
    with pytest.raises(ValueError,match='COUNT_INVALID'):s.validate_creative_fields(data,'PHIMBO_VN',{'so_tap':'80'})
    with pytest.raises(ValueError,match='RUN_MODE_INVALID'):s.validate_creative_fields(data,'PHIMBO_VN',{'che_do_chay':'AUTO'})
