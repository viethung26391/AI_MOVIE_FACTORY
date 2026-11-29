"""FIX03 P3A: same-user Windows DPAPI vault, independent of production.

Secrets never written as plaintext. Public snapshots expose only connection
metadata. No health claims, paid probes, pool config migration or live
activation. A retired connection ID cannot be reused for another key.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from filelock import FileLock
from . import managed_common as managed
from .cp07_unified_router import RouteError,require_id,digest
from .ai_provider_adapters import ClaudeHttpTransport,GeminiHttpTransport

SCHEMA='CP07_API_VAULT_V1'
MAX_BYTES=2*1024*1024
MAX_CONNECTIONS=128
MAX_RETIRED=8192

def need(ok,code):
    if not ok:raise RouteError(code)

def meta(provider,group_id,model_id,base_url,max_output_tokens,enabled):
    need(provider in ('CLAUDE','GEMINI'),'VAULT_TEXT_PROVIDER_REQUIRED')
    require_id(group_id)
    need(isinstance(model_id,str) and 0<len(model_id)<=200 and model_id.strip()==model_id and
         all(32<=ord(c)<127 for c in model_id),'VAULT_MODEL_INVALID')
    if provider=='GEMINI':
        import re
        need(re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',model_id) is not None,'VAULT_MODEL_INVALID')
        need(base_url is None,'VAULT_GEMINI_OFFICIAL_ONLY')
    else:
        need(isinstance(base_url,str) and 0<len(base_url)<=300 and all(33<=ord(c)<=126 for c in base_url),'VAULT_HTTPS_ORIGIN_REQUIRED')
        try:
            p=urlsplit(base_url)
            port=p.port
            valid=(p.scheme=='https' and bool(p.hostname) and p.username is None and p.password is None and
                   not p.query and not p.fragment and p.path in ('','/') and
                   not any(c in p.netloc for c in ('\\','%','@')) and (port is None or 1<=port<=65535))
        except ValueError:valid=False
        need(valid,'VAULT_HTTPS_ORIGIN_REQUIRED')
        base_url=base_url.rstrip('/')
    need(type(max_output_tokens) is int and 1<=max_output_tokens<=131072,'VAULT_OUTPUT_BUDGET')
    need(type(enabled) is bool,'VAULT_ENABLED_INVALID')
    return {'provider':provider,'group_id':group_id,'model_id':model_id,'base_url':base_url,
            'max_output_tokens':max_output_tokens,'enabled':enabled}

def valid_key(key):
    return isinstance(key,str) and 8<=len(key)<=4096 and all(33<=ord(c)<=126 for c in key)

class ApiVault:
    def __init__(self,studio_home):
        self.home=Path(studio_home).resolve()
        # Outside Studio source, project data, diagnostics and update ZIP.
        need(os.name=='nt','WINDOWS_DPAPI_REQUIRED')
        local=os.environ.get('LOCALAPPDATA')
        need(bool(local) and Path(local).is_absolute(),'VAULT_LOCALAPPDATA_REQUIRED')
        self.home_id=digest(os.path.normcase(str(self.home)))
        self.root=Path(local).resolve()/'HungPV'/'MovieApiVault'/self.home_id
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'connections.dpapi'

    def _lock(self):
        return FileLock(str(self.path)+'.lock',timeout=5)

    def _empty(self):
        return {'schema':SCHEMA,'home_id':self.home_id,'revision':0,'connections':{},'retired':[]}

    def _validate(self,obj):
        need(isinstance(obj,dict) and set(obj)==set(self._empty()) and obj['schema']==SCHEMA and
             obj['home_id']==self.home_id and type(obj['revision']) is int and obj['revision']>=0,
             'VAULT_IDENTITY')
        c=obj['connections'];r=obj['retired']
        need(isinstance(c,dict) and len(c)<=MAX_CONNECTIONS and isinstance(r,list) and len(r)<=MAX_RETIRED,
             'VAULT_CAPACITY')
        for cid in list(c)+r:require_id(cid)
        need(len(r)==len(set(r)) and not set(c)&set(r),'VAULT_RETIRED_ID')
        keys=set()
        for cid,row in c.items():
            need(isinstance(row,dict) and set(row)=={'metadata','key'},'VAULT_ROW')
            m=row['metadata'];need(isinstance(m,dict) and meta(**m)==m,'VAULT_METADATA')
            key=row['key'];need(valid_key(key) and key not in keys,'VAULT_KEY_INVALID_OR_DUPLICATE')
            keys.add(key)
        return obj

    def _read(self):
        if not self.path.exists():return self._empty()
        try:
            if self.path.stat().st_size>MAX_BYTES:raise ValueError()
            return self._validate(json.loads(managed.dpapi(self.path.read_bytes(),False)))
        except Exception:raise RouteError('VAULT_CANNOT_DECRYPT_OR_VALIDATE') from None

    def _write(self,obj):
        self._validate(obj)
        try:
            raw=json.dumps(obj,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()
            if len(raw)>MAX_BYTES:raise ValueError()
            protected=managed.dpapi(raw,True)
            if not protected or len(protected)>MAX_BYTES:raise ValueError()
            managed.atomic(self.path,protected)
        except Exception:raise RouteError('VAULT_SAVE_FAILED') from None

    @staticmethod
    def _public(obj):
        return {'schema':SCHEMA,'revision':obj['revision'],
                'connections':{cid:dict(row['metadata']) for cid,row in obj['connections'].items()},
                'retired_ids':list(obj['retired'])}

    @staticmethod
    def _revision(obj,expected):
        need(type(expected) is int and obj['revision']==expected,'VAULT_REVISION_CONFLICT')

    def snapshot(self):
        with self._lock():return self._public(self._read())

    def register(self,cid,key,*,provider,group_id,model_id,base_url=None,max_output_tokens=32768,
                 enabled=False,expected_revision):
        require_id(cid)
        need(valid_key(key),'VAULT_KEY_INVALID')
        m=meta(provider,group_id,model_id,base_url,max_output_tokens,enabled)
        with self._lock():
            obj=self._read();self._revision(obj,expected_revision)
            need(cid not in obj['connections'] and cid not in obj['retired'],'VAULT_CONNECTION_ID_USED')
            need(all(row['key']!=key for row in obj['connections'].values()),'VAULT_DUPLICATE_KEY')
            need(len(obj['connections'])<MAX_CONNECTIONS,'VAULT_CAPACITY')
            obj['connections'][cid]={'metadata':m,'key':key};obj['revision']+=1
            self._write(obj);return self._public(obj)

    def set_enabled(self,cid,enabled,*,expected_revision):
        require_id(cid);need(type(enabled) is bool,'VAULT_ENABLED_INVALID')
        with self._lock():
            obj=self._read();self._revision(obj,expected_revision)
            need(cid in obj['connections'],'VAULT_CONNECTION_NOT_FOUND')
            row=obj['connections'][cid]['metadata']
            if row['enabled']!=enabled:
                row['enabled']=enabled;obj['revision']+=1;self._write(obj)
            return self._public(obj)

    def retire(self,cid,*,expected_revision):
        require_id(cid)
        with self._lock():
            obj=self._read();self._revision(obj,expected_revision)
            need(cid in obj['connections'],'VAULT_CONNECTION_NOT_FOUND')
            need(not obj['connections'][cid]['metadata']['enabled'],'VAULT_DISABLE_FIRST')
            need(len(obj['retired'])<MAX_RETIRED,'VAULT_CAPACITY')
            del obj['connections'][cid];obj['retired'].append(cid);obj['revision']+=1
            self._write(obj);return self._public(obj)

    def build_transports(self,provider,model_id,connection_ids,*,expected_revision):
        """Explicit RAM-only connection construction; never probes an API.

        P3B/P4 must synchronize vault revisions with the durable pool before
        enabling runtime. This function alone does not authorize dispatch.
        """
        need(provider in ('CLAUDE','GEMINI') and isinstance(connection_ids,(list,tuple,set)) and
             bool(connection_ids),'VAULT_SELECTION_INVALID')
        ids=list(connection_ids)
        for cid in ids:require_id(cid)
        need(len(ids)==len(set(ids)),'VAULT_SELECTION_INVALID')
        with self._lock():
            obj=self._read();self._revision(obj,expected_revision)
            selected={cid:row for cid,row in obj['connections'].items() if
                      row['metadata']['provider']==provider and row['metadata']['model_id']==model_id and row['metadata']['enabled']}
            need(set(ids)==set(selected),'VAULT_SELECTION_MISMATCH')
            out={}
            for cid,row in selected.items():
                m=row['metadata'];key=row['key']
                if provider=='CLAUDE':
                    out[cid]=ClaudeHttpTransport(key,base_url=m['base_url'],max_tokens=m['max_output_tokens'])
                else:out[cid]=GeminiHttpTransport(key,max_output_tokens=m['max_output_tokens'])
            return out
