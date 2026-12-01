"""MEGA07 regression: exact pre-send evidence and targeted reference scope."""
import copy,hashlib,json
import pytest
from app import hf16_legacy_recovery as legacy,cp07_native_output as native
from app.cp07_master_reference_plan import targeted_required_ids

def receipt():
    job={'id':'J1','provider_jobid':'task_1','kind':'image','status':'failed'}
    stages=['SESSION_RENEW','BROWSER_START','BROWSER_PREPARE','FAILED']
    hist=[{'account_id':'A1','attempt':1,'stage':s,'send_boundary':False} for s in stages]
    hist[-1]['error_code']='MuseGenerationError'
    raw={'id':'task_1','kind':'image','status':'failed','image_request_key':hashlib.sha256(b'J1').hexdigest(),
         'error':'MuseGenerationError','media_recovery':{'protocol':'HF16_MEDIA_RECOVERY_V1','send_boundary':False,'history':hist}}
    return job,{'jobid':'task_1','status':'failed','gateway_raw':raw}

def test_observed_browser_prepare_retry():
    job,response=receipt()
    assert legacy.pre_send(job,response)

@pytest.mark.parametrize('mutation',['sent','wrong_stage','wrong_account','wrong_attempt','refused','requested','asset','wrong_key','wrong_remote','incomplete','unknown_prior'])
def test_no_uncertain_replacement(mutation):
    job,response=receipt();raw=response['gateway_raw'];hist=raw['media_recovery']['history']
    if mutation=='sent':hist[1]['send_boundary']=True
    elif mutation=='wrong_stage':hist[2]['stage']='WAIT_RESULT'
    elif mutation=='wrong_account':hist[-1]['account_id']='A2'
    elif mutation=='wrong_attempt':hist[-1]['attempt']=2
    elif mutation=='refused':raw['error']='REFUSED'
    elif mutation=='requested':raw['requested_account_id']='A1'
    elif mutation=='asset':response['result']={'assets':[{'assetId':'result'}]}
    elif mutation=='wrong_key':raw['image_request_key']='bad'
    elif mutation=='wrong_remote':response['jobid']='other'
    elif mutation=='incomplete':hist.pop(1)
    else:hist.insert(0,{'stage':'SEND_INTENT','send_boundary':False,'attempt':0})
    assert not legacy.pre_send(job,response)

def test_native_delivery_has_no_file_contradiction():
    instruction='TEXT CONSULTATION ONLY: do not generate media, call tools, create files, or claim tested capabilities.'
    ctx={'source':'do not generate media, call tools, create files, or claim tested capabilities.'}
    identity,req=native.make_request('P','T','SCENE_CONSULTATION',ctx,instruction)
    header,data=req['prompt'].split('TASK DATA:',1)
    assert 'sole permitted file output' in header
    assert 'create files' not in header
    assert ctx['source'] in data
    assert req['prompt_sha256']==hashlib.sha256(req['prompt'].encode()).hexdigest()
    assert identity==native.digest({'version':native.VERSION,'project':'P','task_id':'T','task':'SCENE_CONSULTATION','context':ctx,'instruction':instruction})

def image(sid,depends=()):
    return {'slot_id':sid,'owner_type':'keyframe','spec':json.dumps({'depends_on_asset_keys':list(depends)})}
def plan():
    return {'sheets':[{'sheet_id':'A','required':True,'image_slots':['I1']},
                      {'sheet_id':'B','required':True,'image_slots':['I2']},
                      {'sheet_id':'C','required':True,'image_slots':[]},
                      {'sheet_id':'D','required':False,'image_slots':[]}]}

def test_only_independent_target_is_eligible():
    assert targeted_required_ids(plan(),[image('I1')])=={'A','C'}
    assert targeted_required_ids(plan(),[image('I2')])=={'B','C'}
    assert targeted_required_ids(plan(),[image('I1'),image('I2')])=={'A','B','C'}
def test_explicit_dependencies_never_waived():
    assert targeted_required_ids(plan(),[image('I1',['B'])],{'production_json':json.dumps({'native_required_slots':['D']})})=={'A','B','C','D'}
def test_no_plan_no_relaxation():
    assert targeted_required_ids(None,[image('I1')]) is None
