"""FIX02 P2: bind existing AI transports to the unified text router.

No live clients or credentials are constructed here. Readiness is supplied by
a pre-send, non-billable health/capability check. No Studio cutover in P2.
"""
from .cp07_unified_router import TextEndpoint, RouteError
from .hf16_ai_router import MULTI_MODES, production_allowlist, authorize_task
from .ai_provider_adapters import ClaudeTextAdapter, GeminiTextAdapter
from . import cp07_credit_guard as credit


def gateway_endpoint(provider, connection_id, transport, *, ready, parallel_limit=1):
    """Preserve GPTTransport/MuseText's exact task/context/instruction contract."""
    if provider not in ('GPT', 'MUSE') or not callable(getattr(transport, 'run', None)):
        raise RouteError('INVALID_GATEWAY_ENDPOINT')
    if not callable(ready):
        raise RouteError('READINESS_CALLBACK_REQUIRED')
    # Avoid nesting the legacy Router, which may silently change provider.
    from .hf16_ai_router import Router,MuseText
    if isinstance(transport, Router):
        raise RouteError('NESTED_ROUTER_FORBIDDEN')
    if type(parallel_limit) is not int or not 1<=parallel_limit<=10:raise RouteError('GATEWAY_PARALLEL_LIMIT')
    muse=provider=='MUSE' and isinstance(transport,MuseText)
    def recover(worker,task_id,task,context,instruction):
        if task!='SCENE_CONSULTATION':raise RouteError('MUSE_RECOVERY_SCOPE_NO_RESEND')
        return worker.recover_consultation(task_id,task,context,instruction)
    if parallel_limit>1:
        if not muse or not callable(getattr(transport.client,'fork',None)):raise RouteError('MUSE_PARALLEL_SESSION_REQUIRED')
        from threading import Lock
        ready_lock=Lock()
        def observed_ready():
            with ready_lock:return ready()
        def with_fork(method,*args):
            client=transport.client.fork()
            if client is transport.client:raise RouteError('MUSE_PARALLEL_SESSION_REQUIRED')
            try:
                worker=MuseText(client,transport.home,transport.pid,transport.folder)
                return getattr(worker,method)(*args)
            finally:client.session.close()
        def recover_fork(task_id,task,context,instruction):
            if task!='SCENE_CONSULTATION':raise RouteError('MUSE_RECOVERY_SCOPE_NO_RESEND')
            return with_fork('recover_consultation',task_id,task,context,instruction)
        return TextEndpoint(provider,connection_id,transport.model,observed_ready,
                            lambda *a:with_fork('run',*a),parallel_limit=parallel_limit,
                            reconcile_refusal=lambda *a:with_fork('reconcile_refusal',*a),
                            recover_with_id=lambda task_id,task,context,instruction:recover_fork(task_id,task,context,instruction))
    return TextEndpoint(provider, connection_id, transport.model, ready, transport.run,
                        reconcile_refusal=transport.reconcile_refusal if muse else None,
                        recover_with_id=(lambda *a:recover(transport,*a)) if muse else None)


def direct_endpoint(adapter, connection_id, *, ready, envelope=None):
    """Bind a direct adapter to exactly its configured production policy."""
    if not isinstance(adapter, (ClaudeTextAdapter, GeminiTextAdapter)):
        raise RouteError('INVALID_DIRECT_ENDPOINT')
    if adapter.policy not in MULTI_MODES:
        raise RouteError('EXPLICIT_PRODUCTION_POLICY_REQUIRED')
    if not callable(ready):
        raise RouteError('READINESS_CALLBACK_REQUIRED')
    mode = adapter.policy
    selected = production_allowlist(mode, adapter.enabled_providers)
    provider = adapter.provider
    model=adapter.model;transport=adapter.transport
    if provider not in selected:
        raise RouteError('PROVIDER_NOT_ALLOWED_BY_MODE')

    def validate_plan(plan):
        # A mutable adapter must not drift from the bound connection policy.
        if (adapter.policy != mode or adapter.provider != provider or adapter.model!=model or adapter.transport is not transport or
                production_allowlist(adapter.policy, adapter.enabled_providers) != selected or
                plan['mode'] != mode or set(plan['selected']) != selected):
            raise RouteError('ENDPOINT_POLICY_MISMATCH')
        authorize_task(mode, plan['task'], provider, enabled_providers=selected)

    def invoke(task, context, instruction):
        # No creative rewrite; preserve the complete original instruction and context.
        return adapter.generate_json(task, {'instruction': instruction, 'context': context} if envelope is None else envelope(task,context,instruction))

    def invoke_with_id(task_id,task,context,instruction):
        payload={'instruction':instruction,'context':context} if envelope is None else envelope(task,context,instruction)
        return adapter.generate_json(task,payload,request_id=task_id)

    def available():
        # Never call a disabled direct transport.
        return False if adapter.transport is None or credit.direct_block_reason(provider) is not None else ready()

    return TextEndpoint(provider, connection_id, model, available, invoke, validate_plan, invoke_with_id,
                        blocked_reason=lambda plan:credit.direct_block_reason(provider,plan['task']))


def blocked_direct_endpoint(provider):
    """A selected but unavailable provider, with stable owner identity."""
    ident=credit.blocked_identity(provider)
    def deny(*args):raise credit.CreditPolicyBlocked(credit.placeholder_reason(provider))
    return TextEndpoint(provider,ident['connection_id'],ident['model_id'],lambda:False,deny,
                        blocked_reason=lambda plan:credit.placeholder_reason(provider,plan['task']))
