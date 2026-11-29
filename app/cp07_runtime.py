"""P6A shared endpoint assembly for explicit candidate execution.

No implicit discovery of API keys, no production activation. Caller supplies
authorized, exact connections and pre-send readiness callbacks. The same
factory supplies existing real integration boundaries, not a new film engine.
"""
from pathlib import Path
from .cp07_production_policy import normalize
from .cp07_unified_router import RouteError,require_id
from .cp07_endpoint_bridge import gateway_endpoint,direct_endpoint
from .hf15_auto import GPTTransport,canonical
from .hf16_ai_router import MuseText
from .ai_provider_adapters import ClaudeTextAdapter,GeminiTextAdapter
from . import hf16_rules,hf16_skill_pro,hf16_fix01


class RuntimeEndpoints:
    def __init__(self,home,pid,policy,connections):
        self.home=Path(home).resolve();self.pid=require_id(pid)
        self.policy=normalize(**policy)
        if set(connections)!=set(self.policy['enabled_providers']):
            raise RouteError('RUNTIME_SELECTED_CONNECTIONS_REQUIRED')
        self.endpoints={};self.muse_transport=None
        for provider,config in connections.items():
            if not isinstance(config,dict) or set(config)!={'connection_id','transport','ready'}:
                raise RouteError('RUNTIME_CONNECTION_SCHEMA')
            t=config['transport'];cid=require_id(config['connection_id']);ready=config['ready']
            if provider in ('GPT','MUSE'):
                if not isinstance(t,GPTTransport if provider=='GPT' else MuseText) or t.pid!=pid:
                    raise RouteError('RUNTIME_GATEWAY_PROJECT_MISMATCH')
                if self.home not in t.folder.resolve().parents:
                    raise RouteError('RUNTIME_GATEWAY_FOLDER_MISMATCH')
                self.endpoints[provider]=gateway_endpoint(provider,cid,t,ready=ready)
                if provider=='MUSE':self.muse_transport=t
            else:
                if not isinstance(t,ClaudeTextAdapter if provider=='CLAUDE' else GeminiTextAdapter) or t.project_id!=pid or t.ledger.root.resolve()!=self.home/'ai_exchanges'/pid:
                    raise RouteError('RUNTIME_DIRECT_PROJECT_MISMATCH')
                if t.policy!=self.policy['mode']:
                    raise RouteError('RUNTIME_DIRECT_POLICY_MISMATCH')
                self.endpoints[provider]=direct_endpoint(t,cid,ready=ready,envelope=self.envelope(provider))
    def envelope(self,provider):
        def build(task,ctx,instruction):
            # Preserve exact compiler contract. The package prompt already
            # carries the exported request's workflow and skill documents.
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
    def screenplay(self,*,acquire_research=False,auto_fact_repair=False,research_get=None):
        from .cp07_screenplay_package import PreparedScreenplayEndpoint
        return PreparedScreenplayEndpoint(self.home,self.pid,self.endpoints,**self.policy,
                 acquire_research=acquire_research,auto_fact_repair=auto_fact_repair,research_get=research_get)
    def direction(self):
        from .cp07_direction_bridge import DirectionEndpointRouter
        return DirectionEndpointRouter(self.home,self.pid,self.endpoints,**self.args())
    def doctor(self):
        from .cp07_script_doctor_bridge import ScriptDoctorEndpoint
        return ScriptDoctorEndpoint(self.home,self.pid,self.endpoints,**self.args())
    def revision(self):
        from .cp07_revision_bridge import RevisionEndpoint
        return RevisionEndpoint(self.home,self.pid,self.endpoints,**self.args(),collaboration_level=self.policy['creativity'])
    def post(self,*,internal_preview=False):
        from .cp07_postproduction_bridge import PostEndpoint
        return PostEndpoint(self.home,self.pid,self.endpoints,**self.args(),internal_preview=internal_preview)
