"""P6B3A: bind editor music and pre-production revision preview to candidate runtime."""
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_studio_candidate import owner_path,bound_runtime,verified_draft,authorize_production
from .cp07_unified_router import RouteError
from .media import file_sha256


def evidence_paths(home,pid,rid):
    home=Path(home).resolve()
    root=home/'gpt2api_link'/pid
    paths=list(root.glob('*/research_pack.json'))
    if owner_path(home,pid).exists():
        owner,rec=verified_draft(home,pid)
        if rid!=owner['request_id']:raise RouteError('CP07_EVIDENCE_REQUEST_MISMATCH')
        # Only the verified original request pack, not unrelated legacy records.
        paths=[home/'hf16'/pid/'prepared_screenplay_pilot'/rid/'research_pack.json']
    return paths


def revision_preview(store,pid,runtime,snap,report,indices,note):
    from . import hf16_revision as rev
    rt=bound_runtime(store.path.parent,pid,runtime)
    owner,rec=verified_draft(store.path.parent,pid)
    if rec['state']!='IMPORTED' or snap['identity']['request_id']!=rec['request_id']:
        raise RouteError('CP07_REVISION_ORIGINAL_IMPORT_REQUIRED')
    # The bound runtime owns the creative level; never silently downgrade.
    from .cp07_revision_chain import verify_chain
    verify_chain(store,pid)
    path,result=rev.create(store,snap,report,indices,note,rt.revision())
    if owner['auto_fact_repair'] and result['audit'].get('state')=='REVIEW_REQUIRED' and result['audit'].get('review',{}).get('unsupported'):
        from .cp07_revision_fact_repair import repair
        return repair(store,path,rt)
    return path,result


def mix_current(store,pid,ep,runtime,rec,notify=lambda _:None,*,permission=False,stop=None):
    from . import hf16_fix01j as j,hf15_auto as a
    rt=authorize_production(store,pid,runtime,'film')
    if permission is not True:raise RouteError('POST_INTERNAL_PREVIEW_PERMISSION_REQUIRED')
    rev=store.project(pid)['revision']
    ref=j.root(store.path.parent,pid)/'edit'/ep/str(rev)/'draft_ref.json'
    if not ref.is_file():raise RouteError('CP07_CURRENT_SCRIPT_FIRST_DRAFT_REQUIRED')
    saved=link.load(ref)
    if (saved!=rec or rec.get('project_id')!=pid or rec.get('episode')!=ep or
        rec.get('revision')!=rev or rec.get('editorial_engine')!='SCRIPT_FIRST_FINAL_EDITOR_V1' or
        rec.get('cp07_post_review',{}).get('picture_sha256')!=rec.get('sha256') or
        file_sha256(rec['picture'])!=rec['sha256']):
        raise RouteError('CP07_CURRENT_SCRIPT_FIRST_DRAFT_REQUIRED')
    root=rt.home/'hf16'/pid/'post_pilot'/rec['sha256']
    kwargs={'stop':stop} if stop is not None else {}
    media=a.MuseTransport(rt.muse_transport.client.fork(),scope=pid+'/'+ep+'/CP07_MUSIC',**kwargs)
    try:return a.mix_auto(rec,media,rt.post(internal_preview=True),root,notify)
    finally:media.client.session.close()
