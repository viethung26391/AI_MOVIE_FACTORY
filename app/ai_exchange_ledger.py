"""Provider-neutral, secret-free AI exchange receipts.

Receipts are local audit records, not provider authority. Request/response envelopes
are recursively redacted and media is represented by metadata/hashes only.
"""
from __future__ import annotations
import hashlib, json, re, time, uuid
from pathlib import Path
from filelock import FileLock
from .gpt_gateway_link import load, save

SECRET_KEYS=re.compile(r"(?:api[_-]?key|authorization|bearer|token|cookie|secret|password|credential|private[_-]?key|access[_-]?token)",re.I)
MEDIA_KEYS=re.compile(r"(?:data|base64|bytes|blob|content_bytes|media_bytes)",re.I)
MAX_TEXT=20000
TERMINAL={'RECEIVED','FAILED','UNKNOWN','REFUSED'}
VALID={'SUBMIT_PENDING','SENT_CONFIRMED','RECEIVED','FAILED','UNKNOWN','REFUSED'}


def _hash(value):
    return hashlib.sha256(value).hexdigest()


def _canon(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def redact(value,key=''):
    if SECRET_KEYS.search(key): return '[REDACTED_SECRET]'
    if MEDIA_KEYS.search(key):
        if isinstance(value,(bytes,bytearray)): return {'bytes':len(value),'sha256':_hash(bytes(value))}
        return '[REDACTED_MEDIA]'
    if isinstance(value,dict): return {str(k):redact(v,str(k)) for k,v in value.items() if not SECRET_KEYS.search(str(k))}
    if isinstance(value,(list,tuple)): return [redact(v,key) for v in value]
    if isinstance(value,str):
        if len(value)>MAX_TEXT:return {'text_prefix':value[:MAX_TEXT],'truncated':True,'sha256':_hash(value.encode())}
        if re.search(r'(?i)bearer\s+\S+|https?://[^\s]+[?&](?:key|token|auth)=',value): return '[REDACTED_SENSITIVE_TEXT]'
        return value
    if isinstance(value,(int,float,bool)) or value is None:return value
    return str(value)[:MAX_TEXT]


def fingerprint(value,key=''):
    """Full non-secret fingerprint; unlike audit payload it never truncates."""
    if SECRET_KEYS.search(key):return '[SECRET_OMITTED]'
    if MEDIA_KEYS.search(key):
        if isinstance(value,(bytes,bytearray)):return {'bytes':len(value),'sha256':_hash(bytes(value))}
        return '[MEDIA_OMITTED]'
    if isinstance(value,dict):return {str(k):fingerprint(v,str(k)) for k,v in value.items() if not SECRET_KEYS.search(str(k))}
    if isinstance(value,(list,tuple)):return [fingerprint(v,key) for v in value]
    if isinstance(value,str):return value
    if isinstance(value,(int,float,bool)) or value is None:return value
    return str(value)


def exchange_id(project_id,provider,task,model,request_hash):
    raw='|'.join(str(x) for x in (project_id,provider,task,model,request_hash)).encode()
    return 'EX_'+_hash(raw)[:40]


class Ledger:
    def __init__(self,home,project_id):
        self.root=Path(home)/'ai_exchanges'/str(project_id);self.root.mkdir(parents=True,exist_ok=True);self.project_id=project_id
    def path(self,eid):return self.root/(eid+'.json')
    def begin(self,provider,task,model,request,*,request_id='',policy=''):
        safe=redact(request);full=fingerprint(request);rh=_hash(_canon(full));audit_hash=_hash(_canon(safe));eid=exchange_id(self.project_id,provider,task,model,rh);p=self.path(eid)
        with FileLock(str(p)+'.lock',timeout=3):
            if p.exists():
                old=load(p)
                if old.get('request_sha256')!=rh:raise ValueError('AI exchange identity mismatch')
                if old.get('state') in ('UNKNOWN','SENT_CONFIRMED'):raise ValueError('AI exchange unresolved; reconcile before resend')
                if old.get('state') not in ('SUBMIT_PENDING','RECEIVED'):
                    raise ValueError('AI exchange terminal or invalid; review before retry')
                return old
            rec={'schema':'AI_EXCHANGE_V1','exchange_id':eid,'project_id':self.project_id,'provider':provider,'task':task,'model':model,'request_id':request_id,'policy':policy,'state':'SUBMIT_PENDING','send_boundary':False,'request_sha256':rh,'request_bytes':len(_canon(safe)),'request':safe,'response':None,'response_sha256':None,'usage':{},'error_code':None,'created_at':time.time(),'updated_at':time.time()}
            save(p,rec)
            return rec
    def transition(self,eid,state,**fields):
        if state not in VALID:raise ValueError('Invalid AI exchange state')
        p=self.path(eid)
        with FileLock(str(p)+'.lock',timeout=3):
            rec=load(p)
            if rec.get('state') in TERMINAL and state!=rec.get('state'):raise ValueError('AI exchange already terminal')
            if state=='SENT_CONFIRMED':
                if rec.get('state')!='SUBMIT_PENDING' or rec.get('send_boundary'):
                    raise ValueError('AI exchange unresolved or send already claimed')
                rec['send_boundary']=True
            if 'response' in fields:
                result=fields.pop('response')
                safe=redact(result)
                rec['business_response_sha256']=_hash(_canon(result))
                rec['response']=safe;rec['response_sha256']=_hash(_canon(safe));rec['response_bytes']=len(_canon(safe))
            rec.update(fields,state=state,updated_at=time.time());save(p,rec);return rec
    @staticmethod
    def cached_result(rec):
        """Return only an intact, unmodified business response, never a lossy audit."""
        response=rec.get('response')
        if rec.get('state')!='RECEIVED' or not isinstance(response,dict):
            raise ValueError('AI exchange cached business result unavailable')
        digest=_hash(_canon(response))
        if digest!=rec.get('response_sha256') or digest!=rec.get('business_response_sha256'):
            raise ValueError('AI exchange cached business result unavailable; reconcile without resend')
        return response
    def records(self):return [load(p) for p in sorted(self.root.glob('EX_*.json'))]
