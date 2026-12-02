"""Opt-in episode admission fence on the existing R8 film scheduler.
No new media scheduler, lease system, creative decision or release approval.
"""
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

VERSION='UFS_SERIAL_DELIVERY_V1'


def requested(recipe_id,inputs):
    value=(inputs or {}).get('strict_serial',False)
    if type(value) is not bool or (value and recipe_id!='PHIMBO_VN'):
        raise RouteError('UFS_SERIAL_MODE_INVALID')
    return value


def enabled(owner):
    plan=owner.get('ufs_recipe_plan',{})
    return owner.get('ufs_serial_version')==VERSION and requested(plan.get('recipe_id'),plan.get('preview',{}).get('recipe_inputs'))


def episode_ids(scenes):
    from .storage import re_episode
    ids=sorted({s['episode_id'] for s in scenes})
    if not ids or not all(re_episode(ep) for ep in ids):raise RouteError('UFS_SERIAL_EPISODES_INVALID')
    for ep in ids:
        season=int(ep[1:3]);number=int(ep[4:6])
        if season<1 or number<1 or (number>1 and ep[:4]+str(number-1).zfill(2) not in ids):
            raise RouteError('UFS_SERIAL_EPISODE_GAP')
    return ids


def scope_guard(scenes,shots,slots,all_scenes,all_shots,episode):
    """A dependency on a later episode must not silently dispatch its media."""
    allowed={s['id'] for s in scenes};sid_ep={s['id']:s['episode_id'] for s in all_scenes}
    shot_ep={s['id']:sid_ep.get(s['scene_id']) for s in all_shots}
    if not allowed or any(s['episode_id']!=episode for s in scenes) or any(s['scene_id'] not in allowed for s in shots):
        raise RouteError('UFS_SERIAL_SCOPE_CHANGED')
    for s in slots:
        kind=s['owner_type'];oid=s['owner_id']
        target=sid_ep.get(oid) if kind=='storyboard' else shot_ep.get(oid) if kind=='keyframe' else episode
        if target is None or target>episode:raise RouteError('UFS_SERIAL_FUTURE_MEDIA_DEPENDENCY')


def receipt_path(home,pid,ep):
    return Path(home)/'hf16'/require_id(pid)/'ufs_serial'/ (require_id(ep)+'.json')


def read_receipt(home,pid,ep):
    p=receipt_path(home,pid,ep)
    if p.is_symlink() or p.resolve()!=p.absolute():raise RouteError('UFS_SERIAL_RECEIPT_SCOPE')
    if not p.exists():return None
    rec=link.load(p)
    required={'schema','project_id','episode','owner_sha256','render_revision','draft_sha256','delivery_sha256','music_requested','burn','completion','sha256'}
    if (not isinstance(rec,dict) or set(rec) not in (required,required|{'publication_sha256'},required|{'publication_sha256','prop_registry_sha256'})
        or rec['schema']!=VERSION or (rec['project_id'],rec['episode'])!=(pid,ep)
        or type(rec['render_revision']) is not int or rec['render_revision']<0
        or any(type(rec[k]) is not bool for k in ('music_requested','burn'))
        or rec['completion'] not in ('COMPLETE_WITH_NOTES','DRAFT_REVIEWED')
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec['sha256']):
        raise RouteError('UFS_SERIAL_RECEIPT_CHANGED')
    return rec


