"""Bounded local atomic commit recovery; no provider requests."""
import os,time,errno

def transient_access(exc):
    return isinstance(exc,OSError) and (getattr(exc,'winerror',None) in (5,32,33) or (os.name=='nt' and exc.errno in (errno.EACCES,errno.EPERM)))

def replace_file(src,dst):
    for delay in (.05,.15,.35,.75,1.5,3.,None):
        try:
            os.replace(src,dst)
            return
        except OSError as exc:
            if delay is None or not transient_access(exc):raise
            time.sleep(delay)

def pending_post(old,shots,prompt_hash_for=None):
    last=old.get('last_qc') or {};result=[]
    for sh in shots:
        sid=sh['id'];route=old.get('scoped_post_route',{}).get(sid,{})
        expected=route.get('media_hash') or (last.get('media_hash') if last.get('shot_id')==sid else None)
        if route.get('shot_id') not in (None,sid):continue
        if prompt_hash_for is not None and route.get('prompt_hash') is not None and route.get('prompt_hash')!=prompt_hash_for(sh):continue
        if route.get('status') in ('REQUESTED','LOCAL_RETRY_REQUIRED') and sh.get('status')=='QC_PASS' and expected and expected==sh.get('media_hash'):result.append(sid)
    return result

def ready_prefix(shots,errors,pending):
    result=[]
    for sh in shots:
        if sh['status']!='QC_PASS' or sh['id'] in errors or pending(sh['id']):break
        result.append(sh['id'])
    return result


RECOVERABLE_ROUTE_STATES={'REQUESTED','EDITOR_RUNNING','EDITOR_RESULT_WRITTEN','SMART_POST_NOTE','SMART_POST_EDL_READY'}
COMPLETED_ROUTE_STATES={'EDITOR_RESULT_WRITTEN','SMART_POST_NOTE','SMART_POST_EDL_READY'}


def classify_route(route, shot, prompt_hash=None, contract=None, policy=None,
                   receipt=None, editor_result=None):
    """Classify a persisted CP07 route without provider or database access.

    Recovery is identity-bound: a status alone never authorizes another request.
    """
    if not isinstance(route,dict) or not isinstance(shot,dict):
        return {'status':'NOT_RECOVERABLE','reason':'missing route or shot'}
    if route.get('shot_id') not in (None, shot.get('id')):
        return {'status':'STALE_IDENTITY','reason':'shot_id mismatch'}
    if not route.get('media_hash') or route.get('media_hash')!=shot.get('media_hash'):
        return {'status':'STALE_IDENTITY','reason':'media_hash mismatch'}
    if prompt_hash is not None and route.get('prompt_hash')!=prompt_hash:
        return {'status':'STALE_IDENTITY','reason':'prompt_hash mismatch'}
    if contract is not None and route.get('contract') not in (contract, None):
        return {'status':'STALE_IDENTITY','reason':'contract mismatch'}
    if policy is not None and route.get('policy') not in (policy, None):
        return {'status':'STALE_IDENTITY','reason':'policy mismatch'}
    state=route.get('status')
    if state not in RECOVERABLE_ROUTE_STATES:
        return {'status':'NOT_RECOVERABLE','reason':'unsupported route state'}
    key=route.get('editor_request_key')
    if state in COMPLETED_ROUTE_STATES:
        if not key:
            return {'status':'NOT_RECOVERABLE','reason':'completed route missing editor key'}
        if not isinstance(editor_result,dict):
            return {'status':'NOT_RECOVERABLE','reason':'completed route missing editor result'}
        if editor_result.get('editor_request_key',key)!=key or editor_result.get('source_sha256',route['media_hash'])!=route['media_hash']:
            return {'status':'STALE_IDENTITY','reason':'editor result identity mismatch'}
        return {'status':'RECOVERABLE_EDITOR_RESULT','route_status':state,'editor_request_key':key}
    if state=='EDITOR_RESULT_WRITTEN':
        return {'status':'NOT_RECOVERABLE','reason':'editor result required'}
    if receipt is not None:
        if not isinstance(receipt,dict) or receipt.get('state') not in ('COMPLETED','READY'):
            return {'status':'UNRESOLVED_RECEIPT','reason':'receipt is not completed'}
    return {'status':'RECOVERABLE_REQUESTED','route_status':state,'editor_request_key':key}


def checkpoint_status(old, shots, pending=None):
    """Return one actionable, provider-free status for a CP07 checkpoint."""
    old=old if isinstance(old,dict) else {}
    shots=list(shots or [])
    errors=old.get('errors') or []
    pending=pending or (lambda sid:False)
    pending_ids=[s['id'] for s in shots if s.get('id') in old.get('scoped_post_route',{}) and pending(s['id'])]
    blocked=[s for s in shots if s.get('id') in errors or s.get('status') not in ('QC_PASS','QC_COMPLETE')]
    prefix=ready_prefix(shots,errors,pending)
    if pending_ids:
        action='RECONCILE_PENDING_POST'
    elif blocked:
        action='REVIEW_BLOCKING_ERRORS'
    elif prefix and len(prefix)<len(shots):
        action='PREVIEW_READY_PREFIX'
    elif shots:
        action='CONTINUE_PRODUCTION'
    else:
        action='NO_SHOTS'
    return {'action':action,'pending_post_ids':pending_ids,'ready_prefix':prefix,
            'blocking_errors':list(errors),'resume_compatible':bool(old.get('project_id'))}
