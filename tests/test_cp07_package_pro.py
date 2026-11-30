import copy
import pytest
from app.cp07_package_pro import make_plan,assemble,dialogue_locks
from app.cp07_unified_router import RouteError

def fixture():
    identity={'project_id':'P','request_id':'R','base_revision':1}
    task={'dialogue_policy':{'language':'vi-VN'}}
    draft={'schema':'HF16_CINEMA_DRAFT_V1','overview':{k:k for k in ('story','world','characters','environments','props','voices','sound')},
           'scenes':[{'id':'SC1','script':'Story: test. Dialogue: DLG001 - Chíp: Con về rồi! Shots: Shot 1.','continuity':'same','priority':True}]}
    plan=make_plan(identity,task,draft,{})
    global_fields={'characters':[{'key':'chip','name':'Chíp'}],'environments':[{'key':'forest'}],
                   'subtitle_mode':'VI','assumptions':[],'dialogue_review':{}}
    scene={'key':'SC1','estimated_seconds':5,'dialogues':[{'dialogue_id':'DLG001','speaker_key':'chip','text':'Con về rồi!'}]}
    parts=[('GLOBAL',{'result_fields':global_fields,'asset_slots':[{'owner_type':'character','owner_key':'chip'}],'image_jobs':[]}),
           ('SCENE_SC1',{'scene':scene,'shots':[{'key':'shot1','scene_key':'SC1','estimated_seconds':5}],
                         'asset_slots':[{'owner_type':'keyframe','owner_key':'shot1'}],'image_jobs':[],'storyboard':{'scene_key':'SC1'}}),
           ('DOCUMENTS',{'files':{'script/story_bible.md':'story','script/screenplay.md':'script','script/continuity.md':'continuity',
                                   'script/audio_plan.md':'audio','qc/checklist.json':{},'skills/skill_report.json':{}}})]
    return plan,[{'plan_sha256':plan['sha256'],'stage_id':sid,'payload':p} for sid,p in parts]

def test_exact_assembly_and_no_mutation():
    plan,parts=fixture();before=copy.deepcopy((plan,parts))
    files=assemble(plan,parts)['files'];r=files['result.json']
    assert r['request_id']=='R' and r['dialogue_policy']==plan['task_contract']['dialogue_policy']
    assert r['scenes'][0]['dialogues'][0]['text']=='Con về rồi!'
    assert len(r['asset_slots'])==2 and len(files)==9
    assert (plan,parts)==before

@pytest.mark.parametrize('case,code',[
    ('missing','MISSING_OR_EXTRA_STAGE'),('duplicate','DUPLICATE_STAGE'),('wrong_hash','FRAGMENT_IDENTITY'),
    ('dialogue','DIALOGUE_CHANGED'),('duration','SOURCE_DURATION'),('scope','SCENE_SCOPE'),
    ('owner','ASSET_OWNER_SCOPE'),('meta','GLOBAL_FIELDS'),('extra_doc','DOCUMENT_SET')])
def test_reject_incomplete_or_changed(case,code):
    plan,parts=fixture()
    if case=='missing':parts.pop()
    elif case=='duplicate':parts.append(parts[0])
    elif case=='wrong_hash':parts[0]['plan_sha256']='0'*64
    elif case=='dialogue':parts[1]['payload']['scene']['dialogues'][0]['text']='changed'
    elif case=='duration':parts[1]['payload']['shots'][0]['estimated_seconds']=3
    elif case=='scope':parts[1]['payload']['scene']['key']='OTHER'
    elif case=='owner':parts[1]['payload']['asset_slots'][0]['owner_key']='other'
    elif case=='meta':parts[0]['payload']['result_fields']['project_id']='other'
    elif case=='extra_doc':parts[2]['payload']['files']['untrusted.txt']='bad'
    with pytest.raises(RouteError,match=code):assemble(plan,parts)

def test_lock_mapping_fail_closed():
    plan,_=fixture();draft=copy.deepcopy(plan['draft'])
    draft['scenes'][0]['script']='Ambiguous unstructured dialogue'
    with pytest.raises(RouteError,match='EXPLICIT_MAPPING'):dialogue_locks(draft)

def test_changed_plan_not_accepted():
    plan,parts=fixture();plan['draft']['scenes'][0]['script']='changed'
    with pytest.raises(RouteError,match='PLAN_HASH'):assemble(plan,parts)
