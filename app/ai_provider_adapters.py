"""Direct text provider adapters with mandatory exchange receipts.

Live transport is injected by callers; tests use fakes. No gateway is created here.
"""
from __future__ import annotations
import json
import requests
from urllib.parse import urlparse
from .ai_exchange_ledger import Ledger
from .providers import ProviderError, GeminiClient
from . import cp07_credit_guard as credit

class AdapterError(RuntimeError):pass
class UncertainAdapterError(AdapterError):pass
class ConfirmedApiRejection(AdapterError):
    def __init__(self,evidence):
        self.evidence=evidence
        super().__init__(evidence.provider+' '+evidence.code+' HTTP '+str(evidence.status))


class ClaudeHttpTransport:
    """Direct Anthropic-compatible HTTP transport; key remains RAM-only.

    Callers must explicitly opt in by constructing this transport. It never logs
    headers/body and returns only parsed JSON text content plus usage metadata.
    """
    def __init__(self,api_key,base_url='https://api.anthropic.com',version='2023-06-01',timeout=120,session=None,*,max_tokens=4096):
        if not isinstance(api_key,str) or not api_key.strip():raise AdapterError('Claude API key is required')
        parsed=urlparse(str(base_url))
        if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:raise AdapterError('Claude base URL must be HTTPS without credentials/query')
        if type(max_tokens) is not int or not 1<=max_tokens<=131072:raise AdapterError('INVALID_OUTPUT_TOKEN_BUDGET')
        self.max_tokens=max_tokens
        self._key=api_key;self.base=base_url.rstrip('/');self.version=version;self.timeout=timeout;self.session=session or requests.Session()
        self.session.trust_env=False
    def __call__(self,task,context,model):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('DIRECT_HTTP_PROVIDER')
        credit.require_direct_send('CLAUDE',task)
        body={'model':model,'max_tokens':self.max_tokens,'messages':[{'role':'user','content':json.dumps({'task':task,'context':context},ensure_ascii=False)}]}
        try:
            r=self.session.post(self.base+'/v1/messages',headers={'x-api-key':self._key,'anthropic-version':self.version,'content-type':'application/json'},json=body,timeout=self.timeout,allow_redirects=False)
            if 300<=getattr(r,'status_code',200)<400:raise UncertainAdapterError('Claude redirect rejected; no automatic resend')
            if not r.ok:
                from .cp07_api_rejection import classify
                evidence=classify('CLAUDE',self.base,r)
                if evidence is not None:raise ConfirmedApiRejection(evidence)
                raise AdapterError('Claude HTTP '+str(r.status_code))
            obj=r.json()
            if obj.get('stop_reason') in ('max_tokens','refusal','tool_use'):raise AdapterError('Claude incomplete or non-text termination')
            blocks=obj.get('content',[]);text=''.join(x.get('text','') for x in blocks if isinstance(x,dict) and x.get('type')=='text')
            if not text:raise AdapterError('Claude response has no text block')
            try:parsed=json.loads(text)
            except ValueError as ex:raise AdapterError('Claude response is not JSON') from ex
            if not isinstance(parsed,dict):raise AdapterError('Claude response must be JSON object')
            parsed.pop('_usage',None)
            if isinstance(obj.get('usage'),dict):parsed['_usage']={k:v for k,v in obj['usage'].items() if isinstance(v,int) and v>=0}
            return parsed
        except requests.RequestException as ex:raise UncertainAdapterError('Claude exchange unresolved; no automatic resend') from ex

