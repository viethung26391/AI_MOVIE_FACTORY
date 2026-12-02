"""Versioned physical prop Masters on the existing native image job/asset tables.
Only new opted-in AUTO owners use this path. No package schema change, no
standalone gateway, no silent replacement of a locked reference.
"""
import json
import re
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

VERSION='UFS_PROP_MASTER_V1'
ROLE='ufs_prop_master'
MAX_REFS=10


def enabled(owner):
    return owner.get('ufs_prop_master_version')==VERSION


def prop_rows(ctx,obj):
    """The AI direction determines what physical objects are present. Do not
    generate an image for an object only offscreen/consumed throughout the shot.
    Use its earlier validated description when available, never infer aliases.
    """
    known={r['id']:r['description'] for r in ctx.get('known_prop_registry',[])}
    rows={}
    for p in obj['props']:
        if not any(x['v']['state'] in ('held','supported','free_motion') for x in p['tracks']):continue
        ident=p['id'];desc=known.get(ident,p['description'])
        if (not re.fullmatch(r'PROP_[A-Za-z0-9_]{1,100}',ident) or ident in rows
            or not isinstance(desc,str) or not 0<len(desc.strip())<=3000):raise RouteError('UFS_PROP_MASTER_IDENTITY')
        rows[ident]=desc
    return [{'id':k,'description':rows[k]} for k in sorted(rows)]


def slot_id(pid,prop_id):
    return 'SLOT_UFSP_'+digest({'project':require_id(pid),'prop':prop_id})[:32].upper()


def spec_for(owner,prop):
    # Tool formats the approved AI description; it does not redesign the object.
    prompt=('Create ONE clean reference image of this exact physical film prop. Neutral plain background, soft lighting, '
            'whole object visible, readable shape/material/colors and distinguishing marks. No person, text overlay, '
            'unrelated objects or collage. Follow the authored object identity exactly. PROP ID: '+prop['id']+
            '\nAUTHORED DESCRIPTION: '+prop['description'])
    return {'prompt':prompt,'negative_prompt':'unrelated objects, changed design, cropped object, collage, watermark',
            'aspect_ratio':'1:1','reference_asset_keys':[],'depends_on_asset_keys':[],
            'required_locked_asset_keys':[],'candidate_count':1,'generation_engine':'MUSE',
            'review_required':True,'initial_state':'WAITING_IMAGE','ufs_prop':dict(prop),
            'ufs_prop_version':VERSION,'owner_sha256':owner['sha256']}


def read_slot(store,pid,owner,prop,*,create=False):
    from . import native
    if not enabled(owner):raise RouteError('UFS_PROP_MASTER_OWNER')
    sid=slot_id(pid,prop['id']);s=native.get_slot(store,pid,sid);spec=spec_for(owner,prop)
    if s is None and create:
        with store.transaction():
            store.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',
                (sid,pid,owner['request_id'],'UFS_PROP_'+sid[len('SLOT_UFSP_'):], 'prop',prop['id'],ROLE,json.dumps(spec,ensure_ascii=False),''))
        s=native.get_slot(store,pid,sid)
    if (not s or s['request_id']!=owner['request_id'] or s['owner_type']!='prop' or s['owner_id']!=prop['id']
        or s['asset_key']!='UFS_PROP_'+sid[len('SLOT_UFSP_'):]
        or s['role']!=ROLE or json.loads(s['spec'])!=spec):
        raise RouteError('UFS_PROP_MASTER_ID_OR_DESCRIPTION_CHANGED_NO_RESEND')
    return s


def context(slot,asset):
    spec=json.loads(slot['spec']);prop=spec['ufs_prop']
    return {'project_id':slot['project_id'],'slot_id':slot['slot_id'],'candidate_sha256':asset['sha256'],
            'role':ROLE,'name':prop['id'],'description':prop['description'],'prompt':spec['prompt'],
            'negative_prompt':spec['negative_prompt'],'parent_asset_ids':{}}


