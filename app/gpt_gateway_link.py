"""Local GPT2API client. No OAuth credentials; no upstream or media calls."""
from __future__ import annotations
import base64, hashlib, io, json, os, re, stat, tempfile, urllib.request, urllib.error, zipfile
from pathlib import Path

MAX_ZIP=16*1024*1024
MAX_REPLY=32*1024*1024
ID=re.compile(r'[A-Za-z0-9_-]{1,120}\Z')
HEX=re.compile(r'[a-f0-9]{32}\Z')
SHA=re.compile(r'[a-f0-9]{64}\Z')
EFFORTS=('default','low','medium','high','xhigh')
class LinkError(ValueError):pass

def require(ok,code):
    if not ok:raise LinkError(code)
def chat_model_allowed(model):
    return isinstance(model, str) and bool(model.strip()) and not any(
        word in model.casefold() for word in ('codex', 'work'))

def require_chat_model(model):
    require(chat_model_allowed(model),'GPT_CHAT_ONLY_POLICY')

def sha(raw):return hashlib.sha256(raw).hexdigest()
def atomic(path,raw):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.tmp-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        from .hf16_cp07_recovery import replace_file
        replace_file(tmp,path)
    finally:
        try:
            if os.path.exists(tmp):os.unlink(tmp)
        except OSError:pass
def save(path,obj):atomic(path,json.dumps(obj,ensure_ascii=False,indent=2).encode())
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))

