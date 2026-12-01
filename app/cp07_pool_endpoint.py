"""FIX03 P2B: explicit pooled endpoint for UnifiedTextRouter.

Reservation is pre-send; only the prepared closure can claim it. Each attempt
has its own exchange ledger receipt, and the logical task remains unchanged.
No replay after uncertain dispatch, no automatic cross-provider retry after
a send claim, no automatic API-key discovery. Runtime/UI wiring is later.
"""
import json
from contextlib import nullcontext
from pathlib import Path
from .cp07_api_pool import DirectApiPool,MAX_ATTEMPTS,need
from .cp07_production_policy import normalize
from . import cp07_credit_guard as credit
from .cp07_unified_router import TextEndpoint,RouteError,digest,require_id
from .ai_provider_adapters import (ClaudeTextAdapter,GeminiTextAdapter,
    ClaudeHttpTransport,GeminiHttpTransport,ConfirmedApiRejection)


def actual_usage(provider,value):
    u=value.get('_usage')
    if not isinstance(u,dict):return None
    if provider=='GEMINI':
        n=u.get('totalTokenCount')
        return n if type(n) is int and 0<=n<=10**9 else None
    required=('input_tokens','output_tokens')
    optional=('cache_creation_input_tokens','cache_read_input_tokens')
    if any(k not in u for k in required):return None
    nums=[u.get(k,0) for k in required+optional]
    if any(type(n) is not int or n<0 for n in nums):return None
    n=sum(nums)
    return n if n<=10**9 else None


