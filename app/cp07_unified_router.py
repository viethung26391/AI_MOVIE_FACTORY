"""CP07 FIX02 P1: provider-neutral text routing core (not wired into Studio yet).

Readiness callbacks are strictly pre-send and must not submit paid jobs.
Once a provider is invoked, only an intact completed result can be reused.
Production adapters, cross-mode legacy reconciliation and UI wiring are later gates.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import hashlib
import json

from filelock import FileLock

from . import gpt_gateway_link as link
from .hf16_ai_router import (
    TASK_CAPABILITIES, authorize_task, production_allowlist, MULTI_MODES, MuseRefused,
)


class RouteError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def require_id(value):
    if not isinstance(value, str) or not link.ID.fullmatch(value):
        raise RouteError('INVALID_ROUTE_ID')
    return value


def plan_route(mode, task, *, enabled_providers=None, priority=None):
    """No I/O. An explicit priority is required when multiple text specialists exist."""
    if mode not in MULTI_MODES:
        raise RouteError('INVALID_PRODUCTION_MODE')
    allowed = production_allowlist(mode, enabled_providers)
    task = str(task).upper()
    cap = TASK_CAPABILITIES.get(task)
    if cap is None and task in ('SCRIPT', 'TEXT', 'REVIEW'):
        cap = {'kind': 'TEXT', 'providers': {'GPT', 'CLAUDE', 'GEMINI', 'MUSE'}}
    if cap is None:
        raise RouteError('UNKNOWN_TASK_CAPABILITY')
    selected = tuple(sorted(allowed))
    if cap['kind'] == 'LOCAL':
        order = ('LOCAL',)
    elif cap['kind'] == 'MUSE_MEDIA':
        order = ('MUSE',)
    else:
        candidates = allowed & cap['providers']
        if priority is None:
            primary = sorted(candidates - {'MUSE'})
            if len(primary) > 1:
                raise RouteError('EXPLICIT_TEXT_PRIORITY_REQUIRED')
            order = tuple(primary + (['MUSE'] if 'MUSE' in candidates else []))
        else:
            if isinstance(priority, (str, bytes)):
                raise RouteError('INVALID_TEXT_PRIORITY')
            order = tuple(priority)
            if len(order) != len(candidates) or set(order) != candidates:
                raise RouteError('INVALID_TEXT_PRIORITY')
    for provider in order:
        authorize_task(mode, task, provider, media=cap['kind']=='MUSE_MEDIA',
                       enabled_providers=selected)
    if not order:
        raise RouteError('NO_CAPABLE_PROVIDER')
    return {'schema': 'CP07_ROUTE_PLAN_V1', 'mode': mode, 'task': task,
            'kind': cap['kind'], 'selected': list(selected), 'order': list(order)}


@dataclass(frozen=True)
class TextEndpoint:
    provider: str
    connection_id: str
    model_id: str
    ready: Callable[[], bool]
    run: Callable[[str, dict, str], dict]
    validate_plan: Callable[[dict], None] | None = None
    run_with_id: Callable[[str, str, dict, str], dict] | None = None
    prepare_with_id: Callable[[str, dict, dict, str], Callable[[], dict] | None] | None = None
    # Explicit caller contract: concurrent invocation and shared resource admission
    # are safe. Existing gateway/direct/pool factories leave this at one.
    parallel_limit: int = 1
    # Optional strictly local reconciliation of a previously claimed refusal.
    reconcile_refusal: Callable[[str, dict, str], MuseRefused | None] | None = None
    # Explicit native endpoint only: recover exact existing claim; never fresh submit.
    recover_with_id: Callable[[str, str, dict, str], dict] | None = None
    # Actual provider admission policy, before readiness/reservation/send claim.
    blocked_reason: Callable[[dict], str | None] | None = None
    # Exact completed-result recovery ONLY. No fresh submit or pre-send retry.
    recover_result_with_id: Callable[[str, str, dict, str], dict] | None = None


def commit_received(receipt,result_path,record,value,*,reconciled_from=None):
    """Commit a verified adapter return before marking the route COMPLETED.
    
    The receipt's pending hash binds the exact result to the original task,
    plan and send claim. No recovery from a bare unbound result file.
    The task lock must already be held.
    """
    if not isinstance(value,dict):
        raise RouteError('INVALID_JSON_RESULT')
    checksum=digest(value)
    if 'pending_result_sha256' in record:
        if record['pending_result_sha256']!=checksum:
            raise RouteError('PENDING_RESULT_HASH_MISMATCH_NO_RESEND')
    if result_path.exists() or result_path.is_symlink():
        raise RouteError('UNEXPECTED_RESULT_FILE_NO_RESEND')
    record['pending_result_sha256']=checksum
    link.save(receipt,record)
    link.save(result_path,value)
    completed=dict(record,state='COMPLETED',result_sha256=checksum)
    completed.pop('pending_result_sha256')
    if reconciled_from is not None:completed['reconciled_from']=reconciled_from
    link.save(receipt,completed)
    return completed


def pending_binding(record,task_id,plan):
    """Validate the durable pending result's original identity and policy."""
    state=record.get('state')
    checksum=record.get('pending_result_sha256')
    if (record.get('schema')!='CP07_UNIFIED_TEXT_V1'
        or record.get('task_id')!=task_id or record.get('plan')!=plan
        or record.get('provider') not in plan['order']
        or state not in ('UNKNOWN','SEND_CLAIMED')
        or not isinstance(checksum,str) or len(checksum)!=64
        or any(c not in '0123456789abcdef' for c in checksum)
        or 'refusal_job_id' in record or 'refusal_output_sha256' in record):
        raise RouteError('PENDING_RESULT_BINDING_INVALID_NO_RESEND')
    require_id(record.get('connection_id'))
    model=record.get('model_id')
    if not isinstance(model,str) or not 0<len(model)<=200:
        raise RouteError('PENDING_RESULT_MODEL_INVALID_NO_RESEND')
    return checksum