def inspect(raw,expected_kind):
    require(isinstance(raw,bytes) and len(raw)<=MAX_ZIP,'ZIP_SIZE_INVALID')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members=z.infolist();names=[x.filename for x in members]
            require(len(names)==len({n.lower() for n in names}) and len(names)<=300 and sum(x.file_size for x in members)<=4_000_000,'ZIP_LIMIT')
            for i in members:
                require(re.fullmatch(r'[A-Za-z0-9_.\-/]{1,260}',i.filename) and all(x not in ('','.','..') for x in i.filename.split('/')) and not i.is_dir() and not stat.S_ISLNK(i.external_attr>>16) and not i.flag_bits&1,'ZIP_PATH_INVALID')
                require(i.file_size<=3_145_728 and i.file_size<=max(1,i.compress_size)*200,'ZIP_EXPANSION_LIMIT')
            m=json.loads(z.read('manifest.json'))
            require(m.get('contract')=='HUNGPV_MOVIE_ZIP' and m.get('schema_version')=='3.0' and m.get('task_type')=='PRODUCTION_PACKAGE' and m.get('package_type')==expected_kind,'WRONG_PACKAGE_TYPE')
            require(all(isinstance(m.get(k),str) and ID.fullmatch(m[k]) for k in ('project_id','request_id')) and type(m.get('base_revision')) is int,'INVALID_REQUEST_ID')
            require(all(Path(n).suffix.lower() in ('.json','.md','.txt','.srt') for n in names),'REQUEST_HAS_MEDIA_USE_MANUAL_ZIP' if expected_kind=='REQUEST' else 'DRAFT_HAS_MEDIA')
            entries=m.get('files');require(isinstance(entries,list),'MANIFEST_FILES_INVALID')
            declared={}
            for e in entries:
                n=e['path'];require(n not in declared and n!='manifest.json' and n in names,'MANIFEST_PATH_INVALID');b=z.read(n)
                require(len(b)==e['bytes'] and sha(b)==e['sha256'],'MANIFEST_HASH_MISMATCH');declared[n]=True
            require(set(names)==set(declared)|{'manifest.json'},'UNDECLARED_FILES')
            return m
    except LinkError:raise
    except Exception:raise LinkError('INVALID_ZIP') from None

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class Client:
    def __init__(self,key,port=8766):
        require(type(port) is int and 1<=port<=65535,'INVALID_PORT')
        require(isinstance(key,str) and 20<=len(key)<=256 and not any(c.isspace() for c in key),'LOCAL_KEY_REQUIRED')
        self.key=key;self.base=f'http://127.0.0.1:{port}';self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def call(self,path,body=None):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('GPT_LEGACY_GATEWAY')
        require(path in ('/health','/accounts','/workflows','/jobs') or re.fullmatch(r'/jobs/[a-f0-9]{32}(/result)?',path) or re.fullmatch(r'/jobs/by-idem/[A-Za-z0-9_-]{1,120}',path),'PATH_INVALID')
        if path == '/jobs' and body is not None:
            require(isinstance(body,dict),'INVALID_JOB_BODY')
            require_chat_model(body.get('model'))
            if 'mode' in body:require_chat_model(body['mode'])
        data=None if body is None else json.dumps(body,ensure_ascii=False,separators=(',',':')).encode()
        req=urllib.request.Request(self.base+path,data=data,headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json','Accept':'application/json'},method='GET' if data is None else 'POST')
        try:
            with self.opener.open(req,timeout=10) as r:
                raw=r.read(MAX_REPLY+1);require(len(raw)<=MAX_REPLY,'GATEWAY_REPLY_LIMIT');obj=json.loads(raw);require(isinstance(obj,dict),'INVALID_GATEWAY_REPLY');return obj
        except urllib.error.HTTPError as e:
            code=''
            try:
                value=json.loads(e.read(4096)).get('error','');code=value if isinstance(value,str) and re.fullmatch(r'[A-Za-z0-9_]{1,100}',value) else ''
            except Exception:pass
            raise LinkError(f'GATEWAY_HTTP_{e.code}'+(' '+code if code else '')) from None
        except LinkError:raise
        except Exception:raise LinkError('GATEWAY_UNREACHABLE_OR_INVALID_RESPONSE') from None
    def catalog(self):
        return self.call('/health'),self.call('/accounts').get('accounts',[]),self.call('/workflows').get('workflows',[])
    def submit(self,raw,account,model,effort,workflow):
        require_chat_model(model)
        m=inspect(raw,'REQUEST');require(isinstance(account,str) and ID.fullmatch(account),'INVALID_ACCOUNT');require(isinstance(model,str) and 0<len(model)<=200,'INVALID_MODEL');require(effort in EFFORTS and isinstance(workflow,str) and SHA.fullmatch(workflow),'INVALID_SETTINGS')
        body={'idem':m['request_id'],'account':account,'project':m['project_id'],'model':model,'effort':effort,'workflow':workflow,'request_b64':base64.b64encode(raw).decode()}
        obj=self.call('/jobs',body);jid=obj.get('job_id');require(isinstance(jid,str) and HEX.fullmatch(jid),'INVALID_JOB_ID');return jid
    def same_gateway(self,record):
        h=self.call('/health');require(h.get('gateway_id')==record.get('gateway_id') and bool(record.get('gateway_id')),'GATEWAY_DATABASE_CHANGED');return h
    def lookup(self,record):
        self.same_gateway(record)
        require(ID.fullmatch(record['request_id']),'INVALID_REQUEST_ID')
        obj=self.call('/jobs/by-idem/'+record['request_id']);jid=obj.get('id');require(isinstance(jid,str) and HEX.fullmatch(jid),'INVALID_JOB_ID');require(obj.get('project')==record['project_id'] and obj.get('account')==record['account'] and obj.get('model')==record['model'] and obj.get('kind')=='MOVIE_DRAFT','JOB_IDENTITY_MISMATCH');return jid
    def status(self,jid,record,result=False):
        require(isinstance(jid,str) and HEX.fullmatch(jid),'INVALID_JOB_ID');self.same_gateway(record);obj=self.call('/jobs/'+jid+('/result' if result else ''))
        require(obj.get('id')==jid and obj.get('project')==record['project_id'] and obj.get('account')==record['account'] and obj.get('model')==record['model'] and obj.get('kind')=='MOVIE_DRAFT','JOB_IDENTITY_MISMATCH');return obj
    def result(self,jid,record):
        obj=self.status(jid,record,True);require(obj.get('state')=='DRAFT_READY','DRAFT_NOT_READY')
        try:raw=base64.b64decode(obj['draft_zip_b64'],validate=True)
        except Exception:raise LinkError('INVALID_DRAFT_BASE64') from None
        m=inspect(raw,'PRODUCTION_PACKAGE');require(all(m[k]==record[k] for k in ('project_id','request_id','base_revision')),'DRAFT_REQUEST_MISMATCH');return raw