def verify_delivery(store,home,pid,ep,owner,rec):
    from .cp07_episode_binding import capture,check_binding
    from .cp07_output_collector import film_delivery
    from .hf16_fix01j import settings
    home=Path(home).resolve();revision=store.project(pid)['revision']
    if not enabled(owner) or owner['sha256']!=rec['owner_sha256'] or rec['render_revision']>revision:
        raise RouteError('UFS_SERIAL_OWNER_CHANGED')
    cfg=settings(home,pid)
    if cfg['burn_subtitles']!=rec['burn'] or cfg['cp07_auto_music_preview']!=rec['music_requested']:
        raise RouteError('UFS_SERIAL_OUTPUT_SETTINGS_CHANGED')
    ep_sha=capture(store.path,pid,ep,revision)
    ref=home/'fix01j'/pid/'edit'/ep/str(rec['render_revision'])/'draft_ref.json'
    if ref.resolve()!=ref or not ref.is_file():raise RouteError('UFS_SERIAL_DRAFT_MISSING')
    draft=link.load(ref)
    if draft.get('sha256')!=rec['draft_sha256'] or not check_binding(draft,ep_sha):
        raise RouteError('UFS_SERIAL_EPISODE_CHANGED')
    delivery=film_delivery(home,pid,ep,rec['render_revision'],draft,music_requested=rec['music_requested'],burn=rec['burn'])
    if delivery['sha256']!=rec['delivery_sha256'] or capture(store.path,pid,ep,revision)!=ep_sha:
        raise RouteError('UFS_SERIAL_DELIVERY_CHANGED')
    if owner.get('ufs_serial_publication_required'):
        if publication_hash(home,pid,ep,rec['render_revision'],delivery)!=rec.get('publication_sha256'):
            raise RouteError('UFS_SERIAL_PUBLICATION_CHANGED')
    if owner.get('ufs_prop_registry_version'):
        from .cp07_ufs_props import read
        read(home,pid,ep,rec)
    return delivery


def publication_hash(home,pid,ep,revision,delivery):
    from .cp07_ufs_publish import verified_publication_folder
    root=verified_publication_folder(home,pid,ep,revision,delivery)
    rec=link.load(root/'manifest.json')
    if rec.get('uploaded') is not False or rec.get('approval')!='NOT_GRANTED':raise RouteError('UFS_SERIAL_PUBLICATION_SCOPE')
    return rec['sha256']


def record_delivery(store,home,pid,ep,owner,result):
    from .hf16_fix01j import settings
    home=Path(home).resolve();cfg=settings(home,pid);delivery=result.get('delivery',{})
    if delivery.get('state') not in ('INTERNAL_PREVIEW_READY','INTERNAL_PREVIEW_WITH_NOTES'):
        raise RouteError('UFS_SERIAL_DELIVERY_REQUIRED')
    body={'schema':VERSION,'project_id':pid,'episode':ep,'owner_sha256':owner['sha256'],
          'render_revision':delivery['revision'],'draft_sha256':result['sha256'],'delivery_sha256':delivery['sha256'],
          'music_requested':bool(cfg['cp07_auto_music_preview']),'burn':bool(cfg['burn_subtitles']),
          'completion':'COMPLETE_WITH_NOTES' if result.get('completion')!='DRAFT_REVIEWED' else 'DRAFT_REVIEWED'}
    if owner.get('ufs_serial_publication_required'):
        body['publication_sha256']=publication_hash(home,pid,ep,delivery['revision'],delivery)
    if owner.get('ufs_prop_registry_version'):
        from .cp07_ufs_props import freeze
        body['prop_registry_sha256']=freeze(store,pid,ep,owner,body['draft_sha256'])
    rec=dict(body,sha256=digest(body));verify_delivery(store,home,pid,ep,owner,rec)
    old=read_receipt(home,pid,ep)
    if old is not None and old!=rec:raise RouteError('UFS_SERIAL_RECEIPT_CHANGED')
    if old is None:link.save(receipt_path(home,pid,ep),rec)
    return rec


def completed_prefix(store,home,pid,owner,ids):
    records={};gap=False
    for ep in ids:
        rec=read_receipt(home,pid,ep)
        if rec is None:gap=True;continue
        if gap:raise RouteError('UFS_SERIAL_COMPLETION_GAP')
        verify_delivery(store,home,pid,ep,owner,rec)
        records[ep]=rec
    return records


def next_episode(ids,completed,requested_episode=''):
    pending=next((ep for ep in ids if ep not in completed),None)
    if requested_episode and requested_episode!=pending:
        raise RouteError('UFS_SERIAL_FIRST_INCOMPLETE_REQUIRED')
    return pending
