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



def production_owner():
    p=stage_plan()
    inputs={'project':{'id':'P'},'user_note':'Keep original story.','policy':{}}
    selected={'cong_thuc':'WIN_01'}
    preview={'recipe_id':'HH3D_US','bundle_sha256':r.BUNDLE_SHA,
             'status':'UNBOUND_PREVIEW_ONLY','dispatch_authorized':False,
             'existing_inputs':inputs,'existing_inputs_sha256':r.digest(inputs),
             'recipe_inputs':selected,'recipe_inputs_sha256':r.digest(selected)}
    p['preview']=dict(preview,sha256=r.digest(preview))
    p.pop('sha256');p['sha256']=r.digest(p)
    return {'ufs_recipe_plan':p,'ufs_production_reference_version':r.PRODUCTION_REFERENCE_VERSION}


@pytest.mark.parametrize('task',sorted(r.PRODUCTION_STAGES))
def test_production_reference_is_scoped_and_deterministic(task):
    owner=production_owner()
    ref=r.production_reference(owner,task)
    assert ref==r.production_reference(owner,task)
    assert set(ref['stage_guidance'])==set(r.PRODUCTION_STAGES[task])
    assert ref['dispatch_authorized'] is False
    assert ref['recipe_plan_sha256']==owner['ufs_recipe_plan']['sha256']
    assert ref['sha256']==r.digest({k:v for k,v in ref.items() if k!='sha256'})
    assert 'existing_inputs' not in ref and 'recipe_inputs' not in ref
    assert ref['specialization']['id']=='WIN_01'
    ref['stage_guidance'].clear()
    assert r.production_reference(owner,task)['stage_guidance']


def test_old_author_only_and_legacy_owners_do_not_change_production_context():
    owner=production_owner()
    owner.pop('ufs_production_reference_version')
    assert r.production_reference(owner,'SHOT_DIRECTION') is None
    assert r.production_reference({},'MASTER_REFERENCE_PLAN') is None


def test_unknown_production_version_and_tampered_plan_rejected():
    owner=production_owner()
    owner['ufs_production_reference_version']='unknown'
    with pytest.raises(ValueError,match='PRODUCTION_VERSION'):
        r.production_reference(owner,'SHOT_DIRECTION')
    owner=production_owner()
    owner['ufs_recipe_plan']['stages']['video']['guidance_en']='changed'
    with pytest.raises(ValueError,match='PLAN_HASH'):
        r.production_reference(owner,'SHOT_DIRECTION')
    with pytest.raises(ValueError,match='PRODUCTION_TASK'):
        r.production_reference(owner,'VIDEO_GENERATION')


@pytest.mark.parametrize('task',sorted(r.MEDIA_STAGES))
def test_direct_media_prompt_is_scoped_and_deterministic(task):
    import json
    owner=production_owner()
    original='Exact approved prompt and locked speech'
    assert r.append_media_reference(original,owner,task)==original
    owner['ufs_media_reference_version']=r.MEDIA_REFERENCE_VERSION
    out=r.append_media_reference(original,owner,task)
    assert out.startswith(original+'\n\n')
    assert out==r.append_media_reference(original,owner,task)
    ref=json.loads(out.split('\n')[-1])
    assert set(ref['stage_guidance'])==set(r.MEDIA_STAGES[task])
    assert ref['dispatch_authorized'] is False
    assert ref['recipe_plan_sha256']==owner['ufs_recipe_plan']['sha256']
    assert ref['sha256']==r.digest({k:v for k,v in ref.items() if k!='sha256'})
    assert 'existing_inputs' not in ref and 'recipe_inputs' not in ref


def test_direct_media_version_and_tamper_fail_closed():
    owner=production_owner()
    owner['ufs_media_reference_version']='unknown'
    with pytest.raises(ValueError,match='MEDIA_VERSION'):
        r.append_media_reference('p',owner,'SHOT_VIDEO')
    owner['ufs_media_reference_version']=r.MEDIA_REFERENCE_VERSION
    owner['ufs_recipe_plan']['stages']['video']['guidance_en']='tampered'
    with pytest.raises(ValueError,match='PLAN_HASH'):
        r.append_media_reference('p',owner,'SHOT_VIDEO')
    with pytest.raises(ValueError,match='MEDIA_TASK'):
        r.append_media_reference('p',owner,'UNREGISTERED')


def test_direct_media_project_legacy_identity(tmp_path):
    from types import SimpleNamespace
    store=SimpleNamespace(path=tmp_path/'studio.db')
    assert r.media_prompt_for_project(store,'P','original','SHOT_VIDEO')=='original'


