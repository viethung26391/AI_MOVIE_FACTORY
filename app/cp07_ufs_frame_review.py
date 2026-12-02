"""Bind visual keyframe QC to the exact planned prop state and locked parents.
Reuse the native candidate journal and Muse Master comparison review; no new
transport, no artistic decision by the Tool, no retroactive approval.
"""
import json
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_ufs_prop_master import resolve_refs

VERSION='UFS_PROP_FRAME_REVIEW_V1'


def required(store,pid,slot):
    if slot['owner_type']!='keyframe':return False
    from .cp07_studio_candidate import owner_path,read_owner
    marker=owner_path(store.path.parent,pid)
    if not marker.is_file():return False
    return read_owner(store.path.parent,pid).get('ufs_prop_frame_review_version')==VERSION


def frame_context(store,pid,slot,asset,parents):
    from . import native,hf16_direction as direction
    from .cp07_studio_candidate import read_owner
    owner=read_owner(store.path.parent,pid)
    if (owner.get('ufs_prop_frame_review_version')!=VERSION or slot['owner_type']!='keyframe'
        or asset['owner_type']!='keyframe' or asset['owner_id']!=slot['owner_id']
        or slot['project_id']!=pid):raise RouteError('UFS_FRAME_REVIEW_SCOPE')
    sh=store.shot(pid,slot['owner_id'])
    if not sh:raise RouteError('UFS_FRAME_REVIEW_SHOT')
    ctx=direction.context_for(store,pid,sh);obj,_=direction.approved(store,pid,sh)
    props=resolve_refs(store,pid,owner,ctx,obj)
    expected={sid:a['asset_id'] for sid,a in props}
    spec=json.loads(slot['spec']);actual={};labels={}
    if not isinstance(parents,dict) or not set(spec['depends_on_asset_keys'])<=set(parents):
        raise RouteError('UFS_FRAME_REFERENCE_MISSING')
    for sid,aid in sorted(parents.items()):
        parent=native.get_slot(store,pid,sid);a=native.resolve(store,pid,sid)
        if not parent or a['asset_id']!=aid:raise RouteError('UFS_FRAME_REFERENCE_CHANGED')
        if parent['owner_type']=='prop':actual[sid]=aid
        labels[sid]={'asset_id':aid,'owner_type':parent['owner_type'],'owner_id':parent['owner_id'],'sha256':a['sha256']}
    if actual!=expected:raise RouteError('UFS_FRAME_PROP_REFERENCES_CHANGED_NO_RESEND')
    if not expected:return None
    end=slot['role']=='last_keyframe';state={p['id']:p['tracks'][-1 if end else 0]['v'] for p in obj['props']}
    return {'project_id':pid,'slot_id':slot['slot_id'],'candidate_sha256':asset['sha256'],
            'role':slot['role'],'name':sh['id'],'description':'Authored keyframe with locked physical prop references',
            'prompt':spec['prompt'],'negative_prompt':spec.get('negative_prompt',''),'parent_asset_ids':parents,
            'direction_input_sha256':ctx['input_sha256'],'direction_sha256':digest(obj),
            'frame_endpoint':'END' if end else 'START','planned_prop_state':state,'reference_labels':labels}


def verify_receipt(home,pid,slot,asset,ctx):
    from .cp07_ufs_auto_master import VERSION as REVIEW_VERSION,validate_report
    from .media import file_sha256
    root=Path(home).resolve()/'hf16'/require_id(pid)/'ufs_master_review'/require_id(slot['slot_id'])/require_id(asset['asset_id'])
    p=root/'review.json';attachment=root/'comparison.png'
    if root.resolve()!=root or any(x.is_symlink() or not x.is_file() for x in (p,attachment)):
        raise RouteError('UFS_FRAME_REVIEW_REQUIRED')
    rec=link.load(p);identity=digest({'schema':REVIEW_VERSION,'context':ctx})
    if (not isinstance(rec,dict) or rec.get('schema')!=REVIEW_VERSION or rec.get('identity')!=identity
        or rec.get('human_approved') is not False or rec.get('attachment_sha256')!=file_sha256(attachment)
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec.get('sha256')
        or validate_report(rec.get('report'),asset['sha256'])['decision']!='USE'):
        raise RouteError('UFS_FRAME_REVIEW_CHANGED_NO_RESEND')
    return rec


def attempt_context(store,pid,slot,asset):
    attempt=store.one('SELECT * FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,slot['slot_id'],asset['asset_id']))
    if not attempt:raise RouteError('UFS_FRAME_ATTEMPT_REQUIRED')
    return frame_context(store,pid,slot,asset,json.loads(attempt['inputs']))


def assert_frame_review(store,pid,slot,asset):
    if not required(store,pid,slot):return
    ctx=attempt_context(store,pid,slot,asset)
    if ctx is not None:verify_receipt(store.path.parent,pid,slot,asset,ctx)


def review_frame(engine,slot,asset):
    from .cp07_ufs_auto_master import review_candidate
    from .hf15_auto import MuseTransport
    ctx=attempt_context(engine.store,engine.pid,slot,asset)
    if ctx is None:return 'USE'
    if engine.check_stop():raise RouteError('UFS_FRAME_REVIEW_SAFE_STOP')
    muse=MuseTransport(engine.client,scope=engine.pid+'/UFS_PROP_FRAME_REVIEW',stop=engine.stop,
                       notify=lambda x:engine.activity('MASTER_QC',slot['slot_id'],detail=x))
    report=review_candidate(engine.store,engine.pid,slot,asset,muse,engine.stop)
    if report['decision']=='USE':verify_receipt(engine.home,engine.pid,slot,asset,ctx)
    return report['decision']
