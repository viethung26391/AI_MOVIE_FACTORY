"""Direct text provider adapters with mandatory exchange receipts.

Live transport is injected by callers; tests use fakes. No gateway is created here.
"""
from __future__ import annotations
import json
import requests
from urllib.parse import urlparse
from .ai_exchange_ledger import Ledger
from .providers import ProviderError, GeminiClient

class AdapterError(RuntimeError):pass
class UncertainAdapterError(AdapterError):pass


class ClaudeHttpTransport:
    """Direct Anthropic-compatible HTTP transport; key remains RAM-only.

    Callers must explicitly opt in by constructing this transport. It never logs
    headers/body and returns only parsed JSON text content plus usage metadata.
    """
    def __init__(self,api_key,base_url='https://api.anthropic.com',version='2023-06-01',timeout=120,session=None):
        if not isinstance(api_key,str) or not api_key.strip():raise AdapterError('Claude API key is required')
        parsed=urlparse(str(base_url))
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:raise AdapterError('Claude base URL must be HTTPS without credentials/query')
        self._key=api_key;self.base=base_url.rstrip('/');self.version=version;self.timeout=timeout;self.session=session or requests.Session()
        self.session.trust_env=False
    def __call__(self,task,context,model):
        body={'model':model,'max_tokens':4096,'messages':[{'role':'user','content':json.dumps({'task':task,'context':context},ensure_ascii=False)}]}
        try:
            r=self.session.post(self.base+'/v1/messages',headers={'x-api-key':self._key,'anthropic-version':self.version,'content-type':'application/json'},json=body,timeout=self.timeout,allow_redirects=False)
            if 300<=getattr(r,'status_code',200)<400:raise UncertainAdapterError('Claude redirect rejected; no automatic resend')
            if not r.ok:raise AdapterError('Claude HTTP '+str(r.status_code))
            obj=r.json();blocks=obj.get('content',[]);text=''.join(x.get('text','') for x in blocks if isinstance(x,dict) and x.get('type')=='text')
            if not text:raise AdapterError('Claude response has no text block')
            try:parsed=json.loads(text)
            except ValueError as ex:raise AdapterError('Claude response is not JSON') from ex
            if not isinstance(parsed,dict):raise AdapterError('Claude response must be JSON object')
            if isinstance(obj.get('usage'),dict):parsed['_usage']={k:v for k,v in obj['usage'].items() if isinstance(v,int) and v>=0}
            return parsed
        except requests.RequestException as ex:raise UncertainAdapterError('Claude exchange unresolved; no automatic resend') from ex

class ClaudeTextAdapter:
    provider='CLAUDE'
    def __init__(self,home,project_id,model='claude-opus-5-5',transport=None,policy='LEGACY_TEXT',enabled_providers=None):
        self.ledger=Ledger(home,project_id);self.project_id=project_id;self.model=model;self.transport=transport;self.policy=policy
        if isinstance(enabled_providers,(str,bytes)):raise ValueError('INVALID_AUTO_PROVIDER_SELECTION')
        self.enabled_providers=None if enabled_providers is None else tuple(enabled_providers)
    def generate_json(self,task,context,request_id=''):
        from .hf16_ai_router import authorize_task
        authorize_task(self.policy,task,'CLAUDE',enabled_providers=self.enabled_providers)
        if self.transport is None:raise AdapterError('Claude transport is disabled until capability gate')
        request={'task':task,'context':context,'input_kind':'TEXT','policy_snapshot':{'mode':self.policy,'provider':'CLAUDE','model':self.model}};rec=self.ledger.begin(self.provider,task,self.model,request,request_id=request_id,policy=self.policy)
        if rec['state']=='RECEIVED':
            return self.ledger.cached_result(rec)
        # Claim the send boundary atomically. A loser must not change the winner's receipt.
        self.ledger.transition(rec['exchange_id'],'SENT_CONFIRMED')
        try:
            result=self.transport(task,context,self.model)
            if not isinstance(result,dict):raise AdapterError('Claude response must be JSON object')
            self.ledger.transition(rec['exchange_id'],'RECEIVED',response=result,usage=result.get('_usage',{}) if isinstance(result,dict) else {})
            return result
        except UncertainAdapterError:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code='UNCERTAIN_TRANSPORT');raise
        except AdapterError:
            self.ledger.transition(rec['exchange_id'],'FAILED',error_code='ADAPTER_ERROR');raise
        except Exception as ex:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code=type(ex).__name__);raise UncertainAdapterError('Claude exchange unresolved; no automatic resend') from ex

class GeminiTextAdapter:
    provider='GEMINI'
    def __init__(self,home,project_id,model='gemini-2.5-flash',transport=None,policy='LEGACY_TEXT',enabled_providers=None):
        self.ledger=Ledger(home,project_id);self.project_id=project_id;self.model=model;self.transport=transport;self.policy=policy
        if isinstance(enabled_providers,(str,bytes)):raise ValueError('INVALID_AUTO_PROVIDER_SELECTION')
        self.enabled_providers=None if enabled_providers is None else tuple(enabled_providers)
    @staticmethod
    def _text_only(value,key=''):
        if isinstance(value,dict):
            for k,v in value.items():
                if not isinstance(k,str):raise AdapterError('Gemini TEXT ONLY violation')
                name=k.lower().replace('-','_')
                if name in ('image','video','audio','media','data','inline_data','inlinedata','file_data','filedata','file_uri','fileuri','parts','attachments','contents'):
                    raise AdapterError('Gemini TEXT ONLY violation')
                GeminiTextAdapter._text_only(v,name)
        elif isinstance(value,(list,tuple)):
            for v in value:GeminiTextAdapter._text_only(v,key)
        elif isinstance(value,str):
            import re
            if re.search(r'(?i)data:\s*(?:image|video|audio)/|data:\s*application/octet-stream',value):
                raise AdapterError('Gemini TEXT ONLY violation')
        elif value is not None and not isinstance(value,(bool,int,float)):
            raise AdapterError('Gemini TEXT ONLY violation')
    def generate_json(self,task,context,request_id=''):
        from .hf16_ai_router import authorize_task
        authorize_task(self.policy,task,'GEMINI',enabled_providers=self.enabled_providers)
        self._text_only(context)
        if self.transport is None:raise AdapterError('Gemini transport is disabled until capability gate')
        request={'task':task,'context':context,'input_kind':'TEXT','policy_snapshot':{'mode':self.policy,'provider':'GEMINI','model':self.model}};rec=self.ledger.begin(self.provider,task,self.model,request,request_id=request_id,policy=self.policy)
        if rec['state']=='RECEIVED':
            return self.ledger.cached_result(rec)
        self.ledger.transition(rec['exchange_id'],'SENT_CONFIRMED')
        try:
            result=self.transport(task,context,self.model)
            if not isinstance(result,dict):raise AdapterError('Gemini response must be JSON object')
            self.ledger.transition(rec['exchange_id'],'RECEIVED',response=result,usage=result.get('_usage',{}) if isinstance(result,dict) else {})
            return result
        except UncertainAdapterError:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code='UNCERTAIN_TRANSPORT');raise
        except AdapterError:
            self.ledger.transition(rec['exchange_id'],'FAILED',error_code='ADAPTER_ERROR');raise
        except Exception as ex:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code=type(ex).__name__);raise UncertainAdapterError('Gemini exchange unresolved; no automatic resend') from ex