def assert_review(store,pid,slot,asset):
    from .cp07_ufs_auto_master import VERSION as REVIEW_VERSION,validate_report,attachment_digest
    from .cp07_studio_candidate import read_owner
    owner=read_owner(store.path.parent,pid)
    spec=json.loads(slot['spec']);current=read_slot(store,pid,owner,spec['ufs_prop'])
    if current!=slot or asset['owner_type']!='prop' or asset['owner_id']!=slot['owner_id']:
        raise RouteError('UFS_PROP_MASTER_ASSET_SCOPE')
    attempt=store.one('SELECT * FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,slot['slot_id'],asset['asset_id']))
    if not attempt or json.loads(attempt['inputs'])!={}:raise RouteError('UFS_PROP_MASTER_ATTEMPT_REQUIRED')
    root=Path(store.path.parent).resolve()/'hf16'/require_id(pid)/'ufs_master_review'/require_id(slot['slot_id'])/require_id(asset['asset_id'])
    p=root/'review.json'
    if p.resolve()!=p or p.is_symlink() or not p.is_file():raise RouteError('UFS_PROP_MASTER_REVIEW_REQUIRED')
    rec=link.load(p);identity=digest({'schema':REVIEW_VERSION,'context':context(slot,asset)})
    if (not isinstance(rec,dict) or rec.get('schema')!=REVIEW_VERSION or rec.get('identity')!=identity
        or rec.get('human_approved') is not False
        or rec.get('attachment_sha256')!=attachment_digest(asset['local_path'],root,{})
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec.get('sha256')
        or validate_report(rec.get('report'),asset['sha256'])['decision']!='USE'):
        raise RouteError('UFS_PROP_MASTER_REVIEW_CHANGED')
    return rec


def append_refs(base,additional):
    out=list(base);ids={a['asset_id'] for a in out}
    for a in additional:
        if a['asset_id'] not in ids:out.append(a);ids.add(a['asset_id'])
    if len(out)>MAX_REFS:raise RouteError('UFS_PROP_MASTER_REFERENCE_LIMIT')
    return out


def resolve_refs(store,pid,owner,ctx,obj):
    from . import native
    rows=[]
    for prop in prop_rows(ctx,obj):
        s=read_slot(store,pid,owner,prop)
        a=native.resolve(store,pid,s['slot_id'])
        rows.append((s['slot_id'],a))
    return rows


def prompt_binding(rows):
    if not rows:return ''
    return '\nLOCKED PROP IMAGE REFERENCES (identity only, do not force visibility): '+json.dumps(
        [{'prop_id':a['owner_id'],'asset_id':a['asset_id'],'sha256':a['sha256']} for _,a in rows],ensure_ascii=False)+'. Follow planned object visibility and state; preserve original actor and location references.'


def ensure_for_shot(engine,ctx,obj,base):
    """One existing R8 action per scheduler pass. None = work performed; caller
    must not submit the dependent frame/video until all prop slots are locked.
    """
    from . import native,hf16_autonomous as autonomous_engine
    from .cp07_studio_candidate import read_owner
    from .cp07_ufs_auto_master import review_candidate
    from .hf15_auto import MuseTransport
    owner=read_owner(engine.home,engine.pid);props=prop_rows(ctx,obj)
    if not enabled(owner):return []
    if len(base)+len(props)>MAX_REFS:raise RouteError('UFS_PROP_MASTER_REFERENCE_LIMIT')
    if not engine.store.gates(engine.store.scene(engine.pid,ctx['scene_id']))['A']:
        raise RouteError('UFS_PROP_MASTER_GATE_A_REQUIRED')
    for prop in props:
        s=read_slot(engine.store,engine.pid,owner,prop,create=True);sid=s['slot_id']
        if s['selected_asset_id']:
            native.resolve(engine.store,engine.pid,sid);continue
        if engine.pending(sid):
            engine.resource_wait=True;raise autonomous_engine.Deferred('Chờ ảnh Master đạo cụ '+prop['id'])
        if engine.check_stop():raise RouteError('UFS_PROP_MASTER_SAFE_STOP')
        candidates=engine.candidates(s)
        if candidates:
            muse=MuseTransport(engine.client,scope=engine.pid+'/UFS_PROP_MASTER_REVIEW',stop=engine.stop,
                               notify=lambda x:engine.activity('MASTER_QC',sid,detail=x))
            for asset in candidates:
                result=review_candidate(engine.store,engine.pid,s,asset,muse,engine.stop)
                if result['decision']=='USE':native.select_candidate(engine.store,engine.pid,sid,asset['asset_id']);return None
                if result['decision']=='UNCERTAIN':raise RouteError('UFS_PROP_MASTER_REVIEW_REQUIRED:'+prop['id'])
        ok,why=engine.can_submit(sid)
        if not ok:raise autonomous_engine.Deferred(why)
        spec=json.loads(s['spec']);engine.submit(sid,'image',spec['prompt']+'\nAvoid: '+spec['negative_prompt'],[],spec['aspect_ratio'],inputs={})
        return None
    return resolve_refs(engine.store,engine.pid,owner,ctx,obj)
