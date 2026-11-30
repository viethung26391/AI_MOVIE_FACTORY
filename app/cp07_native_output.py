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
    prompt,_=build(task,context,instruction)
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

def verify_result(req,r):
    verify_identity(req,r)
    if r.get('state')!='COMPLETED' or r.get('cleanup_pending'):raise RouteError('NATIVE_NOT_COMPLETE')
    text=r.get('text')
    if not isinstance(text,str) or not 0<len(text.encode())<=LIMIT or link.sha(text.encode())!=r.get('output_sha256'):
        raise RouteError('NATIVE_TEXT_HASH')
    if r.get('response_source')=='CHAT_REFUSAL':
        if 'native_artifact' in r or not refusal(text):raise RouteError('NATIVE_REFUSAL_INTEGRITY')
        raise MuseRefused(req['id'],text)
    if r.get('response_source') not in ('BROWSER_DOWNLOAD','DIRECT_LINK'):raise RouteError('NATIVE_SOURCE')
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
    return raw,obj

def exact_file(path,raw):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.read_bytes()!=raw)):
        raise RouteError('NATIVE_LOCAL_FILE_CHANGED')
    if not path.exists():link.atomic(path,raw)

class NativeMuseJSON:
    def __init__(self,client,home,pid):
        self.client=client;self.pid=require_id(pid)
        self.root=Path(home).resolve()/'hf16'/pid/'native_text_v1'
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
        return TextEndpoint('MUSE',connection_id,model_id,check,only_id,run_with_id=self.run)
    def run(self,task_id,task,context,instruction,*,clock=time.monotonic,sleep=time.sleep):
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
            if new:
                if any(p.name!='task.lock' for p in folder.iterdir()):raise RouteError('NATIVE_ORPHAN_NO_SEND')
                identity,req=make_request(self.pid,task_id,task,context,instruction)
                caps=self.capabilities()
                if len(req['prompt'].encode())>caps['max_prompt_bytes']:raise RouteError('NATIVE_PROMPT_CAP')
                envelope={'identity':identity,'request':req}
                link.save(claim,dict(envelope,sha256=digest(envelope)))
                self.client._request('POST','/v1/hf16/text/jobs',json=req,timeout=30)
            else:
                saved=link.load(claim);req=saved['request']
                envelope={'identity':identity,'request':req}
                if saved!=dict(envelope,sha256=digest(envelope)) or link.sha(req['prompt'].encode())!=req['prompt_sha256']:
                    raise RouteError('NATIVE_CLAIM_CHANGED_NO_RESEND')
            deadline=clock()+1850
            while clock()<deadline:
                r=self.client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
                verify_identity(req,r)
                state=r.get('state')
                status={k:r.get(k) for k in ('id','prompt_sha256','state','stage','account_id','native_error','response_source','output_sha256')}
                if state=='COMPLETED' and not r.get('cleanup_pending'):
                    try:raw,obj=verify_result(req,r)
                    except MuseRefused:
                        status['semantic_state']='REFUSED'
                        link.save(folder/'status.json',status)
                        raise
                    path=folder/req['output_contract']['filename']
                    exact_file(path,raw)
                    a=r['native_artifact']
                    status.update(semantic_state='JSON_RECEIVED',filename=path.name,artifact_sha256=a['sha256'],artifact_bytes=a['bytes'])
                    link.save(folder/'status.json',status)
                    return obj
                link.save(folder/'status.json',status)
                if state in ('FAILED','UNKNOWN') and not r.get('cleanup_pending'):
                    raise RouteError('NATIVE_TERMINAL_NO_RESEND')
                if state not in ('QUEUED','RUNNING','FAILED','COMPLETED'):raise RouteError('NATIVE_STATE_INVALID')
                sleep(3)
            raise RouteError('NATIVE_TIMEOUT_NO_RESEND')
