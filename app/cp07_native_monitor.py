"""Read-only Native Muse TEXT status, not server heartbeat or media approval."""
import json,re,os
from pathlib import Path
from .cp07_unified_router import digest,require_id
from .cp07_native_output import VERSION,PROTOCOL,LIMIT,strict_object
from . import gpt_gateway_link as link
from .hf16_ai_router import TASK_CAPABILITIES
from .cp07_live_snapshot import safe_id

HEX=re.compile(r'[0-9a-f]{64}\Z')
STATES={'SUBMIT_PENDING','QUEUED','RUNNING','COMPLETED','FAILED','UNKNOWN'}

def read(path,limit):
    if path.resolve()!=path.absolute() or path.is_symlink() or not path.is_file():raise ValueError('NATIVE_MONITOR_PATH')
    with path.open('rb') as f:raw=f.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError('NATIVE_MONITOR_SIZE')
    return raw

def load(path,limit=2_000_000):
    obj=json.loads(read(path,limit))
    if not isinstance(obj,dict):raise ValueError('NATIVE_MONITOR_OBJECT')
    return obj

def one(folder,router):
    tid=require_id(folder.name)
    claim=load(folder/'request.json')
    body={k:v for k,v in claim.items() if k!='sha256'}
    if set(body)!={'identity','request'} or digest(body)!=claim.get('sha256'):raise ValueError('NATIVE_MONITOR_CLAIM')
    ident=body['identity'];q=body['request'];c=q['output_contract']
    if not isinstance(ident,str) or not HEX.fullmatch(ident):raise ValueError('NATIVE_MONITOR_IDENTITY')
    route=load(router/(tid+'.json'))
    plan=route['plan'];task=plan['task']
    if (route.get('schema')!='CP07_UNIFIED_TEXT_V1' or route.get('task_id')!=tid
        or route.get('provider')!='MUSE' or task not in TASK_CAPABILITIES or TASK_CAPABILITIES[task]['kind']!='TEXT'
        or route.get('state') not in ('SEND_CLAIMED','COMPLETED','UNKNOWN','REFUSED')):
        raise ValueError('NATIVE_MONITOR_ROUTE')
    fmt='MARKDOWN' if task=='SCREENPLAY_MARKDOWN' else 'JSON_OBJECT'
    ext='.md' if fmt=='MARKDOWN' else '.json'
    expected={'protocol':PROTOCOL,'format':fmt,'filename':task.lower()+'_'+ident[:16]+ext,'marker':'HF16_NATIVE_'+ident[:32]}
    if (c!=expected or q.get('account_id') is not None or link.sha(q['prompt'].encode())!=q['prompt_sha256']
        or q['id']!=digest({'version':VERSION,'identity':ident,'prompt_sha256':q['prompt_sha256']})):
        raise ValueError('NATIVE_MONITOR_REQUEST')
    row={'id':q['id'],'prompt_sha256':q['prompt_sha256'],'task':task,'state':'SUBMIT_PENDING','semantic_state':None,'account_id':None,
         'stage':None,'native':True,'router_task_id':tid,'router_state':route['state'],
         'updated_at':(folder/'request.json').stat().st_mtime}
    p=folder/'status.json'
    if not p.exists():
        if route['state']!='SEND_CLAIMED':row.update(state='UNKNOWN',semantic_state='RECEIPT_INCOMPLETE')
        return row
    s=load(p,64_000)
    if s.get('id')!=q['id'] or s.get('prompt_sha256')!=q['prompt_sha256'] or s.get('state') not in STATES:
        row.update(state='UNKNOWN',semantic_state='RECEIPT_CONFLICT');return row
    row.update(state=s['state'],account_id=safe_id(s.get('account_id')),stage=safe_id(s.get('stage')),
               updated_at=p.stat().st_mtime)
    # Expose the recovery boundary, not raw exceptions or credentials.
    # Missing boolean observations are unknown, never False by default.
    for key in ('send_boundary','safe_retry','cleanup_pending'):
        row[key]=s.get(key) if type(s.get(key)) is bool else None
    row['error_recorded']=bool(s.get('error'))
    row['native_error_recorded']=bool(s.get('native_error'))
    # Exact known codes only; do not export arbitrary exception strings.
    if s.get('error')=='ValueError':row['error_code']='ValueError'
    if s.get('native_error')=='ARTIFACT_EXPECTED_FILE_NOT_FOUND':
        row['native_error_code']='ARTIFACT_EXPECTED_FILE_NOT_FOUND'
    src=s.get('response_source')
    row['response_source']=src if src in ('BROWSER_DOWNLOAD','DIRECT_LINK','CHAT_JSON','CHAT_REFUSAL','CHAT_REVIEW') else None
    row['output_hash_recorded']=isinstance(s.get('output_sha256'),str) and bool(HEX.fullmatch(s['output_sha256']))
    if row['state']=='UNKNOWN':
        row['recovery_status']='GET_ONLY_NO_RESEND'
        if row['send_boundary'] is True and row['safe_retry'] is False:
            row['recovery_status']='POST_SEND_UNRESOLVED_NO_RESEND'
            if row.get('native_error_code')=='ARTIFACT_EXPECTED_FILE_NOT_FOUND':
                row['recovery_action']='CHECK_EXISTING_RESULT_OR_GATEWAY_RECEIVER'
    observation=s.get('native_review_summary')
    if (row['state']=='UNKNOWN' and row.get('native_error_code')=='ARTIFACT_EXPECTED_FILE_NOT_FOUND'
        and isinstance(observation,dict)
        and set(observation)=={'schema','reason','text_sha256','bytes'}
        and observation['schema']=='HF16_NATIVE_REVIEW_OBSERVATION_V1'
        and observation['reason']=='EXPECTED_FILE_NOT_FOUND'
        and isinstance(observation['text_sha256'],str) and HEX.fullmatch(observation['text_sha256'])
        and type(observation['bytes']) is int and 0<observation['bytes']<=LIMIT):
        row['native_review_summary']=observation
        row['recovery_action']='REVIEW_PRESERVED_RESPONSE_NO_RESEND'
    # Only bounded operational metadata; no prompt, raw error or credential.
    attempt=s.get('attempt')
    if type(attempt) is int and 1<=attempt<=3:row['attempt']=attempt
    history=s.get('history')
    if isinstance(history,list):
        row['history']=[{k:safe_id(h.get(k)) for k in ('account_id','state','stage','error')}
                        | {'attempt':h.get('attempt') if type(h.get('attempt')) is int and 1<=h['attempt']<=3 else None}
                        for h in history[-3:] if isinstance(h,dict)]
    if 'conversation_policy' in q:
        from .cp07_conversation_integration import turn_summary,VERSION as CV
        try:
            if s.get('conversation_policy_version')!=CV:raise ValueError('CONVERSATION_VERSION')
            turns=turn_summary(q,s)
            row['conversation_followup_claims']=len(turns)
            row['conversation_max_turns']=q['conversation_policy']['max_turns']
            row['conversation_state']='FOLLOWUP_CLAIMED' if turns else 'INITIAL_REQUEST'
        except (ValueError,KeyError,TypeError):
            row.update(state='UNKNOWN',semantic_state='CONVERSATION_RECEIPT_CONFLICT');return row
    semantic=s.get('semantic_state')
    if row['state']=='COMPLETED':
        if semantic in ('JSON_RECEIVED','MARKDOWN_RECEIVED'):
            try:
                if s.get('filename')!=c['filename'] or s.get('response_source') not in (('BROWSER_DOWNLOAD','DIRECT_LINK','CHAT_JSON') if c['format']=='JSON_OBJECT' else ('BROWSER_DOWNLOAD','DIRECT_LINK')):
                    raise ValueError('SOURCE')
                raw=read(folder/c['filename'],LIMIT)
                if fmt=='MARKDOWN':
                    from .cp07_creative_markdown import handoff
                    received,ctx=handoff(q,load(folder/'artifact_receipt.json',5_000_000))
                    if received!=raw or semantic!='MARKDOWN_RECEIVED':raise ValueError('MARKDOWN_CONFLICT')
                    text=ctx['creative_draft_markdown'];obj={'source_manifest':ctx['source_manifest']}
                else:
                    if semantic!='JSON_RECEIVED':raise ValueError('JSON_CONFLICT')
                    text,obj=strict_object(raw)
                if (type(s.get('artifact_bytes')) is not int or s['artifact_bytes']!=len(raw)
                    or link.sha(raw)!=s.get('artifact_sha256') or link.sha(text.encode())!=s.get('output_sha256')):
                    raise ValueError('HASH')
                if route['state']=='COMPLETED' and digest(obj)!=route.get('result_sha256'):
                    raise ValueError('ROUTER_RESULT_HASH')
                row['semantic_state']=semantic
            except (ValueError,OSError,TypeError,KeyError,OverflowError):row['semantic_state']='INTEGRITY_ERROR'
        elif semantic=='RESPONSE_REVIEW_REQUIRED':
            try:
                o=s['conversation_observation'];h=o['event_sha256']
                if not isinstance(h,str) or not HEX.fullmatch(h):raise ValueError('EVENT_HASH')
                event=load(folder/('conversation_'+h+'.json'),5_000_000)
                if (event.get('sha256')!=h or digest({k:v for k,v in event.items() if k!='sha256'})!=h
                    or event.get('job_id')!=q['id'] or event.get('prompt_sha256')!=q['prompt_sha256']
                    or event.get('response_sha256')!=s['output_sha256'] or link.sha(event['text'].encode())!=s['output_sha256']
                    or event.get('send_authorized') is not False or event.get('approval_authorized') is not False):
                    raise ValueError('EVENT_INTEGRITY')
                row['semantic_state']='RESPONSE_REVIEW_REQUIRED'
                row['conversation_state']='REVIEW_REQUIRED'
                if event.get('response_source')=='CHAT_REVIEW':
                    if event.get('review_reason')!=s.get('review_reason') or event.get('review_reason') not in ('CLARIFICATION_UNRESOLVED','EXPECTED_FILE_NOT_FOUND') or event.get('conversation_policy_sha256')!=digest(q['conversation_policy']):
                        raise ValueError('REVIEW_REASON_INTEGRITY')
                row['review_reason']=safe_id(s.get('review_reason'))
            except (ValueError,OSError,TypeError,KeyError,AttributeError):
                row.update(state='UNKNOWN',semantic_state='CONVERSATION_RECEIPT_CONFLICT')
        elif semantic=='REFUSED':
            if (s.get('response_source')=='CHAT_REFUSAL' and route.get('state')=='REFUSED'
                and route.get('refusal_job_id')==q['id'] and route.get('refusal_output_sha256')==s.get('output_sha256')):
                row['semantic_state']='REFUSED'
            else:row.update(state='UNKNOWN',semantic_state='RECEIPT_INCOMPLETE')
        else:row.update(state='UNKNOWN',semantic_state='RECEIPT_INCOMPLETE')
    return row

def rows(home,pid,*,scan_limit=4000):
    pid=require_id(pid);home=Path(home).resolve();base=home/'hf16'/pid
    root=base/'native_text_v1';router=base/'unified_text_v1'
    if root.resolve()!=root.absolute() or router.resolve()!=router.absolute() or not root.is_dir():return []
    out=[]
    try:
        with os.scandir(root) as entries:
            for i,e in enumerate(entries):
                if i>=scan_limit:break
                try:
                    if not e.is_dir(follow_symlinks=False):continue
                    folder=Path(e.path)
                    if folder.resolve()!=folder.absolute():continue
                    out.append(one(folder,router))
                except (OSError,ValueError,TypeError,KeyError,OverflowError,AttributeError):continue
    except OSError:pass
    return sorted(out,key=lambda r:r['updated_at'],reverse=True)[:100]
