"""A3A: provider-neutral output selection and Muse native document intake.

Explicit adapter for future Studio activation. No project migration, no
automatic fallback, no new provider dispatch on existing claims.
"""
import base64,json,re,time
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,require_id,RouteError,TextEndpoint
from .hf16_ai_router import TASK_CAPABILITIES,MuseRefused
from .hf16_collaboration import refusal
from .hf16_muse_contract import build

VERSION='CP07_NATIVE_JSON_V1'
PROTOCOL='HF16_NATIVE_ARTIFACT_V1'
LIMIT=1500000

def output_format(task):
    cap=TASK_CAPABILITIES.get(task)
    if cap is None:raise RouteError('OUTPUT_TASK_UNKNOWN')
    if task=='SCREENPLAY_MARKDOWN':return 'MARKDOWN'
    if cap['kind']=='TEXT':return 'JSON_OBJECT'
    return cap['kind']  # Existing media and local paths remain separate.

def strict_object(raw):
    if not isinstance(raw,bytes) or not 0<len(raw)<=LIMIT:raise RouteError('NATIVE_SIZE')
    text=raw.decode('utf-8-sig')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise RouteError('NATIVE_DUPLICATE_KEY')
            d[k]=v
        return d
    def invalid(_):raise RouteError('NATIVE_NONFINITE')
    obj=json.loads(text,object_pairs_hook=unique,parse_constant=invalid)
    if not isinstance(obj,dict):raise RouteError('NATIVE_JSON_OBJECT_REQUIRED')
    digest(obj)
    return text,obj

def make_request(pid,task_id,task,context,instruction):
    pid=require_id(pid);task_id=require_id(task_id)
    if output_format(task)!='JSON_OBJECT':raise RouteError('NATIVE_TEXT_ONLY')
    identity=digest({'version':VERSION,'project':pid,'task_id':task_id,'task':task,'context':context,'instruction':instruction})
    # Keep logical identity on the original instruction. Only new native
    # requests use the delivery-compatible wording; persisted claims stay exact.
    delivery_instruction=instruction.replace(
        'do not generate media, call tools, create files, or claim tested capabilities.',
        'do not generate media, call external tools, or claim tested capabilities. The requested JSON result attachment is the sole permitted file output.')
    prompt,_=build(task,context,delivery_instruction)
    filename=task.lower()+'_'+identity[:16]+'.json'
    marker='HF16_NATIVE_'+identity[:32]
    prompt+=('\nOUTPUT DELIVERY: Attach the actual downloadable JSON file named '+filename+
             '. The file must contain exactly the one JSON object required by the instructions above. '
             'Preserve the full requested schema and all content. Do not replace the result with a summary. '
             'Request reference: '+marker)
    if not 0<len(prompt.encode())<=512000 or prompt.count(marker)!=1:raise RouteError('NATIVE_PROMPT_LIMIT_OR_MARKER')
    req={'id':digest({'version':VERSION,'identity':identity,'prompt_sha256':link.sha(prompt.encode())}),
         'prompt':prompt,'prompt_sha256':link.sha(prompt.encode()),'account_id':None,
         'output_contract':{'protocol':PROTOCOL,'format':'JSON_OBJECT','filename':filename,'marker':marker}}
    return identity,req

def verify_identity(req,r):
    if (not isinstance(r,dict) or r.get('id')!=req['id'] or r.get('prompt_sha256')!=req['prompt_sha256']
        or r.get('fingerprint')!=link.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode())
        or r.get('output_contract')!=req['output_contract']):
        raise RouteError('NATIVE_RECEIPT_IDENTITY')

