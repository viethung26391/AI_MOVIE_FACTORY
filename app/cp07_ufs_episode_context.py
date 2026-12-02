"""Explicit predecessor for strict serial production, including season boundaries."""
from .cp07_unified_router import RouteError
from .cp07_ufs_serial import episode_ids,read_receipt

VERSION='UFS_SERIAL_CONTINUITY_V1'


def dependencies(episodes,current,configured):
    ids=episode_ids([{'episode_id':ep} for ep in episodes])
    if current not in ids:raise RouteError('UFS_CONTINUITY_TARGET_MISSING')
    if not set(configured)<=set(ids):raise RouteError('UFS_CONTINUITY_DEPENDENCY_MISSING')
    index=ids.index(current)
    previous=ids[index-1] if index else None
    return sorted(set(configured)|({previous} if previous else set())),previous


def predecessor_context(home,pid,owner_sha,source,current,previous):
    """Bind a completed predecessor receipt and the existing observed projection.
    Do not promote a missing/uncertain Muse review to verified footage.
    R8 separately revalidates the full predecessor delivery before advancement.
    """
    body={'schema':VERSION,'episode_id':current,'previous_episode_id':previous,
          'basis':'RECORDED_PRODUCTION_EVIDENCE_NOT_NEW_SCREENPLAY_OR_HUMAN_APPROVAL'}
    if previous is None:return dict(body,state='FIRST_EPISODE')
    rec=read_receipt(home,pid,previous)
    if rec is None or rec.get('owner_sha256')!=owner_sha:
        raise RouteError('UFS_CONTINUITY_PREDECESSOR_REQUIRED')
    try:observed=source['episodes'][previous]['recorded_cp06_evidence']
    except KeyError as ex:raise RouteError('UFS_CONTINUITY_EVIDENCE_SCOPE') from ex
    state=observed.get('state')
    if not isinstance(state,str) or not state:raise RouteError('UFS_CONTINUITY_EVIDENCE_SCHEMA')
    if state=='RECORDED_CP06_REVIEW_SOURCE_MATCHED':
        if observed.get('picture_sha256')!=rec['draft_sha256'] or observed.get('render_revision')!=rec['render_revision']:
            raise RouteError('UFS_CONTINUITY_PREDECESSOR_CHANGED')
    return dict(body,state='PREDECESSOR_DELIVERY_RECORDED',receipt_sha256=rec['sha256'],
                delivery_sha256=rec['delivery_sha256'],render_revision=rec['render_revision'],
                completion=rec['completion'],recorded_review_state=state)