@pytest.mark.parametrize('task', sorted(r.REVIEW_STAGES))
def test_review_guidance_scope_and_no_historical_change(task):
    owner=production_owner()
    assert r.review_reference(owner,task) is None
    owner['ufs_media_reference_version']=r.MEDIA_REFERENCE_VERSION
    owner['ufs_review_reference_version']=r.REVIEW_REFERENCE_VERSION
    ref=r.review_reference(owner,task)
    assert ref==r.review_reference(owner,task)
    assert set(ref['stage_guidance'])==set(r.REVIEW_STAGES[task])
    assert ref['dispatch_authorized'] is False
    assert 'Never infer an observation' in ref['evidence_policy']
    assert ref['sha256']==r.digest({k:v for k,v in ref.items() if k!='sha256'})


def test_review_guidance_bad_version_or_tampering():
    owner=production_owner()
    owner['ufs_media_reference_version']=r.MEDIA_REFERENCE_VERSION
    owner['ufs_review_reference_version']='unknown'
    with pytest.raises(ValueError,match='REVIEW_VERSION'):
        r.review_reference(owner,'VIDEO_QC')
    owner['ufs_review_reference_version']=r.REVIEW_REFERENCE_VERSION
    owner['ufs_recipe_plan']['stages']['qc']['guidance_en']='tampered'
    with pytest.raises(ValueError,match='PLAN_HASH'):
        r.review_reference(owner,'VIDEO_QC')


def test_pinned_bundle_invalid_and_oversize(tmp_path):
    p=tmp_path/'bundle.zip';p.write_bytes(b'not zip')
    with pytest.raises(ValueError,match='BUNDLE_PIN'):
        r.read_pinned_bundle(p)
    p.write_bytes(b'x'*(r.MAX_ARCHIVE+1))
    with pytest.raises(ValueError,match='BUNDLE_SIZE'):
        r.read_pinned_bundle(p)


def auto_plan():
    p=production_owner()['ufs_recipe_plan']
    p['catalog_selection']=r.catalog_choice('HH3D_US',library(),{'nhom_concept':'A'})
    p['preview']['recipe_inputs']={'nhom_concept':'A','cong_thuc':'AUTO'}
    p['preview']['recipe_inputs_sha256']=r.digest(p['preview']['recipe_inputs'])
    p['preview'].pop('sha256');p['preview']['sha256']=r.digest(p['preview'])
    p.pop('sha256');p['sha256']=r.digest(p)
    return p


def auto_response(plan):
    return {'recipe_id':plan['recipe_id'],'selection_input_sha256':plan['sha256'],
            'selected_id':plan['catalog_selection']['choices'][0]['id'],'reason':'Fits the story.'}


def test_auto_choice_preserves_explicit_inputs_and_is_reconstructable():
    p=auto_plan();response=auto_response(p)
    out=r.apply_auto_selection(p,response)
    assert out['catalog_selection']['state']=='AI_SELECTED'
    assert out['preview']==p['preview']
    assert r.verify_auto_selection(out)==p
    assert r.stage_reference(out,'video')['specialization']['id']==response['selected_id']
    assert r.author_documents(out)[r.AUTHOR_DOCUMENT]['specialization']['id']==response['selected_id']
    assert p['catalog_selection']['state']=='AI_PROPOSAL_REQUIRED'


@pytest.mark.parametrize('field,value',[('selected_id','OUTSIDE'),('recipe_id','LATMAT_VN'),
    ('selection_input_sha256','changed'),('reason','')])
def test_auto_response_rejects_unbound_or_invalid_choice(field,value):
    p=auto_plan();result=auto_response(p);result[field]=value
    with pytest.raises(ValueError,match='RECIPE_AUTO_'):
        r.apply_auto_selection(p,result)


def test_auto_evidence_tampering_rejected_even_when_rehashed():
    p=auto_plan();out=r.apply_auto_selection(p,auto_response(p))
    out['auto_selection']['response']['reason']='changed'
    out.pop('sha256');out['sha256']=r.digest(out)
    # The pure proof is self-consistent after changing only a reason; the
    # persisted router receipt is the authority for exact response bytes.
    assert r.verify_auto_selection(out)==p
    out['catalog_selection']['selected']['guidance']='changed'
    out.pop('sha256');out['sha256']=r.digest(out)
    with pytest.raises(ValueError,match='RECIPE_AUTO_PLAN_HASH'):
        r.verify_auto_selection(out)
