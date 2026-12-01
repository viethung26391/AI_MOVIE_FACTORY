"""FIX01H: source-bound replacement permission, never invent send evidence."""
import hashlib,json,time
from pathlib import Path
from .hf14_policy import read,write
LEGACY_TIMEOUT='等待生成超时，未出现新的生成结果'

def raw_for(job,response):
    if not isinstance(response,dict):return {}
    raw=response.get('gateway_raw') or {}
    if not isinstance(raw,dict) or job['status'].lower()!='failed':return {}
    if (response.get('jobid')!=job['provider_jobid'] or raw.get('id')!=job['provider_jobid'] or
        raw.get('kind')!=job['kind'] or raw.get('status')!='failed' or response.get('status')!='failed' or
        raw.get(job['kind']+'_request_key')!=hashlib.sha256(job['id'].encode()).hexdigest() or
        raw.get('result') or raw.get('url') or raw.get('media_evidence') or (response.get('result') or {}).get('assets')):return {}
    return raw

def legacy(job,response):
    raw=raw_for(job,response)
    return bool(raw and not raw.get('media_recovery') and raw.get('error')==LEGACY_TIMEOUT and raw.get('last_error',LEGACY_TIMEOUT)==LEGACY_TIMEOUT)

def pre_send(job,response):
    raw=raw_for(job,response);rec=raw.get('media_recovery') or {};hist=rec.get('history') or []
    if not (raw and rec.get('protocol')=='HF16_MEDIA_RECOVERY_V1' and rec.get('send_boundary') is False and hist and not raw.get('requested_account_id')):return False
    if not isinstance(hist,list) or not all(isinstance(x,dict) and x.get('send_boundary') is False for x in hist):return False
    # MEGA07: exact terminal browser preparation failure observed in FIX02C.
    # Generic generation errors after SEND_INTENT, unknown stages or missing
    # account/attempt identity never authorize replacement.
    if raw.get('error')=='MuseGenerationError':
        return browser_prepare_failed(raw,hist)
    if not all(x.get('error_code') in (None,'PROXY_ERROR','SESSION_AUTH_ERROR','POOL_WAIT') for x in hist):return False
    last=hist[-1];code=last.get('error_code')
    if raw.get('error')=='PROXY_ERROR' and code=='PROXY_ERROR':return True
    if raw.get('error')=='POOL_WAIT':return len(hist)==1 and code=='POOL_WAIT' and last.get('stage')=='ACCOUNT_WAIT' and last.get('account_id') is None and last.get('attempt')==0
    # Session auth is a technical preflight only when the immediately preceding stage was SESSION_RENEW.
    if raw.get('error')=='MuseAuthError' and code=='SESSION_AUTH_ERROR':
        return len(hist)>=2 and hist[-2].get('stage')=='SESSION_RENEW' and hist[-2].get('account_id')==last.get('account_id') and hist[-2].get('attempt')==last.get('attempt')
    return False

def browser_prepare_failed(raw,hist):
    if len(hist)<4 or raw.get('error')!='MuseGenerationError':return False
    terminal=hist[-1];account=terminal.get('account_id');attempt=terminal.get('attempt')
    if (not isinstance(account,str) or not account or type(attempt) is not int or attempt<1 or
        terminal.get('stage')!='FAILED' or terminal.get('error_code')!='MuseGenerationError'):return False
    # The final attempt must explicitly record each of the pre-send stages.
    # Earlier proxy/session retries are allowed only if every entry is pre-send
    # and has an allowlisted technical stage/error.
    final=hist[-4:]
    if [x.get('stage') for x in final]!=['SESSION_RENEW','BROWSER_START','BROWSER_PREPARE','FAILED']:return False
    if not all(x.get('account_id')==account and x.get('attempt')==attempt and x.get('send_boundary') is False for x in final):return False
    if any(x.get('error_code') is not None for x in final[:-1]):return False
    return all(x.get('stage') in ('SESSION_RENEW','BROWSER_START','BROWSER_PREPARE','REFERENCE_UPLOAD','PRE_SEND_RETRY','ACCOUNT_WAIT') and
               x.get('error_code') in (None,'PROXY_ERROR','SESSION_AUTH_ERROR','POOL_WAIT') and
               type(x.get('attempt')) is int and 0<=x['attempt']<attempt
               for x in hist[:-4])

