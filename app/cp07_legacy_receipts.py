"""P4A: strict legacy receipt reader and offline result adoption preview.

A missing receipt is NOT evidence of an unsent request. No provider calls,
receipt mutations or production cutover are performed by the preview.
"""
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .hf15_auto import hash_obj

STATES = {'GPT_PENDING','MUSE_PENDING','COMPLETED','REFUSED'}
PROVIDERS = {'GPT','MUSE'}


def read_route(path):
    """Fail closed on damaged/unknown legacy routing receipts."""
    try:
        rec = link.load(path)
    except (OSError, ValueError, UnicodeError) as exc:
        raise ValueError('LEGACY_ROUTE_UNREADABLE_NO_RESEND') from exc
    if not isinstance(rec, dict) or rec.get('state') not in STATES or rec.get('provider') not in PROVIDERS:
        raise ValueError('LEGACY_ROUTE_INVALID_NO_RESEND')
    state = rec['state']
    provider = rec['provider']
    if state in ('GPT_PENDING','MUSE_PENDING') and state != provider+'_PENDING':
        raise ValueError('LEGACY_ROUTE_PROVIDER_MISMATCH')
    if state == 'COMPLETED':
        value = rec.get('result')
        if not isinstance(value, dict) or hash_obj(value) != rec.get('result_sha256'):
            raise ValueError('ROUTE_RESULT_HASH')
    if state == 'REFUSED':
        if provider != 'MUSE' or not isinstance(rec.get('job_id'),str) or not rec['job_id'] or not isinstance(rec.get('response'),str):
            raise ValueError('LEGACY_REFUSAL_INVALID_NO_RESEND')
    return rec


def route_path(home, project_id, task, context, instruction, *, episode=None):
    if not isinstance(project_id,str) or not link.ID.fullmatch(project_id):
        raise ValueError('INVALID_PROJECT')
    if not isinstance(task,str) or not task or not isinstance(context,dict) or not isinstance(instruction,str):
        raise ValueError('INVALID_LEGACY_TASK')
    home = Path(home)
    if episode is None:
        folder = home/'hf16'/project_id/'muse'
    else:
        if not isinstance(episode,str) or not link.ID.fullmatch(episode):
            raise ValueError('INVALID_EPISODE')
        folder = home/'hf15'/project_id/episode/'muse'
    return folder/('route_'+hash_obj({'task':task,'context':context,'instruction':instruction})+'.json')


def adoption_preview(home, project_id, task, context, instruction, *, mode,
                     enabled_providers=None, priority=None, episode=None):
    """Read exact legacy scope under the same lock as the old Router.

    Returns result only when integrity and new mode allow it. This is an
    observation, not an atomic migration or permission to initiate a send.
    """
    from .cp07_unified_router import plan_route
    plan = plan_route(mode,task,enabled_providers=enabled_providers,priority=priority)
    if plan['kind'] != 'TEXT':
        raise ValueError('TEXT_ADOPTION_ONLY')
    path = route_path(home,project_id,task,context,instruction,episode=episode)
    base = {'route_id':path.stem,'project_id':project_id,'episode':episode,
            'send_authorized':False}
    if not path.parent.is_dir():
        return dict(base,status='NO_RECEIPT_NOT_PROOF_OF_NO_SEND')
    with FileLock(str(path)+'.lock',timeout=0):
        if not path.exists():
            return dict(base,status='NO_RECEIPT_NOT_PROOF_OF_NO_SEND')
        rec = read_route(path)
        if rec['state'] == 'REFUSED':
            return dict(base,status='REFUSED_NO_RESEND',provider=rec['provider'])
        if rec['state'] != 'COMPLETED':
            return dict(base,status='RECONCILE_ORIGINAL_PROVIDER',provider=rec['provider'])
        if rec['provider'] not in plan['order']:
            return dict(base,status='CACHED_PROVIDER_NOT_ALLOWED',provider=rec['provider'])
        return dict(base,status='VERIFIED_LEGACY_RESULT',provider=rec['provider'],
                    result=rec['result'],result_sha256=rec['result_sha256'])
