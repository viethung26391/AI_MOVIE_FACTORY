import copy,json
from app.cp07_author_context import project_author,LEGACY_AUTHORITY,AUTHOR_AUTHORITY,RULE

def sample():
    rules={'rules':[{'id':'LOCK.01','instruction':'Keep locks'}]}
    ctx={'project':{'idea':'Việt Nam','language':'vi-VN'},'existing_scenes':[],
         'facts':[{'fact':'source'}],'source_scope_marker':'CP07_CREATIVE_SOURCE_abc',
         'task_contract':{'task_type':'PRODUCTION_PACKAGE','scope_scenes':['SC01'],
             'creative_authority_v326':'Keep exact dialogue. '+LEGACY_AUTHORITY,
             'dialogue_review_schema_note':'JSON schema only',
             'requirements':{'master_lock_rule':'JSON keys','character_identity_lock':True,'future_unknown':'keep'},
             'hf12_duration_contract':{'target_seconds':30,'source_seconds':40,'instruction':'Use English for all AI instructions. Include concise story bible, continuity and music plan in existing workflow documents. No extra files outside the existing schema.'}},
         'request_documents':{RULE:json.dumps(rules),'context/project.json':'{"idea":"Việt Nam","language":"vi-VN"}',
             'context/scenes.json':'[]','context/hf16_skill_capsule.json':'unchanged exact skill bytes','context/locked_assets.json':'[1]'}}
    return ctx,rules

def test_author_projection_preserves_original_and_creative_requirements():
    ctx,rules=sample();before=copy.deepcopy(ctx);out=project_author(ctx,rules)
    assert ctx==before
    t=out['task_contract'];assert t['task_type']=='SCREENPLAY_MARKDOWN'
    assert t['creative_authority_v326']=='Keep exact dialogue. '+AUTHOR_AUTHORITY
    assert t['scope_scenes']==['SC01'] and out['facts']==ctx['facts']
    assert t['requirements']=={'character_identity_lock':True,'future_unknown':'keep'}
    assert t['hf12_duration_contract']['target_seconds']==30 and t['hf12_duration_contract']['source_seconds']==40
    assert 'Markdown' in t['hf12_duration_contract']['instruction']
    assert out['request_documents']=={'context/hf16_skill_capsule.json':'unchanged exact skill bytes','context/locked_assets.json':'[1]'}
    assert out['source_scope_marker']==ctx['source_scope_marker']
    assert RULE in out['author_stage']['equivalent_documents']
    assert 'task_contract.requirements.master_lock_rule' in out['author_stage']['deferred_to_production']

def test_nonidentical_documents_are_never_removed():
    ctx,rules=sample();ctx['request_documents'][RULE]='{"rules":[],"rules":[]}'
    ctx['request_documents']['context/project.json']='{"idea":"different"}'
    out=project_author(ctx,rules)
    assert out['request_documents'][RULE]==ctx['request_documents'][RULE]
    assert out['request_documents']['context/project.json']==ctx['request_documents']['context/project.json']

def test_projection_is_deterministic_and_no_marker_loss():
    ctx,rules=sample()
    assert project_author(ctx,rules)==project_author(ctx,rules)
    assert json.dumps(project_author(ctx,rules)).count(ctx['source_scope_marker'])==1
