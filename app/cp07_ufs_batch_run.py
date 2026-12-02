"""One explicit batch grant; reuse existing CP07 author and R8 production queue.
No independent scheduler, no automatic publishing, no extra provider permission.
All mutations are made while the caller holds the existing production lock.
"""
from pathlib import Path
from . import cp07_ufs_batch as batch, gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest

VERSION='UFS_BATCH_AUTO_V1'


def signed(body):return dict(body,sha256=digest(body))


def runtime_config(runtime,auto_fact_repair):
    from .cp07_studio_candidate import connection_snapshot
    return {'policy':runtime.policy,'connections':connection_snapshot(runtime),
            'runtime_flags':{k:bool(getattr(runtime,k,False)) for k in ('studio_intelligence','native_screenplay','creative_markdown')},
            'auto_fact_repair':auto_fact_repair is True}


def config_valid(config):
    from .cp07_production_policy import normalize
    flags=config['runtime_flags']
    return (set(config)=={'policy','connections','runtime_flags','auto_fact_repair'}
        and normalize(**config['policy'])==config['policy']
        and set(config['connections'])==set(config['policy']['enabled_providers'])
        and set(flags)=={'studio_intelligence','native_screenplay','creative_markdown'}
        and all(type(v) is bool for v in flags.values()) and flags['studio_intelligence']
        and type(config['auto_fact_repair']) is bool)


def read_grant(store,pid):
    got=batch.read_member(store,pid)
    if got is None:return None
    manifest,_=got;root=batch.paths(store.path.parent,manifest['batch_id']);path=root/'authorization.json'
    if path.is_symlink():raise RouteError('UFS_BATCH_GRANT_SCOPE')
    if not path.exists():return None
    rec=link.load(path)
    if (not isinstance(rec,dict) or set(rec)!={'schema','batch_sha256','config','attempts','first_note','authorization','sha256'}
        or rec['schema']!=VERSION or rec['batch_sha256']!=manifest['sha256']
        or rec['authorization']!='USER_OPT_IN_ENTIRE_BATCH' or type(rec['attempts']) is not int or not 1<=rec['attempts']<=30
        or not isinstance(rec['first_note'],str) or not config_valid(rec['config'])
        or signed({k:v for k,v in rec.items() if k!='sha256'})!=rec):
        raise RouteError('UFS_BATCH_GRANT_CHANGED')
    return manifest,rec


def grant(store,pid,runtime,auto_fact_repair,note,attempts):
    """Called only after explicit UI consent, under the production lock."""
    from .cp07_studio_candidate import ensure_fresh
    from .cp07_ufs_setup import load_selection
    from .cp07_ufs_auto import requested
    got=batch.read_member(store,pid)
    if got is None or got[1]['index']!=1:raise RouteError('UFS_BATCH_START_FIRST_REQUIRED')
    manifest,_=got;home=store.path.parent
    config=runtime_config(runtime,auto_fact_repair)
    if type(attempts) is not int or not 1<=attempts<=30 or not isinstance(note,str) or not config_valid(config):
        raise RouteError('UFS_BATCH_GRANT_CONFIG')
    if read_grant(store,pid) is not None:raise RouteError('UFS_BATCH_ALREADY_AUTHORIZED_USE_RESUME')
    for member in manifest['members']:
        target=member['project_id'];bound=batch.read_member(store,target)
        if bound is None or bound[0]!=manifest:raise RouteError('UFS_BATCH_MEMBER_CHANGED')
        setup=load_selection(home,target)
        if setup is None or not requested(setup['recipe_inputs']):raise RouteError('UFS_BATCH_ALL_AUTO_REQUIRED')
        ensure_fresh(store,target)
    rec=signed({'schema':VERSION,'batch_sha256':manifest['sha256'],'config':config,'attempts':attempts,
                'first_note':note,'authorization':'USER_OPT_IN_ENTIRE_BATCH'})
    link.save(batch.paths(home,manifest['batch_id'])/'authorization.json',rec)
    return manifest,rec