class PoolEndpoint:
    def __init__(self,home,pid,pool,provider,model,policy,transports,*,envelope=None,configuration=None):
        self.home=Path(home).resolve();self.pid=require_id(pid)
        need(isinstance(pool,DirectApiPool) and pool.path==self.home/'hf16'/'direct_api_pool_v1.sqlite','POOL_HOME_MISMATCH')
        self.pool=pool;self.policy=normalize(**policy);self.provider=provider;self.model=model
        self.configuration=configuration
        if configuration is not None:
            from .cp07_pool_config import PoolConfiguration
            need(isinstance(configuration,PoolConfiguration) and configuration.home==self.home,'POOL_CONFIG_HOME_MISMATCH')
            with configuration.guard(pool):pass
        need(provider in ('CLAUDE','GEMINI') and provider in self.policy['enabled_providers'],'POOL_PROVIDER_NOT_ALLOWED')
        self.transports=dict(transports);self.envelope=envelope
        self.adapter=ClaudeTextAdapter if provider=='CLAUDE' else GeminiTextAdapter
        self.transport_type=ClaudeHttpTransport if provider=='CLAUDE' else GeminiHttpTransport
        expected={cid for cid,c in pool.config['connections'].items()
                  if c['provider']==provider and c['model_id']==model and c['enabled']}
        # P2B binds one model per provider; no selecting an unbound key.
        need(bool(expected) and set(self.transports)==expected,'POOL_TRANSPORT_SELECTION_MISMATCH')
        self.bindings={cid:self.binding(t) for cid,t in self.transports.items()}
        need(len({v[0] for v in self.bindings.values()})==len(expected),'POOL_DUPLICATE_API_KEY')
        need(len({v[1:] for v in self.bindings.values()})==1,'POOL_TRANSPORT_CONTRACT_MISMATCH')
        self.output_cap=next(iter(self.bindings.values()))[-1]
        # Public identity contains neither the raw key nor its digest.
        # Vault-backed projects bind the provider/model/transport contract,
        # not the mutable list of keys or limits. The epoch guard separately
        # invalidates the old in-memory runtime after any change.
        scope={'config':pool.config_sha256} if configuration is None else {'vault_home':configuration.vault.home_id}
        self.connection_id='POOL_'+provider+'_'+digest(dict(scope,model=model,
            contract=next(iter(self.bindings.values()))[1:]))[:32]

    def guard(self):
        return nullcontext() if self.configuration is None else self.configuration.guard(self.pool)

    def binding(self,t):
        need(type(t) is self.transport_type,'POOL_HTTP_TRANSPORT_REQUIRED')
        if self.provider=='CLAUDE':return (t._key,t.base,t.version,t.max_tokens)
        return (t._key,'GEMINI_OFFICIAL',t.max_output_tokens)

    def validate_plan(self,plan):
        need(plan['mode']==self.policy['mode'] and plan['selected']==self.policy['enabled_providers'] and
             plan['order']==self.policy['priority'] and self.provider in plan['order'],'POOL_POLICY_MISMATCH')
        need(all(self.binding(t)==self.bindings[cid] for cid,t in self.transports.items()),'POOL_TRANSPORT_CHANGED')

    def endpoint(self):
        def forbidden(*args):raise RouteError('POOL_PREPARE_REQUIRED')
        return TextEndpoint(self.provider,self.connection_id,self.model,
                            lambda:credit.direct_block_reason(self.provider) is None,forbidden,
                            self.validate_plan,None,self.prepare,
                            blocked_reason=lambda plan:credit.direct_block_reason(self.provider,plan['task']))

    def prepare(self,task_id,plan,context,instruction):
        credit.require_direct_send(self.provider,plan['task'])
        self.validate_plan(plan)
        payload={'instruction':instruction,'context':context} if self.envelope is None else self.envelope(plan['task'],context,instruction)
        need(isinstance(payload,dict),'POOL_PAYLOAD_SCHEMA')
        # Freeze the JSON and retain exact identity across attempts.
        text=json.dumps(payload,ensure_ascii=False,allow_nan=False,sort_keys=True)
        payload=json.loads(text)
        if self.provider=='GEMINI':GeminiTextAdapter._text_only(payload)
        ph=digest({'task':plan['task'],'context':payload})
        # Conservative byte-based estimate plus output budget; not a provider
        # tokenizer. Missing usage retains the reservation.
        estimate=len(json.dumps({'task':plan['task'],'context':payload},ensure_ascii=False).encode('utf-8'))+self.output_cap
        with self.guard():
            lease=self.pool.reserve(self.pid,task_id,plan['task'],ph,provider=self.provider,
                model_id=self.model,reserved_tokens=estimate,mode=plan['mode'],
                enabled_providers=plan['selected'],priority=plan['order'])
        if lease is None:return None
        return lambda:self.execute(task_id,plan,text,ph,lease)

    def execute(self,task_id,plan,text,ph,lease):
        credit.require_direct_send(self.provider,plan['task'])
        for attempt in range(MAX_ATTEMPTS):
            self.validate_plan(plan)
            lid=lease['lease_id'];cid=lease['connection_id'];payload=json.loads(text)
            need(lease['project_id']==self.pid and lease['task_id']==task_id and lease['task']==plan['task'] and
                 lease['provider']==self.provider and lease['model_id']==self.model and
                 lease['payload_sha256']==ph and digest({'task':plan['task'],'context':payload})==ph and
                 lease['plan_sha256']==digest(plan) and cid in self.transports,'POOL_ATTEMPT_IDENTITY')
            adapter=self.adapter(self.home,self.pid,model=self.model,transport=self.transports[cid],
                                 policy=self.policy['mode'],enabled_providers=self.policy['enabled_providers'])
            # Vault/config edits cannot race the durable send claim. Release
            # only an unclaimed reservation on a pre-send guard failure.
            try:
                with self.guard():
                    self.pool.transition(lid,'SEND_CLAIMED')
            except Exception:
                try:self.pool.transition(lid,'CANCELLED')
                except Exception:pass
                raise
            try:
                value=adapter.generate_json(plan['task'],payload,request_id=task_id,attempt_id=lid,connection_id=cid)
            except ConfirmedApiRejection as ex:
                # The adapter has already persisted a terminal rejection
                # receipt. Only that exact transport exception permits retry.
                self.pool.reject(lid,ex.evidence)
                if attempt+1==MAX_ATTEMPTS:raise RouteError('POOL_RETRY_LIMIT') from None
                with self.guard():
                    lease=self.pool.retry_rejected(lid)
                if lease is None:raise RouteError('POOL_NO_ALTERNATE_AFTER_REJECTION') from None
                continue
            except BaseException:
                self.pool.transition(lid,'UNKNOWN')
                raise
            self.pool.transition(lid,'COMPLETED',actual_tokens=actual_usage(self.provider,value))
            return value
        raise RouteError('POOL_RETRY_LIMIT')
