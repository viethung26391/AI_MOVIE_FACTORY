"""Offline recovery cannot alter or replay an UNKNOWN native claim."""
import json
from pathlib import Path
import pytest
from app import cp07_scene_advice_recovery as a,cp07_native_output as n,gpt_gateway_link as link
from app.cp07_unified_router import digest,RouteError
from test_cp07_native_output import prompt

def test_user_advice_recovery(tmp_path):
    scene='SC3';task='PKG_X_SC_'+digest(scene)[:32]
    root=tmp_path/'unified_text_v1';folder=tmp_path/'prepared'
    native=tmp_path/'native_text_v1'/task
    identity,req=n.make_request('P',task,'SCENE_CONSULTATION',{},'schema')
    claim={'identity':identity,'request':req}
    link.save(native/'request.json',dict(claim,sha256=digest(claim)))
    status={'id':req['id'],'prompt_sha256':req['prompt_sha256'],'state':'UNKNOWN','send_boundary':True,'safe_retry':False,
            'cleanup_pending':False,'account_id':'A','attempt':1}
    link.save(native/'status.json',status)
    route={'schema':'CP07_UNIFIED_TEXT_V1','task_id':task,'state':'UNKNOWN','provider':'MUSE','plan':{'task':'SCENE_CONSULTATION','order':['MUSE']}}
    link.save(root/(task+'.json'),route);link.save(folder/(task+'.dispatch.json'),{'task_id':task,'payload_sha256':'a'*64})
    remote=dict(status,output_contract=req['output_contract'],fingerprint=link.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode()))
    class Client:
        def _request(self,method,path,**kw):
            assert method=='GET' and path.endswith(req['id'])
            return remote
    raw=json.dumps({'schema':'HF16_CINEMA_ADVICE_V1','proposals':[{'scope':'SC3','idea':'A','tradeoff':'B'}]}).encode()
    assert a.recovered_advice(root,folder,task,scene) is None
    rec=a.register(root,folder,task,scene,req['id'],raw,Client())
    assert rec==a.recovered_advice(root,folder,task,scene)
    assert link.load(root/(task+'.json'))==route and link.load(native/'status.json')==status
    assert not (root/(task+'.result.json')).exists()
    remote['native_review']={'reason':'EXPECTED_FILE_NOT_FOUND'}
    with pytest.raises(RouteError,match='REMOTE_STATE'):a.register(root,folder,task,scene,req['id'],raw,Client())
    remote.pop('native_review')
    remote['state']='COMPLETED'
    with pytest.raises(RouteError,match='REMOTE_STATE'):a.register(root,folder,task,scene,req['id'],raw,Client())
    route['state']='REFUSED';link.save(root/(task+'.json'),route)
    with pytest.raises(RouteError,match='ROUTER_STATE'):a.recovered_advice(root,folder,task,scene)


@pytest.mark.parametrize('damage',[None,'retry','cleanup','refusal','identity','dispatch','different_error','pending_result','conversation'])
def test_defer_requires_exact_post_send_missing_artifact_evidence(tmp_path,damage):
    from types import SimpleNamespace
    scene='SC3';task_id='PKG_X_SC_'+digest(scene)[:32]
    root=tmp_path/'unified_text_v1';folder=tmp_path/'prepared'
    native=tmp_path/'native_text_v1'/task_id
    task='SCENE_CONSULTATION';ctx={'scene':{'id':scene}};instruction='Advisory only'
    identity,req=n.make_request('P',task_id,task,ctx,instruction)
    claim={'identity':identity,'request':req}
    link.save(native/'request.json',dict(claim,sha256=digest(claim)))
    status={'id':req['id'],'prompt_sha256':req['prompt_sha256'],'state':'UNKNOWN',
            'send_boundary':True,'safe_retry':False,'cleanup_pending':False,
            'attempt':1,'native_error':'ARTIFACT_EXPECTED_FILE_NOT_FOUND'}
    payload={'task':task,'context':ctx,'instruction':instruction}
    route={'schema':'CP07_UNIFIED_TEXT_V1','task_id':task_id,'state':'UNKNOWN','provider':'MUSE',
           'identity':digest(dict(payload,project='P',task_id=task_id)),
           'plan':{'task':task,'order':['MUSE']}}
    dispatch={'task_id':task_id,'payload_sha256':digest(payload)}
    if damage=='retry':status['safe_retry']=True
    elif damage=='cleanup':status['cleanup_pending']=True
    elif damage=='refusal':route['state']='REFUSED'
    elif damage=='identity':route['identity']='0'*64
    elif damage=='dispatch':dispatch['payload_sha256']='0'*64
    elif damage=='pending_result':route['pending_result_sha256']='0'*64
    elif damage=='conversation':status['conversation_turns']=[{'question_id':'Q'}]
    error=RouteError('NATIVE_TIMEOUT_NO_RESEND' if damage=='different_error' else 'NATIVE_TERMINAL_NO_RESEND')
    link.save(native/'status.json',status)
    link.save(root/(task_id+'.json'),route)
    link.save(folder/(task_id+'.dispatch.json'),dispatch)
    result=a.deferred_missing_artifact(SimpleNamespace(root=root,project_id='P'),folder,task_id,scene,ctx,instruction,error)
    if damage is None:
        assert result['state']=='UNKNOWN_NO_RESEND' and result['job_id']==req['id']
    else:
        assert result is None
    assert link.load(root/(task_id+'.json'))==route
    assert link.load(native/'status.json')==status
    assert not (root/(task_id+'.result.json')).exists()