class ClaudeTextAdapter:
    provider='CLAUDE'
    def __init__(self,home,project_id,model='claude-opus-5-5',transport=None,policy='LEGACY_TEXT',enabled_providers=None):
        self.ledger=Ledger(home,project_id);self.project_id=project_id;self.model=model;self.transport=transport;self.policy=policy
        if isinstance(enabled_providers,(str,bytes)):raise ValueError('INVALID_AUTO_PROVIDER_SELECTION')
        self.enabled_providers=None if enabled_providers is None else tuple(enabled_providers)
    def generate_json(self,task,context,request_id='',*,attempt_id='',connection_id=''):
        from .hf16_ai_router import authorize_task
        authorize_task(self.policy,task,'CLAUDE',enabled_providers=self.enabled_providers)
        if self.transport is None:raise AdapterError('Claude transport is disabled until capability gate')
        credit.require_direct_send('CLAUDE',task)
        request={'task':task,'context':context,'input_kind':'TEXT','policy_snapshot':{'mode':self.policy,'provider':'CLAUDE','model':self.model}}
        if request_id:
            from .cp07_unified_router import digest,require_id
            request['logical_request_id']=require_id(request_id)
            request['exact_payload_sha256']=digest({'task':task,'context':context})
        if attempt_id or connection_id:
            from .cp07_unified_router import require_id
            require_id(request_id)
            request['pool_attempt_id']=require_id(attempt_id)
            request['connection_id']=require_id(connection_id)
        rec=self.ledger.begin(self.provider,task,self.model,request,request_id=request_id,policy=self.policy)
        if rec['state']=='RECEIVED':
            return self.ledger.cached_result(rec)
        # Claim the send boundary atomically. A loser must not change the winner's receipt.
        self.ledger.transition(rec['exchange_id'],'SENT_CONFIRMED')
        try:
            result=self.transport(task,context,self.model)
            if not isinstance(result,dict):raise AdapterError('Claude response must be JSON object')
            self.ledger.transition(rec['exchange_id'],'RECEIVED',response=result,usage=result.get('_usage',{}) if isinstance(result,dict) else {})
            return result
        except ConfirmedApiRejection as ex:
            from dataclasses import asdict
            self.ledger.transition(rec['exchange_id'],'FAILED',error_code=ex.evidence.code,rejection=asdict(ex.evidence));raise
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
    def generate_json(self,task,context,request_id='',*,attempt_id='',connection_id=''):
        from .hf16_ai_router import authorize_task
        authorize_task(self.policy,task,'GEMINI',enabled_providers=self.enabled_providers)
        self._text_only(context)
        if self.transport is None:raise AdapterError('Gemini transport is disabled until capability gate')
        credit.require_direct_send('GEMINI',task)
        request={'task':task,'context':context,'input_kind':'TEXT','policy_snapshot':{'mode':self.policy,'provider':'GEMINI','model':self.model}}
        if request_id:
            from .cp07_unified_router import digest,require_id
            request['logical_request_id']=require_id(request_id)
            request['exact_payload_sha256']=digest({'task':task,'context':context})
        if attempt_id or connection_id:
            from .cp07_unified_router import require_id
            require_id(request_id)
            request['pool_attempt_id']=require_id(attempt_id)
            request['connection_id']=require_id(connection_id)
        rec=self.ledger.begin(self.provider,task,self.model,request,request_id=request_id,policy=self.policy)
        if rec['state']=='RECEIVED':
            return self.ledger.cached_result(rec)
        self.ledger.transition(rec['exchange_id'],'SENT_CONFIRMED')
        try:
            result=self.transport(task,context,self.model)
            if not isinstance(result,dict):raise AdapterError('Gemini response must be JSON object')
            self.ledger.transition(rec['exchange_id'],'RECEIVED',response=result,usage=result.get('_usage',{}) if isinstance(result,dict) else {})
            return result
        except ConfirmedApiRejection as ex:
            from dataclasses import asdict
            self.ledger.transition(rec['exchange_id'],'FAILED',error_code=ex.evidence.code,rejection=asdict(ex.evidence));raise
        except UncertainAdapterError:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code='UNCERTAIN_TRANSPORT');raise
        except AdapterError:
            self.ledger.transition(rec['exchange_id'],'FAILED',error_code='ADAPTER_ERROR');raise
        except Exception as ex:
            self.ledger.transition(rec['exchange_id'],'UNKNOWN',error_code=type(ex).__name__);raise UncertainAdapterError('Gemini exchange unresolved; no automatic resend') from ex

class GeminiHttpTransport:
    """Generic JSON task transport. Single text part only, no files or tools."""
    def __init__(self,api_key,*,max_output_tokens=8192,timeout=120,session=None):
        if not isinstance(api_key,str) or not api_key.strip():raise AdapterError('Gemini API key is required')
        if type(max_output_tokens) is not int or not 1<=max_output_tokens<=131072:raise AdapterError('INVALID_OUTPUT_TOKEN_BUDGET')
        self._key=api_key;self.max_output_tokens=max_output_tokens;self.timeout=timeout
        self.session=session or requests.Session();self.session.trust_env=False
    def __call__(self,task,context,model):
        from .center_only_policy import require_legacy_allowed
        require_legacy_allowed('DIRECT_HTTP_PROVIDER')
        import re
        from urllib.parse import quote
        from .providers import GEMINI_BASE
        GeminiTextAdapter._text_only(context)
        credit.require_direct_send('GEMINI',task)
        if not isinstance(model,str) or not re.fullmatch('[A-Za-z0-9_.-]{1,120}',model):
            raise AdapterError('INVALID_GEMINI_MODEL')
        body={'contents':[{'role':'user','parts':[{'text':json.dumps({'task':task,'context':context},ensure_ascii=False,allow_nan=False)}]}],
              'generationConfig':{'responseMimeType':'application/json','maxOutputTokens':self.max_output_tokens}}
        try:
            r=self.session.post(GEMINI_BASE+'/models/'+quote(model,safe='')+':generateContent',
                   headers={'x-goog-api-key':self._key,'Content-Type':'application/json'},json=body,
                   timeout=self.timeout,allow_redirects=False)
            if not r.ok or 300<=getattr(r,'status_code',200)<400:
                from .cp07_api_rejection import classify
                evidence=classify('GEMINI',GEMINI_BASE,r)
                if evidence is not None:raise ConfirmedApiRejection(evidence)
                raise AdapterError('Gemini HTTP '+str(r.status_code))
            data=r.json();candidates=data.get('candidates',[])
            if len(candidates)!=1 or candidates[0].get('finishReason')!='STOP':
                raise AdapterError('Gemini incomplete or non-text termination')
            parts=candidates[0].get('content',{}).get('parts',[])
            if not parts or any(not isinstance(p,dict) or set(p)-{'text','thought','thoughtSignature'} or not isinstance(p.get('text'),str) for p in parts):
                raise AdapterError('Gemini non-text response')
            parsed=json.loads(''.join(p['text'] for p in parts if not p.get('thought')))
            if not isinstance(parsed,dict):raise AdapterError('Gemini response must be JSON object')
            parsed.pop('_usage',None)
            usage=data.get('usageMetadata',{})
            if isinstance(usage,dict):parsed['_usage']={k:v for k,v in usage.items() if type(v) is int and v>=0}
            return parsed
        except requests.RequestException as ex:raise UncertainAdapterError('Gemini exchange unresolved; no automatic resend') from ex
        except (KeyError,TypeError,ValueError,IndexError,AttributeError) as ex:raise AdapterError('Gemini response invalid') from ex