def recovery_reason(home,pid,job):
    if refusal_recorded(job):return 'REFUSED_NO_RESEND'
    if pre_send(job,response_for(job)):
        return 'PRE_SEND_REPLACEMENT_ELIGIBLE' if evidence(home,pid,job) else 'SOURCE_EVIDENCE_MISSING'
    if permit(home,pid,job):return 'REVIEWED_LEGACY_REPLACEMENT_ELIGIBLE'
    return 'EXACT_GET_RECONCILIATION_REQUIRED'

def response_for(job):
    try:
        value=json.loads(job.get('response_json') or '{}')
        return value if isinstance(value,dict) else {}
    except (ValueError,TypeError):return {}

def refusal_recorded(job):
    # A refusal indication is a conservative no-send latch, not proof of
    # why the provider refused. Do not turn it into timeout permission.
    raw=response_for(job).get('gateway_raw') or {}
    return (str(job.get('error') or '').strip().upper()=='REFUSED'
            or isinstance(raw,dict) and str(raw.get('error') or '').strip().upper()=='REFUSED')

def evidence(home,pid,job):
    ev=read(Path(home)/'hf14'/pid/'job_evidence'/(job['id']+'.json'))
    if ev.get('job_id')!=job['id'] or ev.get('target')!=job['shot_id'] or ev.get('kind')!=job['kind'] or not ev.get('prompt_sha256') or not isinstance(ev.get('references'),list):return {}
    return ev

def approval_path(home,pid,jid):return Path(home)/'hf16'/pid/'legacy_media_review'/(jid+'.json')
def fingerprint(ev):return hashlib.sha256(json.dumps(ev,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def approve(home,pid,job,response,completed_rejected=False,reason=""):
    # Legacy-only migration: user verifies a finished result in the original thread and rejects it on QC.
    # Not a retry of an uncertain/in-flight request. Keep history; never assert provider receipt.
    reason=str(reason).strip()
    if completed_rejected and not (8<=len(reason)<=1000):raise ValueError("Cần lý do QC cụ thể của kết quả cũ")
    ev=evidence(home,pid,job)
    if not legacy(job,response) or not ev:raise ValueError('Job không đủ bằng chứng định danh để tạo bản thay thế')
    write(approval_path(home,pid,job['id']),{'job_id':job['id'],'provider_jobid':job['provider_jobid'],'evidence_sha256':fingerprint(ev),'decision':'USER_REVIEWED_COMPLETED_REJECTED_NEW_TAKE' if completed_rejected else 'USER_REVIEWED_NO_RESULT_NEW_TAKE','qc_reason':reason if completed_rejected else '', 'evidence_origin':'USER_ATTESTATION_NOT_PROVIDER_RECEIPT','at':time.time()})

def permit(home,pid,job):
    if refusal_recorded(job):return False
    ev=evidence(home,pid,job);response=response_for(job)
    if not ev:return False
    if pre_send(job,response):return True
    a=read(approval_path(home,pid,job['id']))
    return bool(legacy(job,response) and (a.get('decision')=='USER_REVIEWED_NO_RESULT_NEW_TAKE' or (a.get('decision')=='USER_REVIEWED_COMPLETED_REJECTED_NEW_TAKE' and 8<=len(str(a.get('qc_reason','')).strip())<=1000)) and a.get('job_id')==job['id'] and a.get('provider_jobid')==job['provider_jobid'] and a.get('evidence_sha256')==fingerprint(ev))

def check_inputs(home,pid,job,kind,prompt,refs,size,duration):
    ev=evidence(home,pid,job)
    return bool(ev and ev.get('kind')==kind and ev.get('prompt_sha256')==hashlib.sha256(prompt.encode()).hexdigest() and ev.get('references')==[{'asset_id':a['asset_id'],'sha256':a['sha256']} for a in refs] and ev.get('size')==size and ev.get('duration')==duration)
