"""Explicit user-supplied consultation recovery. Never fabricate a Gateway receipt."""
import argparse
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,require_id,RouteError
from .cp07_native_output import strict_object,verify_identity,VERSION,PROTOCOL
from .hf16_collaboration import validate_advice

def need(ok,code):
    if not ok:raise RouteError(code)

def scoped(path):
    need(path.resolve()==path.absolute() and path.is_file() and 0<path.stat().st_size<=4_000_000,'ADVICE_RECOVERY_SCOPE')
    return link.load(path)

def bindings(root,folder,task_id,scene,*,allow_preserved_review=False):
    require_id(task_id);require_id(scene)
    need(task_id.endswith('_SC_'+digest(scene)[:32]),'ADVICE_RECOVERY_SCENE')
    route=scoped(root/(task_id+'.json'))
    dispatch=scoped(folder/(task_id+'.dispatch.json'))
    native=root.parent/'native_text_v1'/task_id
    claim=scoped(native/'request.json');req=claim['request']
    status=scoped(native/'status.json')
    need(route.get('schema')=='CP07_UNIFIED_TEXT_V1' and route.get('task_id')==task_id
         and route.get('state')=='UNKNOWN' and route.get('provider')=='MUSE'
         and 'pending_result_sha256' not in route
         and route.get('plan',{}).get('task')=='SCENE_CONSULTATION'
         and route.get('plan',{}).get('order')==['MUSE']
         and dispatch.get('task_id')==task_id and dispatch.get('payload_sha256')
         and not (root/(task_id+'.result.json')).exists(),'ADVICE_RECOVERY_ROUTER_STATE')
    identity=claim['identity'];contract=req['output_contract']
    need(claim.get('sha256')==digest({'identity':identity,'request':req})
         and req['id']==digest({'version':VERSION,'identity':identity,'prompt_sha256':req['prompt_sha256']})
         and link.sha(req['prompt'].encode())==req['prompt_sha256']
         and contract=={'protocol':PROTOCOL,'format':'JSON_OBJECT','filename':'scene_consultation_'+identity[:16]+'.json','marker':'HF16_NATIVE_'+identity[:32]}
         and req['prompt'].count(contract['marker'])==1,'ADVICE_RECOVERY_CLAIM')
    need(status.get('id')==req['id'] and status.get('prompt_sha256')==req['prompt_sha256']
         and status.get('state')=='UNKNOWN' and status.get('send_boundary') is True
         and status.get('safe_retry') is False and status.get('cleanup_pending') is False
         and not status.get('response_source') and not status.get('output_sha256')
         and (allow_preserved_review or 'native_review_summary' not in status)
         and not (native/'refusal_receipt.json').exists() and not (native/contract['filename']).exists(),
         'ADVICE_RECOVERY_NATIVE_STATE')
    binding={'task_id':task_id,'scene_id':scene,'job_id':req['id'],'claim_sha256':claim['sha256'],
             'router_sha256':digest(route),'dispatch_sha256':digest(dispatch),'status_sha256':digest(status)}
    return binding,req,status

def deferred_missing_artifact(core,folder,task_id,scene,context,instruction,error):
    """Recognize only an exact, already-observed post-send missing document.

    This is permission to process OTHER independent scenes, never to resend,
    approve a partial screenplay, accept review text as advice or rotate on a
    refusal. Other failures must propagate unchanged.
    """
    if type(error) is not RouteError or str(error)!='NATIVE_TERMINAL_NO_RESEND':
        return None
    try:
        binding,req,status=bindings(core.root,folder,task_id,scene,allow_preserved_review=True)
        route=scoped(core.root/(task_id+'.json'))
        dispatch=scoped(folder/(task_id+'.dispatch.json'))
        native=scoped(core.root.parent/'native_text_v1'/task_id/'request.json')
        payload={'task':'SCENE_CONSULTATION','context':context,'instruction':instruction}
        expected_route=digest(dict(payload,project=core.project_id,task_id=task_id))
        expected_native=digest(dict(payload,version=VERSION,project=core.project_id,task_id=task_id))
        need(route.get('identity')==expected_route and native['identity']==expected_native
             and dispatch.get('payload_sha256')==digest(payload)
             and digest(route)==binding['router_sha256']
             and digest(dispatch)==binding['dispatch_sha256'],'SCENE_DEFER_BINDING')
        need(status.get('native_error')=='ARTIFACT_EXPECTED_FILE_NOT_FOUND'
             and status.get('semantic_state') is None
             and type(status.get('attempt')) is int and 1<=status['attempt']<=3
             and not status.get('conversation_turns'),'SCENE_DEFER_STATE')
        return {**binding,'state':'UNKNOWN_NO_RESEND','reason':'ARTIFACT_EXPECTED_FILE_NOT_FOUND'}
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return None


def sidecar(folder,task_id):
    return folder/(task_id+'.user_advice.json')