def proof(store,pid,manifest,grant):
    from .cp07_studio_candidate import verified_draft
    from .cp07_ufs_auto import enabled,script_ready
    from .cp07_ufs_serial import read_receipt,verify_delivery,enabled as serial_enabled
    from .cp07_output_collector import current_preview_rows,open_current_preview
    from .cp07_ufs_publish import verified_publication_folder
    from .cp07_ufs_resume import runtime_binding
    home=Path(store.path.parent).resolve();bound=batch.read_member(store,pid)
    if bound is None or bound[0]!=manifest:raise RouteError('UFS_BATCH_MEMBER_CHANGED')
    owner,checkpoint=verified_draft(home,pid)
    if not enabled(owner) or not script_ready(store,pid) or checkpoint['state']!='IMPORTED':raise RouteError('UFS_BATCH_IMPORT_REQUIRED')
    if any(owner.get(k)!=v for k,v in runtime_binding(grant['config']).items()) or owner.get('auto_fact_repair')!=grant['config']['auto_fact_repair']:
        raise RouteError('UFS_BATCH_OWNER_CONFIG_CHANGED')
    revision=store.project(pid)['revision'];ids=batch.validate_episode_coverage(store.scenes(pid),bound[1]['episodes'])
    current={r['episode']:r for r in current_preview_rows(home,pid,revision,ids)};rows=[]
    for ep in ids:
        if serial_enabled(owner):
            serial=read_receipt(home,pid,ep)
            if serial is None:raise RouteError('UFS_BATCH_SERIAL_OUTPUT_MISSING:'+ep)
            delivery=verify_delivery(store,home,pid,ep,owner,serial);render=serial['render_revision'];draft=serial['draft_sha256']
        else:
            row=current.get(ep)
            if row is None:raise RouteError('UFS_BATCH_OUTPUT_MISSING:'+ep)
            render=row['revision'];draft=row['sha256'];delivery=open_current_preview(store,home,pid,ep,render,draft)
        folder=verified_publication_folder(home,pid,ep,render,delivery)
        pub=link.load(folder/'manifest.json')
        if pub.get('uploaded') is not False or pub.get('approval')!='NOT_GRANTED':raise RouteError('UFS_BATCH_PUBLICATION_SCOPE')
        rows.append({'episode':ep,'render_revision':render,'draft_sha256':draft,'delivery_sha256':delivery['sha256'],
                     'publication_sha256':pub['sha256']})
    if store.project(pid)['revision']!=revision:raise RouteError('UFS_BATCH_OUTPUT_CHANGED')
    return signed({'schema':VERSION,'batch_sha256':manifest['sha256'],'grant_sha256':grant['sha256'],
                   'project_id':pid,'owner_sha256':owner['sha256'],'episodes':rows,'state':'INTERNAL_DRAFT_SET_VERIFIED'})


def done_path(home,manifest,pid):
    from .cp07_unified_router import require_id
    p=batch.paths(home,manifest['batch_id'])/'completed'/(require_id(pid)+'.json')
    if p.resolve()!=p or p.is_symlink():raise RouteError('UFS_BATCH_COMPLETION_SCOPE')
    return p


def next_member(store,manifest,grant):
    """Do not skip a failed/missing member or trust a stale COMPLETE label."""
    next_pid=None
    for m in manifest['members']:
        pid=m['project_id'];p=done_path(store.path.parent,manifest,pid)
        if not p.exists():
            if next_pid is None:next_pid=pid
            continue
        if next_pid is not None:raise RouteError('UFS_BATCH_COMPLETION_GAP')
        if link.load(p)!=proof(store,pid,manifest,grant):raise RouteError('UFS_BATCH_COMPLETION_CHANGED_NO_RESEND')
    return next_pid


def admission(store,pid,runtime,auto_fact_repair,note,*,resume=False,attempts=None):
    """Same boundary for author and recovery. Does not itself call providers."""
    got=read_grant(store,pid)
    if attempts is not None:
        if got is not None:raise RouteError('UFS_BATCH_ALREADY_AUTHORIZED_USE_RESUME')
        got=grant(store,pid,runtime,auto_fact_repair,note,attempts)
    if got is None:return None
    manifest,record=got
    if next_member(store,manifest,record)!=pid:raise RouteError('UFS_BATCH_ACTIVE_MEMBER_REQUIRED')
    if record['config']!=runtime_config(runtime,auto_fact_repair):raise RouteError('UFS_BATCH_RUNTIME_CHANGED_NO_RESEND')
    if not resume:
        expected=record['first_note'] if manifest['members'][0]['project_id']==pid else ''
        if note!=expected:raise RouteError('UFS_BATCH_NOTE_CHANGED_NO_RESEND')
    return record


def production_admission(store,pid,runtime,owner):
    got=read_grant(store,pid)
    if got is None:return None
    manifest,record=got
    if next_member(store,manifest,record)!=pid:raise RouteError('UFS_BATCH_ACTIVE_MEMBER_REQUIRED')
    if record['config']!=runtime_config(runtime,owner['auto_fact_repair']):raise RouteError('UFS_BATCH_RUNTIME_CHANGED_NO_RESEND')
    return record


def complete(store,pid):
    got=read_grant(store,pid)
    if got is None:return None
    manifest,record=got
    if next_member(store,manifest,record)!=pid:raise RouteError('UFS_BATCH_ACTIVE_MEMBER_REQUIRED')
    receipt=proof(store,pid,manifest,record);p=done_path(store.path.parent,manifest,pid)
    if p.exists():raise RouteError('UFS_BATCH_ALREADY_COMPLETED')
    link.save(p,receipt)
    ids=[m['project_id'] for m in manifest['members']];index=ids.index(pid)+1
    return {'batch_id':manifest['batch_id'],'completed':index,'total':len(ids),
            'next_project_id':ids[index] if index<len(ids) else None,'state':'INTERNAL_DRAFT_SET_VERIFIED'}