def recover_received(receipt,result_path,record,task_id,plan):
    """Disk-only completion of an interrupted local commit, never an AI send."""
    checksum=pending_binding(record,task_id,plan)
    state=record['state']
    if result_path.is_symlink() or not result_path.is_file():
        raise RouteError('PENDING_RESULT_MISSING_NO_RESEND')
    try:
        value=link.load(result_path)
        valid=isinstance(value,dict) and digest(value)==checksum
    except (OSError,ValueError,TypeError,UnicodeError):
        valid=False
    if not valid:
        raise RouteError('PENDING_RESULT_HASH_MISMATCH_NO_RESEND')
    completed=dict(record,state='COMPLETED',result_sha256=checksum,reconciled_from=state)
    completed.pop('pending_result_sha256')
    link.save(receipt,completed)
    return value,completed


class UnifiedTextRouter:
    """Persistent, project-scoped logical task claim. Local project data only.

    A task ID must include the caller's revision/attempt identity. It is not
    derived from mode or provider. Never use a new task ID to retry UNKNOWN.
    Receipts contain no prompt, answer, credential or raw exception message.
    Exact creative result is stored separately as local business data.
    """
    def __init__(self, home, project_id, endpoints):
        self.project_id = require_id(project_id)
        self.home = Path(home)
        self.root = self.home / 'hf16' / project_id / 'unified_text_v1'
        self.root.mkdir(parents=True, exist_ok=True)
        self.endpoints = dict(endpoints)
        for provider, endpoint in self.endpoints.items():
            if provider not in ('GPT', 'CLAUDE', 'GEMINI', 'MUSE') or endpoint.provider != provider:
                raise RouteError('ENDPOINT_PROVIDER_MISMATCH')
            require_id(endpoint.connection_id)
            if type(endpoint.parallel_limit) is not int or not 1<=endpoint.parallel_limit<=10:
                raise RouteError('INVALID_ENDPOINT_PARALLEL_LIMIT')
            if not isinstance(endpoint.model_id, str) or not endpoint.model_id or len(endpoint.model_id)>200:
                raise RouteError('INVALID_MODEL_ID')

    def run(self, task_id, task, context, instruction, *, mode,
            enabled_providers=None, priority=None, preflight=None):
        if preflight is not None and not callable(preflight):raise RouteError('INVALID_PREFLIGHT_CALLBACK')
        task_id = require_id(task_id)
        if not isinstance(context, dict) or not isinstance(instruction, str):
            raise RouteError('INVALID_TEXT_INPUT')
        plan = plan_route(mode, task, enabled_providers=enabled_providers, priority=priority)
        if plan['kind'] != 'TEXT':
            raise RouteError('TEXT_ROUTER_ONLY')
        identity = digest({'project': self.project_id, 'task_id': task_id,
                           'task': plan['task'], 'context': context, 'instruction': instruction})
        receipt = self.root / (task_id + '.json')
        result_path = self.root / (task_id + '.result.json')
        with FileLock(str(receipt)+'.lock', timeout=0):
            if preflight is not None:preflight()
            if receipt.is_symlink() or result_path.is_symlink():raise RouteError('TASK_RECEIPT_LINK_NO_RESEND')
            prior = link.load(receipt) if receipt.exists() else None
            if prior is not None and prior.get('identity') != identity:
                raise RouteError('TASK_ID_PAYLOAD_MISMATCH')
            from .cp07_ufs_prompt_engine import bind
            # Preserve original route identity; the outbound snapshot is separately bound.
            context,instruction,prompt_binding=bind(self.home,self.project_id,plan['task'],context,instruction,prior)
            if prior is not None:
                state = prior.get('state')
                if 'pending_result_sha256' in prior:
                    checksum=pending_binding(prior,task_id,plan)
                    if not result_path.exists() and not result_path.is_symlink():
                        # A crash between durable hash and result file is
                        # recoverable only through the exact original Native
                        # endpoint's completed-result GET contract. Never use
                        # the more permissive pre-send recovery callback here.
                        ep=self.endpoints.get('MUSE') if prior.get('provider')=='MUSE' else None
                        if (ep is None or ep.recover_result_with_id is None
                            or ep.connection_id!=prior['connection_id']
                            or ep.model_id!=prior['model_id']):
                            raise RouteError('PENDING_RESULT_MISSING_NO_RESEND')
                        if preflight is not None:preflight()
                        value=ep.recover_result_with_id(task_id,plan['task'],context,instruction)
                        if not isinstance(value,dict) or digest(value)!=checksum:
                            raise RouteError('PENDING_RESULT_HASH_MISMATCH_NO_RESEND')
                        completed=commit_received(receipt,result_path,prior,value,reconciled_from=state)
                    else:
                        value,completed=recover_received(receipt,result_path,prior,task_id,plan)
                    from .cp07_output_collector import publish_safe
                    publish_safe(self.root,self.project_id,task_id,completed)
                    return value
                if state == 'COMPLETED':
                    if prior.get('provider') not in plan['order']:
                        raise RouteError('CACHED_PROVIDER_NOT_ALLOWED')
                    if not result_path.is_file():
                        raise RouteError('RESULT_MISSING_NO_RESEND')
                    value = link.load(result_path)
                    if not isinstance(value, dict) or digest(value) != prior.get('result_sha256'):
                        raise RouteError('RESULT_HASH_MISMATCH_NO_RESEND')
                    from .cp07_output_collector import publish_safe
                    publish_safe(self.root,self.project_id,task_id,prior)
                    return value
                if state in ('UNKNOWN','SEND_CLAIMED') and prior.get('provider')=='MUSE':
                    ep=self.endpoints.get('MUSE')
                    if (ep is not None and ep.reconcile_refusal is not None
                        and prior.get('plan')==plan and prior.get('connection_id')==ep.connection_id
                        and prior.get('model_id')==ep.model_id and not result_path.exists()):
                        refused=ep.reconcile_refusal(plan['task'],context,instruction)
                        if isinstance(refused,MuseRefused):
                            prior.update(state='REFUSED',reconciled_from=state,
                                         refusal_job_id=refused.job_id,
                                         refusal_output_sha256=link.sha(refused.response.encode()))
                            link.save(receipt,prior)
                            raise refused
                if state in ('UNKNOWN','SEND_CLAIMED') and prior.get('provider')=='MUSE':
                    ep=self.endpoints.get('MUSE')
                    if (ep is not None and ep.recover_with_id is not None
                        and prior.get('schema')=='CP07_UNIFIED_TEXT_V1' and prior.get('task_id')==task_id
                        and prior.get('plan')==plan and 'MUSE' in plan['order']
                        and prior.get('connection_id')==ep.connection_id and prior.get('model_id')==ep.model_id
                        and not result_path.exists()):
                        if preflight is not None:preflight()
                        # Keep the original provider and logical claim. The native
                        # adapter must GET the exact job, and may retry only if the
                        # server proves no send and explicitly authorizes retry.
                        try:
                            value=ep.recover_with_id(task_id,plan['task'],context,instruction)
                            prior=commit_received(receipt,result_path,prior,value,reconciled_from=state)
                        except MuseRefused as ex:
                            prior.update(state='REFUSED',refusal_job_id=ex.job_id,refusal_output_sha256=link.sha(ex.response.encode()),reconciled_from=state)
                            link.save(receipt,prior)
                            raise
                        except Exception:
                            prior.update(state='UNKNOWN')
                            link.save(receipt,prior)
                            raise
                        from .cp07_output_collector import publish_safe
                        publish_safe(self.root,self.project_id,task_id,prior)
                        return value
                if state != 'WAITING_PROVIDER':
                    raise RouteError('TASK_UNRESOLVED_OR_TERMINAL_NO_RESEND')
                if result_path.exists() or result_path.is_symlink():
                    raise RouteError('ORPHAN_RESULT_NO_RESEND')
            elif result_path.exists() or result_path.is_symlink():
                raise RouteError('ORPHAN_RESULT_NO_RESEND')
            rec = {'schema': 'CP07_UNIFIED_TEXT_V1', 'identity': identity,
                   'task_id': task_id, 'plan': plan, 'state': 'WAITING_PROVIDER',
                   'decisions': []}
            if prompt_binding is not None:rec['ufs_prompt_binding']=prompt_binding
            link.save(receipt, rec)
            for provider in plan['order']:
                endpoint = self.endpoints.get(provider)
                if endpoint is None:
                    rec['decisions'].append({'provider': provider, 'reason': 'NOT_CONFIGURED'})
                    link.save(receipt, rec)
                    continue
                if endpoint.blocked_reason is not None:
                    reason=endpoint.blocked_reason(plan)
                    if reason is not None:
                        if not isinstance(reason,str) or not reason or len(reason)>100 or not reason.replace('_','').isalnum() or reason!=reason.upper():
                            raise RouteError('INVALID_PRE_SEND_POLICY_REASON')
                        rec['decisions'].append({'provider':provider,'reason':reason})
                        link.save(receipt,rec)
                        continue
                if endpoint.validate_plan is not None:
                    endpoint.validate_plan(plan)
                # Gemini must remain text-only; the adapter still performs its own gate.
                if provider == 'GEMINI':
                    from .ai_provider_adapters import GeminiTextAdapter
                    GeminiTextAdapter._text_only(context)
                # No paid calls in readiness. Exceptions do not authorize fallback.
                ready = endpoint.ready()
                if type(ready) is not bool:
                    raise RouteError('INVALID_READINESS_RESULT')
                if not ready:
                    rec['decisions'].append({'provider': provider, 'reason': 'NOT_READY_PRE_SEND'})
                    link.save(receipt, rec)
                    continue
                # A pooled endpoint can reserve exact capacity before the send
                # claim. No HTTP or other dispatch is allowed in prepare.
                if preflight is not None:preflight()
                prepared=None
                if endpoint.prepare_with_id is not None:
                    prepared=endpoint.prepare_with_id(task_id,plan,context,instruction)
                    if prepared is None:
                        rec['decisions'].append({'provider':provider,'reason':'POOL_NO_CAPACITY_PRE_SEND'})
                        link.save(receipt,rec)
                        continue
                    if not callable(prepared):raise RouteError('INVALID_PREPARED_ENDPOINT')
                rec.update(state='SEND_CLAIMED', provider=provider,
                           connection_id=endpoint.connection_id, model_id=endpoint.model_id)
                link.save(receipt, rec)
                try:
                    value = (prepared() if prepared is not None else
                             endpoint.run_with_id(task_id,plan['task'],context,instruction)
                             if endpoint.run_with_id is not None else endpoint.run(plan['task'], context, instruction))
                    rec=commit_received(receipt,result_path,rec,value)
                except MuseRefused as ex:
                    rec.update(state='REFUSED',refusal_job_id=ex.job_id,
                               refusal_output_sha256=link.sha(ex.response.encode()))
                    link.save(receipt, rec)
                    raise
                except Exception:
                    rec.update(state='UNKNOWN')
                    link.save(receipt, rec)
                    raise
                # Delivery is committed before this optional local projection.
                # A disk/export failure must never mark a paid result UNKNOWN.
                from .cp07_output_collector import publish_safe
                publish_safe(self.root,self.project_id,task_id,rec)
                return value
            raise RouteError('NO_READY_PROVIDER_PRE_SEND')
