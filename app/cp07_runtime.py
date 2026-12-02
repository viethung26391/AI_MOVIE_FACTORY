"""P6A shared endpoint assembly for explicit candidate execution.

No implicit discovery of API keys, no production activation. Caller supplies
authorized, exact connections and pre-send readiness callbacks. The same
factory supplies existing real integration boundaries, not a new film engine.
"""
from pathlib import Path
from .cp07_production_policy import normalize
from .cp07_hub_boundary import select_backend
from .cp07_unified_router import RouteError,require_id
from .cp07_endpoint_bridge import gateway_endpoint,direct_endpoint,blocked_direct_endpoint
from .hf15_auto import GPTTransport,canonical
from .hf16_ai_router import MuseText
from .ai_provider_adapters import ClaudeTextAdapter,GeminiTextAdapter
from . import hf16_rules,hf16_skill_pro,hf16_fix01


class RuntimeEndpoints:
    def __init__(self,home,pid,policy,connections,*,_pool_configuration=None,_pool=None,_pool_models=None,blocked_direct=(),shared_muse_health=False,studio_intelligence=False,native_screenplay=False,creative_markdown=False,backend='LEGACY'):
        # Validate before opening any local vault, transport or project path.
        # A requested Hub backend cannot silently fall back to Legacy.
        self.backend=select_backend(bound_backend=backend)
        self.home=Path(home).resolve();self.pid=require_id(pid)
        self.policy=normalize(**policy)
        direct=set(self.policy['enabled_providers']) & {'CLAUDE','GEMINI'}
        blocked=set(blocked_direct)
        if not blocked<=direct or blocked & set(connections):raise RouteError('RUNTIME_BLOCKED_DIRECT_SCOPE')
        direct-=blocked
        models={} if _pool_models is None else dict(_pool_models)
        pooled=_pool_configuration is not None
        if pooled and (set(models)!=direct or _pool is None or set(connections)&direct):
            raise RouteError('RUNTIME_POOL_SELECTION_MISMATCH')
        if not pooled and (_pool is not None or models):raise RouteError('RUNTIME_POOL_CONFIGURATION_REQUIRED')
        if (set(connections)|set(models)|blocked)!=set(self.policy['enabled_providers']) or blocked & set(models):
            raise RouteError('RUNTIME_SELECTED_CONNECTIONS_REQUIRED')
        if type(shared_muse_health) is not bool:raise RouteError('SHARED_MUSE_HEALTH_CONFIG')
        if shared_muse_health and 'MUSE' not in connections:raise RouteError('SHARED_MUSE_CONNECTION_REQUIRED')
        if type(studio_intelligence) is not bool or (studio_intelligence and not shared_muse_health):
            raise RouteError('STUDIO_INTELLIGENCE_CONFIG')
        self.studio_intelligence=studio_intelligence
        if type(native_screenplay) is not bool or (native_screenplay and 'MUSE' not in connections):
            raise RouteError('NATIVE_SCREENPLAY_CONFIG')
        self.native_screenplay=native_screenplay
        from .cp07_creative_workflow import check_policy
        check_policy(self.policy,native_screenplay,creative_markdown)
        self.creative_markdown=creative_markdown
        self.endpoints={p:blocked_direct_endpoint(p) for p in sorted(blocked)};self.muse_transport=None;self.muse_health=None
        for provider,config in connections.items():
            if not isinstance(config,dict) or set(config)!={'connection_id','transport','ready'}:
                raise RouteError('RUNTIME_CONNECTION_SCHEMA')
            t=config['transport'];cid=require_id(config['connection_id']);ready=config['ready']
            if provider in ('GPT','MUSE'):
                if not isinstance(t,GPTTransport if provider=='GPT' else MuseText) or t.pid!=pid:
                    raise RouteError('RUNTIME_GATEWAY_PROJECT_MISMATCH')
                if self.home not in t.folder.resolve().parents:
                    raise RouteError('RUNTIME_GATEWAY_FOLDER_MISMATCH')
                if provider=='MUSE':
                    self.muse_transport=t
                    if shared_muse_health:
                        from .cp07_shared_muse_health import SharedMuseHealth
                        self.muse_health=SharedMuseHealth(t.client)
                        if not callable(ready):raise RouteError('READINESS_CALLBACK_REQUIRED')
                        # Preserve existing capability/readiness callback. A
                        # false observation is pre-send only, not job failure.
                        def observed_ready(original=ready,health=self.muse_health):
                            value=original()
                            if type(value) is not bool:raise RouteError('INVALID_READINESS_RESULT')
                            return value and health.ready('text')
                        ready=observed_ready
                # The gateway retains actual leases. Only verified Muse clients
                # with a shared health reader get independent worker sessions.
                limit=10 if provider=='MUSE' and studio_intelligence and shared_muse_health and callable(getattr(t.client,'fork',None)) else 1
                self.endpoints[provider]=gateway_endpoint(provider,cid,t,ready=ready,parallel_limit=limit)
            else:
                if not isinstance(t,ClaudeTextAdapter if provider=='CLAUDE' else GeminiTextAdapter) or t.project_id!=pid or t.ledger.root.resolve()!=self.home/'ai_exchanges'/pid:
                    raise RouteError('RUNTIME_DIRECT_PROJECT_MISMATCH')
                if t.policy!=self.policy['mode']:
                    raise RouteError('RUNTIME_DIRECT_POLICY_MISMATCH')
                self.endpoints[provider]=direct_endpoint(t,cid,ready=ready,envelope=self.envelope(provider))
        self.pooled_endpoints={}
        if pooled:
            from .cp07_pool_endpoint import PoolEndpoint
            from .cp07_pool_config import PoolConfiguration
            from .cp07_unified_router import digest
            if not isinstance(_pool_configuration,PoolConfiguration) or _pool_configuration.home!=self.home:
                raise RouteError('RUNTIME_POOL_HOME_MISMATCH')
            vault=_pool_configuration.vault
            snap=vault.snapshot()
            if digest(snap)!=_pool.binding()['vault_sha256']:
                raise RouteError('POOL_VAULT_SYNC_REQUIRED')
            try:
                for provider,model in models.items():
                    ids=sorted(cid for cid,c in _pool.config['connections'].items()
                               if c['provider']==provider and c['model_id']==model and c['enabled'])
                    if not ids:raise RouteError('RUNTIME_POOL_MODEL_NOT_CONFIGURED')
                    transports=vault.build_transports(provider,model,ids,expected_revision=snap['revision'])
                    try:
                        endpoint=PoolEndpoint(self.home,self.pid,_pool,provider,model,self.policy,transports,
                                              envelope=self.envelope(provider),configuration=_pool_configuration)
                    except BaseException:
                        for t in transports.values():t.session.close()
                        raise
                    self.pooled_endpoints[provider]=endpoint
                    self.endpoints[provider]=endpoint.endpoint()
            except BaseException:
                for endpoint in self.pooled_endpoints.values():
                    for t in endpoint.transports.values():t.session.close()
                raise

    @classmethod
    def from_pool(cls,home,pid,policy,gateway_connections,models,*,configuration=None,blocked_direct=(),shared_muse_health=False,studio_intelligence=False,native_screenplay=False,creative_markdown=False,backend='LEGACY'):
        """Explicit production factory. Only GPT/Muse gateway configs; all
        selected direct providers must use the synchronized encrypted vault.
        No health probe or paid dispatch here. No silent single-key fallback.
        """
        backend=select_backend(bound_backend=backend)
        from .cp07_pool_config import PoolConfiguration
        normalized=normalize(**policy)
        direct=set(normalized['enabled_providers']) & {'CLAUDE','GEMINI'}
        blocked=set(blocked_direct)
        if not blocked<=direct:raise RouteError('RUNTIME_BLOCKED_DIRECT_SCOPE')
        if not isinstance(models,dict) or set(models)!=direct-blocked or set(gateway_connections)!=set(normalized['enabled_providers'])-direct:
            raise RouteError('RUNTIME_POOL_SELECTION_MISMATCH')
        if not direct-blocked:return cls(home,pid,normalized,gateway_connections,blocked_direct=blocked,shared_muse_health=shared_muse_health,studio_intelligence=studio_intelligence,native_screenplay=native_screenplay,creative_markdown=creative_markdown,backend=backend)
        service=configuration if configuration is not None else PoolConfiguration(home)
        if not isinstance(service,PoolConfiguration) or service.home!=Path(home).resolve():
            raise RouteError('RUNTIME_POOL_HOME_MISMATCH')
        pool=service.open()
        return cls(home,pid,normalized,gateway_connections,_pool_configuration=service,_pool=pool,_pool_models=models,blocked_direct=blocked,shared_muse_health=shared_muse_health,studio_intelligence=studio_intelligence,native_screenplay=native_screenplay,creative_markdown=creative_markdown,backend=backend)

    def native_conversation_available(self):
        """Only read the local Gateway's contract for a new native owner."""
        if not self.native_screenplay or self.muse_transport is None:return False
        from .cp07_native_output import NativeMuseJSON
        from .cp07_conversation_integration import supports_exact_conversation
        try:
            caps=NativeMuseJSON(self.muse_transport.client,self.home,self.pid).capabilities()
        except Exception:
            # No verified capability: do not enable follow-up turns.
            return False
        return supports_exact_conversation(caps)

    def envelope(self,provider):
        def build(task,ctx,instruction):
            from .cp07_ufs_prompt_engine import envelope
            ufs=envelope(task,ctx,instruction)
            if ufs is not None:
                if len(canonical(ufs).encode())>hf16_fix01.TEXT_LIMIT:raise RouteError('UFS_TEXT_PREFLIGHT_LIMIT')
                if 'series_envelope_limit_bytes' in ctx and len(canonical(ufs).encode())>ctx['series_envelope_limit_bytes']:raise RouteError('UFS_SERIES_PREFLIGHT_LIMIT')
                return ufs
            # Preserve exact compiler contract. The package prompt already
            # carries the exported request's workflow and skill documents.
            if task in ('SHOT_DIRECTION','DIRECTION_FIX') and 'series_context' in ctx and 'series_envelope_limit_bytes' in ctx:
                from .cp07_adaptive_capsule import build
                body,_=build(self.home,self.pid,task,ctx,instruction,provider=provider,mode=self.policy['mode'],
                             enabled_providers=self.policy['enabled_providers'],envelope_limit=ctx['series_envelope_limit_bytes'])
                return body
            bundle=hf16_rules.route(task)
            body={'instruction':instruction,'context':ctx,'curated_rules':bundle}
            if task!='SCREENPLAY_PACKAGE':
                budget=hf16_fix01.budget_for_text(task,len(canonical(body).encode()))
                skill=hf16_skill_pro.capsule(task,self.home,budget=budget,context={'task_context':ctx,'instruction':instruction},consumer=provider,project_id=self.pid)
                if skill['references']:body['skill_reference_data']=skill
            if len(canonical(body).encode())>hf16_fix01.TEXT_LIMIT:
                raise RouteError('RUNTIME_TEXT_PREFLIGHT_LIMIT')
            return body
        return build
    def args(self):
        return {k:self.policy[k] for k in ('mode','enabled_providers','priority')}
    def screenplay(self,*,acquire_research=False,auto_fact_repair=False,research_get=None,draft_context_version=None):
        from .cp07_screenplay_package import PreparedScreenplayEndpoint
        endpoints=dict(self.endpoints)
        version=None
        if self.native_screenplay:
            from .cp07_native_output import NativeMuseJSON,VERSION
            old=endpoints['MUSE']
            adapter=NativeMuseJSON
            if self.creative_markdown:
                from .cp07_creative_workflow import CreativeMuseNative
                adapter=CreativeMuseNative
            endpoints['MUSE']=adapter(self.muse_transport.client,self.home,self.pid).endpoint(old.connection_id,old.model_id,old.ready)
            version=VERSION
        from .cp07_creative_workflow import VERSION as CREATIVE_VERSION
        result=PreparedScreenplayEndpoint(self.home,self.pid,endpoints,**self.policy,
                 acquire_research=acquire_research,auto_fact_repair=auto_fact_repair,research_get=research_get,
                 draft_context_version=draft_context_version,native_output_version=version,
                 creative_output_version=CREATIVE_VERSION if self.creative_markdown else None)
        if self.muse_health is not None and not self.native_screenplay:
            def capacity():
                view=self.muse_health.refresh()['observation']
                return 0 if view is None else view['free']['text']
            result.muse_parallel_capacity=capacity
        return result
    def direction(self,*,series=None):
        from .cp07_direction_bridge import DirectionEndpointRouter
        return DirectionEndpointRouter(self.home,self.pid,self.endpoints,series=series,**self.args())
    def production_direction(self,store):
        if not self.studio_intelligence:return self.direction()
        from .cp07_series_direction import SeriesDirection
        if Path(store.path).resolve().parent!=self.home:raise RouteError('STUDIO_INTELLIGENCE_DB_SCOPE')
        serial_sha=None
        from .cp07_studio_candidate import owner_path,read_owner
        if owner_path(self.home,self.pid).is_file():
            owner=read_owner(self.home,self.pid)
            from .cp07_ufs_episode_context import VERSION
            if owner.get('ufs_serial_continuity_version')==VERSION:serial_sha=owner['sha256']
        return self.direction(series=SeriesDirection(self.home,store.path,self.pid,
            automatic_partition=True,allow_completed_progress_reuse=True,serial_owner_sha=serial_sha))
    def doctor(self):
        from .cp07_script_doctor_bridge import ScriptDoctorEndpoint
        return ScriptDoctorEndpoint(self.home,self.pid,self.endpoints,**self.args())
    def revision(self):
        from .cp07_revision_bridge import RevisionEndpoint
        return RevisionEndpoint(self.home,self.pid,self.endpoints,**self.args(),collaboration_level=self.policy['creativity'])
    def post(self,*,internal_preview=False):
        from .cp07_postproduction_bridge import PostEndpoint
        return PostEndpoint(self.home,self.pid,self.endpoints,**self.args(),internal_preview=internal_preview)