def recovered_advice(root,folder,task_id,scene):
    p=sidecar(folder,task_id)
    if not p.exists():return None
    record=scoped(p)
    b,_,_=bindings(root,folder,task_id,scene)
    body={k:v for k,v in record.items() if k!='sha256'}
    need(record.get('sha256')==digest(body) and body.get('binding')==b
         and body.get('schema')=='CP07_USER_SCENE_ADVICE_V1'
         and body.get('source')=='USER_SUPPLIED_UNVERIFIED_ORIGIN'
         and body.get('advice_sha256')==digest(body.get('advice')),'ADVICE_RECOVERY_RECORD')
    validate_advice(body['advice'])
    return record

def register(root,folder,task_id,scene,job,raw,client):
    b,req,status=bindings(root,folder,task_id,scene)
    need(job==req['id'],'ADVICE_RECOVERY_JOB')
    _,advice=strict_object(raw)
    validate_advice(advice)
    remote=client._request('GET','/v1/hf16/text/jobs/'+job,timeout=15)
    verify_identity(req,remote)
    need(remote.get('state')=='UNKNOWN' and remote.get('send_boundary') is True
         and remote.get('safe_retry') is False and remote.get('cleanup_pending') is False
         and remote.get('account_id')==status.get('account_id')
         and remote.get('attempt')==status.get('attempt')
         and not remote.get('response_source') and not remote.get('text')
         and not remote.get('output_sha256') and not remote.get('native_artifact')
         and not remote.get('conversation_turns')
         and 'native_review' not in remote,'ADVICE_RECOVERY_REMOTE_STATE')
    body={'schema':'CP07_USER_SCENE_ADVICE_V1','source':'USER_SUPPLIED_UNVERIFIED_ORIGIN',
          'binding':b,'advice':advice,'advice_sha256':digest(advice),'input_sha256':link.sha(raw),
          'remote_observation':{'state':'UNKNOWN','account_id':remote['account_id'],'attempt':remote['attempt'],'fingerprint':remote['fingerprint']}}
    record=dict(body,sha256=digest(body));p=sidecar(folder,task_id)
    if p.exists():need(scoped(p)==record,'ADVICE_RECOVERY_ALREADY_DIFFERENT')
    else:link.save(p,record)
    return record

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',type=Path,required=True);p.add_argument('--gateway-home',type=Path,required=True)
    p.add_argument('--project',required=True);p.add_argument('--scene',required=True);p.add_argument('--job',required=True)
    p.add_argument('--advice-file',type=Path,required=True);p.add_argument('--confirm-user-supplied',action='store_true',required=True)
    a=p.parse_args()
    from .cp07_studio_candidate import verified_checkpoint,owner_path
    from .muse2api_manager import GatewayManager,LOCAL_URL
    from .providers import MuseClient
    home=a.home.resolve();pid=require_id(a.project)
    with FileLock(str(home/'r8_production.lock'),timeout=0),FileLock(str(owner_path(home,pid))+'.lock',timeout=0):
        owner,rec=verified_checkpoint(home,pid)
        need(rec['state']=='CP07_PENDING' and not rec.get('terminal_refusal') and not rec.get('result_path')
             and owner['policy']['mode']=='GPT + MUSE','ADVICE_RECOVERY_CHECKPOINT')
        folder=home/'hf16'/pid/'prepared_screenplay_pilot'/require_id(rec['request_id'])
        request=folder/'REQUEST.zip'
        need(request.resolve()==request and str(request)==str(Path(rec['request_path']).resolve())
             and link.sha(request.read_bytes())==rec['request_sha256'],'ADVICE_RECOVERY_REQUEST')
        base='PKG_'+digest({'request_id':rec['request_id'],'project_id':pid,'request_sha256':rec['request_sha256']})
        root=home/'hf16'/pid/'unified_text_v1'
        draft_receipt=scoped(root/(base+'_DRAFT.json'));draft=scoped(root/(base+'_DRAFT.result.json'))
        need(draft_receipt['state']=='COMPLETED' and draft_receipt['result_sha256']==digest(draft)
             and any(x['id']==a.scene for x in draft['scenes']),'ADVICE_RECOVERY_DRAFT')
        task=base+'_SC_'+digest(a.scene)[:32]
        need(a.advice_file.is_file() and 0<a.advice_file.stat().st_size<=50000,'ADVICE_RECOVERY_FILE')
        mgr=GatewayManager(a.gateway_home);client=MuseClient(mgr.secret(),LOCAL_URL,timeout=10,admin_key=mgr.secret())
        try:record=register(root,folder,task,a.scene,a.job,a.advice_file.read_bytes(),client)
        finally:client.session.close()
        print('USER_SUPPLIED_ADVICE_REGISTERED',record['sha256'])
        print('ORIGINAL_MUSE_JOB: UNKNOWN (UNCHANGED); AI_POSTS: 0')

if __name__=='__main__':main()