def native_review_summary(req,r):
    """Verify private post-send observation; never accept it as a result."""
    if 'native_review' not in r:return None
    verify_identity(req,r)
    o=r['native_review']
    keys={'schema','reason','text','text_sha256','bytes','id','fingerprint','prompt_sha256','attempt','output_contract'}
    if (not isinstance(o,dict) or set(o)!=keys or r.get('state')!='UNKNOWN'
        or r.get('send_boundary') is not True or r.get('safe_retry') is not False
        or any(r.get(k) for k in ('text','output_sha256','response_source','native_artifact'))
        or r.get('native_error')!='ARTIFACT_EXPECTED_FILE_NOT_FOUND'
        or o['schema']!='HF16_NATIVE_REVIEW_OBSERVATION_V1'
        or o['reason']!='EXPECTED_FILE_NOT_FOUND'
        or any(o[k]!=r.get(k) for k in ('id','fingerprint','prompt_sha256','attempt','output_contract'))
        or type(o['attempt']) is not int or not 1<=o['attempt']<=3
        or not isinstance(o['text'],str) or not o['text'].strip() or refusal(o['text'])):
        raise RouteError('NATIVE_REVIEW_OBSERVATION_INVALID')
    try:raw=o['text'].encode('utf-8')
    except UnicodeError:raise RouteError('NATIVE_REVIEW_OBSERVATION_INVALID') from None
    if type(o['bytes']) is not int or not 0<len(raw)<=LIMIT or o['bytes']!=len(raw) or o['text_sha256']!=link.sha(raw):
        raise RouteError('NATIVE_REVIEW_OBSERVATION_HASH')
    return {k:o[k] for k in ('schema','reason','text_sha256','bytes')}


def verify_result(req,r):
    verify_identity(req,r)
    if r.get('state')!='COMPLETED' or r.get('cleanup_pending'):raise RouteError('NATIVE_NOT_COMPLETE')
    text=r.get('text')
    if not isinstance(text,str) or not 0<len(text.encode())<=LIMIT or link.sha(text.encode())!=r.get('output_sha256'):
        raise RouteError('NATIVE_TEXT_HASH')
    if r.get('response_source')=='CHAT_REFUSAL':
        if 'native_artifact' in r or not refusal(text):raise RouteError('NATIVE_REFUSAL_INTEGRITY')
        raise MuseRefused(req['id'],text)
    if r.get('response_source')=='CHAT_REVIEW':
        verify_review(req,r)
        raise RouteError('NATIVE_CHAT_REVIEW_REQUIRED_NO_RESEND')
    if r.get('response_source') not in ('BROWSER_DOWNLOAD','DIRECT_LINK','CHAT_JSON'):raise RouteError('NATIVE_SOURCE')
    a=r.get('native_artifact');c=req['output_contract']
    if not isinstance(a,dict) or any(a.get(k)!=c[k] for k in ('protocol','format','filename')):
        raise RouteError('NATIVE_ARTIFACT_CONTRACT')
    encoded=a.get('content_b64')
    if not isinstance(encoded,str) or len(encoded)>LIMIT*4//3+8:raise RouteError('NATIVE_ARTIFACT_SIZE')
    raw=base64.b64decode(encoded,validate=True)
    if type(a.get('bytes')) is not int or len(raw)!=a['bytes'] or link.sha(raw)!=a.get('sha256'):
        raise RouteError('NATIVE_ARTIFACT_HASH')
    decoded,obj=strict_object(raw)
    if decoded!=text:raise RouteError('NATIVE_TEXT_FILE_CONFLICT')
    if r.get('response_source')=='CHAT_JSON' and (c['format']!='JSON_OBJECT' or obj.get('schema')=='CP07_CONVERSATION_QUESTION_V1' or obj.get('kind') in ('CLARIFICATION','OPTIONS','CONFIRMATION')):
        raise RouteError('NATIVE_INLINE_NOT_RESULT')
    return raw,obj

def verify_review(req,r):
    verify_identity(req,r)
    text=r.get('text')
    if (not req.get('conversation_policy') or r.get('state')!='COMPLETED' or r.get('cleanup_pending')
        or r.get('response_source')!='CHAT_REVIEW' or 'native_artifact' in r
        or r.get('review_reason') not in ('CLARIFICATION_UNRESOLVED','EXPECTED_FILE_NOT_FOUND')
        or r.get('conversation_policy_sha256')!=digest(req['conversation_policy'])
        or not isinstance(text,str) or not 0<len(text.encode())<=LIMIT or refusal(text)
        or link.sha(text.encode())!=r.get('output_sha256')):
        raise RouteError('NATIVE_CHAT_REVIEW_INTEGRITY')
    return text


