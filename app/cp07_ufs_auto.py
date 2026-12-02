"""Opt-in unattended authorization bound to the exact CP07 owner and applied script.
Machine review is never represented as human approval. No new scheduler.
"""
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

VERSION='UFS_AUTO_AZ_V1'


def requested(inputs):
    value=(inputs or {}).get('che_do_chay','STEP_REVIEW')
    if value not in ('AUTO_AZ','STEP_REVIEW'):raise RouteError('UFS_RUN_MODE_INVALID')
    return value=='AUTO_AZ'


def enabled(owner):
    return (owner.get('ufs_auto_version')==VERSION and
            requested(owner.get('ufs_recipe_plan',{}).get('preview',{}).get('recipe_inputs',{})))


def script_record(store,pid):
    from .cp07_studio_candidate import verified_draft
    from .cp07_revision_chain import verify_chain
    from .hf14_policy import screenplay
    owner,rec=verified_draft(store.path.parent,pid)
    if not enabled(owner) or rec['state']!='IMPORTED':raise RouteError('UFS_AUTO_IMPORT_REQUIRED')
    verify_chain(store,pid)
    applied=[x for x in store.proposals(pid) if x['status']=='APPLIED']
    if len(applied)!=1 or applied[0]['request_id']!=owner['request_id']:
        raise RouteError('UFS_AUTO_ORIGINAL_PROPOSAL_REQUIRED')
    prop=applied[0]['id'];_,sha,state=screenplay(store,pid,prop)
    if state!='APPLIED':raise RouteError('UFS_AUTO_SCRIPT_STATE')
    body={'schema':VERSION,'project_id':pid,'owner_sha256':owner['sha256'],
          'proposal':prop,'script_sha256':sha,'package_sha256':rec['result_sha256'],
          'authorization':'USER_OPT_IN_AUTO_AZ','review':'AI_AND_NATIVE_VALIDATOR',
          'human_approved':False}
    return dict(body,sha256=digest(body))


def script_path(home,pid):
    return Path(home)/'hf14'/require_id(pid)/'ufs_auto_script.json'


def accept_import(store,pid):
    rec=script_record(store,pid);p=script_path(store.path.parent,pid)
    if p.is_symlink() or p.resolve()!=p.absolute():raise RouteError('UFS_AUTO_SCRIPT_SCOPE')
    if p.exists() and link.load(p)!=rec:raise RouteError('UFS_AUTO_SCRIPT_CHANGED')
    if not p.exists():link.save(p,rec)
    return rec


def script_ready(store,pid):
    from .hf14_policy import script_approval
    if script_approval(store,pid):return True
    p=script_path(store.path.parent,pid)
    if not p.is_file() or p.is_symlink() or p.resolve()!=p.absolute():return False
    try:return link.load(p)==script_record(store,pid)
    except (ValueError,TypeError,KeyError,OSError):return False


def auto_master_enabled(store,pid):
    from .cp07_studio_candidate import owner_path,read_owner
    if not owner_path(store.path.parent,pid).is_file():return False
    owner=read_owner(store.path.parent,pid)
    return enabled(owner) and script_ready(store,pid)