def exact_file(path,raw):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_bytes()!=raw)):
        raise RouteError('NATIVE_LOCAL_FILE_CHANGED')
    if not path.exists():link.atomic(path,raw)

def conversation_event(folder,req,r,semantic=None):
    """Persist exact verified response evidence, never a send/approval claim."""
    from .cp07_conversation import observe
    verify_identity(req,r)
    text=r.get('text')
    if (r.get('state')!='COMPLETED' or r.get('cleanup_pending') or
        not isinstance(text,str) or len(text.encode())>LIMIT or
        link.sha(text.encode())!=r.get('output_sha256')):
        return None
    artifact=[]
    if semantic in ('JSON_RECEIVED','MARKDOWN_RECEIVED'):
        a=r['native_artifact']
        artifact=[{'name':a['filename'],'sha256':a['sha256'],'bytes':a['bytes']}]
    if semantic=='MARKDOWN_RECEIVED':
        # A question inside a screenplay document is not a chat clarification.
        obs={'kind':'ARTIFACT_REVIEW','refusal_latched':False,'artifacts':artifact}
    elif semantic=='REFUSED':
        obs=observe(text,prior_refused=True)
    elif r.get('native_artifact') is not None and not artifact:
        obs={'kind':'UNVERIFIED_RESPONSE','refusal_latched':False,'artifacts':[]}
    else:
        obs=observe(text,attachments=artifact)
    body={'schema':'CP07_NATIVE_CONVERSATION_EVENT_V1','job_id':req['id'],
          'prompt_sha256':req['prompt_sha256'],'fingerprint':r['fingerprint'],
          'response_sha256':r['output_sha256'],'response_source':r.get('response_source'),
          'text':text,'observation':obs,'send_authorized':False,'approval_authorized':False}
    if r.get('response_source')=='CHAT_REVIEW':
        verify_review(req,r)
        body['review_reason']=r['review_reason']
        body['conversation_policy_sha256']=r['conversation_policy_sha256']
    h=digest(body);event=folder/('conversation_'+h+'.json')
    exact_file(event,json.dumps(dict(body,sha256=h),sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
    return {'kind':obs['kind'],'event_sha256':h,'response_sha256':r['output_sha256'],
            'refusal_latched':obs['refusal_latched'],'send_authorized':False,'approval_authorized':False}


def safe_retry_allowed(req,r,caps):
    """Only a fresh authenticated, exact pre-send FAILED receipt authorizes retry."""
    verify_identity(req,r)
    attempt=r.get('attempt')
    limit=caps.get('max_attempts')
    if (caps.get('safe_retry_v1') is not True or type(limit) is not int or not 1<=limit<=3
        or type(attempt) is not int or not 1<=attempt<limit
        or r.get('state')!='FAILED' or r.get('send_boundary') is not False
        or r.get('safe_retry') is not True or r.get('cleanup_pending') is not False
        or r.get('requested_account_id') is not None or req.get('account_id') is not None
        or r.get('text') is not None or r.get('native_artifact') is not None
        or r.get('response_source') is not None):
        return False
    if r.get('error')=='MuseProxyError':
        return (caps.get('pre_send_proxy_retry') is True and r.get('stage')=='SESSION_RENEW'
            and isinstance(r.get('account_id'),str)
            and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,120}',r['account_id'])))
    return r.get('error') in ('PermissionError','RESTART_BEFORE_SEND')

def retry_claim(folder,req,r):
    """Persist exactly one retry intent per observed attempt before network I/O.
    A crash, timeout or rejected POST never permits another POST for that attempt.
    """
    p=folder/('retry_attempt_'+str(r['attempt'])+'.claim')
    body={'job_id':req['id'],'fingerprint':r['fingerprint'],'attempt':r['attempt'],
          'account_id':r.get('account_id'),'error':r['error'],'send_boundary':False}
    if p.is_symlink() or p.exists():raise RouteError('NATIVE_RETRY_ALREADY_CLAIMED_GET_ONLY')
    link.save(p,dict(body,sha256=digest(body)))

class NativeMuseJSON:
    def __init__(self,client,home,pid):
        self.client=client;self.pid=require_id(pid)
        self.home=Path(home).resolve()
        self.root=self.home/'hf16'/pid/'native_text_v1'
        if self.root.resolve()!=self.root.absolute():raise RouteError('NATIVE_SCOPE')
    def capabilities(self):
        c=self.client._request('GET','/v1/hf16/text/capabilities',timeout=10)
        if (c.get('protocol')!='HF16_TEXT_V1' or c.get('native_artifact_protocol')!=PROTOCOL
            or 'JSON_OBJECT' not in c.get('native_artifact_formats',[])
            or type(c.get('max_prompt_bytes')) is not int or type(c.get('native_artifact_max_bytes')) is not int
            or c['native_artifact_max_bytes']<=0):
            raise RouteError('NATIVE_CAPABILITY_REQUIRED')
        return c
    def endpoint(self,connection_id,model_id,ready):
        def check():
            ok=ready()
            if type(ok) is not bool:raise RouteError('NATIVE_READINESS_INVALID')
            if ok:self.capabilities()
            return ok
        def only_id(*_):raise RouteError('NATIVE_TASK_ID_REQUIRED')
        return TextEndpoint('MUSE',connection_id,model_id,check,only_id,run_with_id=self.run,
                            recover_with_id=self.recover,recover_result_with_id=self.recover_result)
    def request_for(self,task_id,task,context,instruction):
        return make_request(self.pid,task_id,task,context,instruction)
    def contract_for(self,task,identity):
        return {'protocol':PROTOCOL,'format':'JSON_OBJECT',
                'filename':task.lower()+'_'+identity[:16]+'.json','marker':'HF16_NATIVE_'+identity[:32]}
    def receive(self,folder,req,r):
        raw,obj=verify_result(req,r)
        exact_file(folder/req['output_contract']['filename'],raw)
        return obj,'JSON_RECEIVED'
    def recover(self,task_id,task,context,instruction):
        # Cannot create a new claim or submit a new job through recovery.
        return self.run(task_id,task,context,instruction,resume_only=True)
    def recover_result(self,task_id,task,context,instruction):
        # A durable router result hash means the original task already returned
        # a result. Only one authenticated GET of that completed job is allowed.
        return self.run(task_id,task,context,instruction,resume_only=True,completed_only=True)

    def run(self,task_id,task,context,instruction,*,clock=time.monotonic,sleep=time.sleep,resume_only=False,completed_only=False):
        if completed_only and not resume_only:raise RouteError('NATIVE_COMPLETED_ONLY_REQUIRES_CLAIM')
        task_id=require_id(task_id)
        if self.root.resolve()!=self.root.absolute():raise RouteError('NATIVE_SCOPE')
        self.root.mkdir(parents=True,exist_ok=True)
        folder=self.root/task_id
        if folder.resolve()!=folder.absolute():raise RouteError('NATIVE_TASK_SCOPE')
        folder.mkdir(exist_ok=True)
        claim=folder/'request.json'
        with FileLock(str(folder/'task.lock'),timeout=0):
            identity=digest({'version':VERSION,'project':self.pid,'task_id':task_id,'task':task,'context':context,'instruction':instruction})
            if claim.is_symlink():raise RouteError('NATIVE_CLAIM_LINK')
            new=not claim.exists()
            if new and resume_only:raise RouteError('NATIVE_MISSING_CLAIM_NO_RESEND')
            if new:
                if any(p.name!='task.lock' for p in folder.iterdir()):raise RouteError('NATIVE_ORPHAN_NO_SEND')
                identity,req=self.request_for(task_id,task,context,instruction)
                caps=self.capabilities()
                if caps.get('inline_json_receipt_v1') is True and req['output_contract']['format']=='JSON_OBJECT':
                    # Only for a newly claimed JSON job with advertised support.
                    # Replace the contradictory attachment-first delivery instruction,
                    # not the task/schema/marker or historical persisted request.
                    contract=req['output_contract']
                    old=('Attach the actual downloadable JSON file named '+contract['filename']+
                         '. The file must contain exactly the one JSON object required by the instructions above.')
                    new=('Return exactly one complete JSON object directly in chat, without Markdown fences or prose. '
                         'If direct JSON delivery is unavailable, attach the actual downloadable JSON file named '+
                         contract['filename']+'. Either delivery must contain exactly the requested JSON object.')
                    if req['prompt'].count(old)!=1:raise RouteError('NATIVE_DELIVERY_INSTRUCTION_INVALID')
                    prompt=req['prompt'].replace(old,new,1)
                    req=dict(req,prompt=prompt,prompt_sha256=link.sha(prompt.encode()))
                    req['id']=digest({'version':VERSION,'identity':identity,'prompt_sha256':req['prompt_sha256']})
                from .cp07_conversation_integration import verified_policy,decorate
                policy=verified_policy(self.home,self.pid,task,context)
                req=decorate(req,identity,policy,caps)
                if len(req['prompt'].encode())>caps['max_prompt_bytes']:raise RouteError('NATIVE_PROMPT_CAP')
                envelope={'identity':identity,'request':req}
                link.save(claim,dict(envelope,sha256=digest(envelope)))
                self.client._request('POST','/v1/hf16/text/jobs',json=req,timeout=30)
            else:
                saved=link.load(claim);req=saved['request']
                envelope={'identity':identity,'request':req}
                expected_contract=self.contract_for(task,identity)
                if (saved!=dict(envelope,sha256=digest(envelope)) or link.sha(req['prompt'].encode())!=req['prompt_sha256']
                    or req.get('id')!=digest({'version':VERSION,'identity':identity,'prompt_sha256':req['prompt_sha256']})
                    or req.get('output_contract')!=expected_contract or req.get('account_id') is not None):
                    raise RouteError('NATIVE_CLAIM_CHANGED_NO_RESEND')
            # A previously verified refusal is terminal even if this adapter is
            # invoked directly rather than through the Router's REFUSED latch.
            refused=folder/'refusal_receipt.json'
            if refused.is_symlink():raise RouteError('NATIVE_REFUSAL_RECEIPT_LINK')
            if refused.exists():
                verify_result(req,link.load(refused))
                raise RouteError('NATIVE_REFUSAL_RECEIPT_CONFLICT')
            deadline=clock()+1850
            while clock()<deadline:
                r=self.client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
                verify_identity(req,r)
                state=r.get('state')
                if completed_only and (state!='COMPLETED' or r.get('cleanup_pending') is not False):
                    raise RouteError('NATIVE_COMPLETED_RESULT_UNAVAILABLE_NO_RESEND')
                status={k:r.get(k) for k in ('id','prompt_sha256','state','stage','account_id','native_error','response_source','output_sha256',
                    'error','attempt','send_boundary','safe_retry','cleanup_pending','updated_at')}
                observation_summary=native_review_summary(req,r)
                if observation_summary is not None:
                    status['native_review_summary']=observation_summary
                from .cp07_conversation_integration import turn_summary
                turns=turn_summary(req,r)
                if 'conversation_policy' in req:
                    previous=link.load(folder/'status.json') if (folder/'status.json').is_file() else {}
                    earlier=previous.get('conversation_turns',[])
                    if earlier!=turns[:len(earlier)]:
                        raise RouteError('CONVERSATION_TURN_HISTORY_CHANGED_NO_RESEND')
                    status['conversation_turns']=turns
                    status['conversation_policy_version']=req['conversation_policy']['protocol']
                # Only bounded structural failure history, never raw errors or credentials.
                history=r.get('history')
                if isinstance(history,list):
                    status['history']=[{k:x.get(k) for k in ('attempt','state','stage','error','account_id')}
                                       for x in history[-3:] if isinstance(x,dict)]
                if state=='COMPLETED' and not r.get('cleanup_pending'):
                    if r.get('response_source')=='CHAT_REVIEW':
                        verify_review(req,r)
                        observation=conversation_event(folder,req,r)
                        status.update(semantic_state='RESPONSE_REVIEW_REQUIRED',conversation_observation=observation,
                                      review_reason=r['review_reason'])
                        link.save(folder/'status.json',status)
                        raise RouteError('NATIVE_CHAT_REVIEW_REQUIRED_NO_RESEND')
                    try:obj,semantic=self.receive(folder,req,r)
                    except MuseRefused:
                        status['semantic_state']='REFUSED'
                        link.save(folder/'status.json',status)
                        # Preserve the exact verified refusal for future explicit diagnostics.
                        # Failure of an optional evidence write must not change terminal state.
                        try:
                            keys=('id','prompt_sha256','fingerprint','state','cleanup_pending','output_contract','text','output_sha256','response_source','account_id','attempt','send_boundary','safe_retry')
                            exact_file(folder/'refusal_receipt.json',json.dumps({k:r.get(k) for k in keys},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode())
                        except (OSError,ValueError,TypeError):
                            pass
                        try:
                            observation=conversation_event(folder,req,r,'REFUSED')
                            if observation:
                                status['conversation_observation']=observation
                                link.save(folder/'status.json',status)
                        except (OSError,ValueError,TypeError,KeyError):pass
                        raise
                    except (ValueError,TypeError,KeyError) as ex:
                        # Unrecognized/missing output contract is still not a production
                        # result. Preserve diagnostic text without starting a new job.
                        try:
                            observation=conversation_event(folder,req,r)
                            if observation:
                                status['conversation_observation']=observation
                                status['semantic_state']='RESPONSE_REVIEW_REQUIRED'
                                link.save(folder/'status.json',status)
                        except (OSError,ValueError,TypeError,KeyError):pass
                        raise
                    observation=conversation_event(folder,req,r,semantic)
                    if observation:
                        status['conversation_observation']=observation
                        if semantic=='JSON_RECEIVED' and observation['kind'] in ('CLARIFICATION','OPTIONS','CONFIRMATION'):
                            status['semantic_state']='RESPONSE_REVIEW_REQUIRED'
                            link.save(folder/'status.json',status)
                            raise RouteError('NATIVE_CLARIFICATION_REVIEW_REQUIRED_NO_RESEND')
                    path=folder/req['output_contract']['filename']
                    a=r['native_artifact']
                    status.update(semantic_state=semantic,filename=path.name,artifact_sha256=a['sha256'],artifact_bytes=a['bytes'])
                    link.save(folder/'status.json',status)
                    return obj
                link.save(folder/'status.json',status)
                if state=='FAILED' and not r.get('cleanup_pending'):
                    caps=self.capabilities() if r.get('safe_retry') is True and r.get('send_boundary') is False else {}
                    if safe_retry_allowed(req,r,caps):
                        retry_claim(folder,req,r)
                        print('NATIVE SAFE RETRY',req['id'][:12],'attempt',r['attempt']+1,'previous account',r.get('account_id'),flush=True)
                        # Gateway enforces exact fingerprint, atomic admission, quarantine
                        # and excludes prior failing proxy accounts. No new account pin.
                        ack=self.client._request('POST','/v1/hf16/text/jobs/'+req['id']+'/retry',json=req,timeout=30)
                        verify_identity(req,ack)
                        if type(ack.get('attempt')) is not int or ack['attempt']!=r['attempt']+1:
                            raise RouteError('NATIVE_RETRY_NOT_CONFIRMED_GET_ONLY')
                        deadline=clock()+1850
                        continue
                    raise RouteError('NATIVE_TERMINAL_NO_RESEND')
                if state=='UNKNOWN':
                    raise RouteError('NATIVE_TERMINAL_NO_RESEND')
                if state not in ('QUEUED','RUNNING','FAILED','COMPLETED'):raise RouteError('NATIVE_STATE_INVALID')
                sleep(3)
            raise RouteError('NATIVE_TIMEOUT_NO_RESEND')
