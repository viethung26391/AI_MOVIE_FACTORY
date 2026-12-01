"""Scene-local AI-authored reference requirements. No approval or media retry.
Only verified completed UnifiedTextRouter receipts may make supplemental sheets
optional. Native dependencies and root Masters stay mandatory. No refusal or
availability status is supplied to the planning AI.
"""
import json
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter,RouteError,digest,plan_route

TASK='MASTER_REFERENCE_PLAN'
VERSION='CP07_MASTER_REFERENCE_PLAN_V1'
INSTRUCTION="""Act as the film's reference supervisor. Plan supplemental Master sheets
needed for the storyboard/keyframes of this exact approved scene. Choose for
artistic continuity, not availability or convenience. The root Masters and
all explicit native dependencies are mandatory. A supplemental sheet may be
optional only if it has no necessary reference function in this scene. Preserve
all story, dialogue, duration, identities and prompts. Do not claim image QC.
For every supplied sheet return one row with sheet_id, required (boolean),
image_slots (array of storyboard/keyframe slot IDs that need it as an additional
reference), reason (specific scene/shot explanation). Protected sheets must be
required. Optional sheets must have an empty image_slots list. Return exactly
schema, input_sha256, scene_id, sheets. Echo the schema and input hash. JSON only."""

def scene_context(store,pid,plan,scene):
    from . import pro_master,asset_reuse
    from .cp07_studio_candidate import owner_path,read_owner
    if not owner_path(store.path.parent,pid).is_file():return None
    owner=read_owner(store.path.parent,pid)
    if not owner.get('studio_intelligence',False):return None
    _,shots,slots=plan.scope(scene['episode_id'],scene['id'])
    roots=[s for s in slots if asset_reuse.is_master(s)]
    sheets=pro_master.scoped_sheets(store,pid,slots)
    expected={(s['owner_type'],s['owner_id'],role) for s in roots for role in pro_master.ROLES.get(s['owner_type'],())}
    if not expected or expected!={(s['owner_type'],s['owner_id'],s['role']) for s in sheets}:return None
    fields=('prompt','negative_prompt','reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys','aspect_ratio')
    def spec(s):
        raw=json.loads(s['spec'])
        return {k:raw[k] for k in fields if k in raw}
    def slot(s):return dict(slot_id=s['slot_id'],owner_type=s['owner_type'],owner_id=s['owner_id'],role=s['role'],spec=spec(s))
    protected=set()
    for s in slots:
        for k in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys'):protected.update(spec(s).get(k,[]))
    shot_rows=[]
    for sh in shots:
        d=json.loads(sh.get('production_json') or '{}')
        for k in ('native_reference_slots','native_required_slots'):protected.update(d.get(k,[]))
        shot_rows.append({**{k:sh[k] for k in ('id','prompt','duration_sec','character_ids','environment_id')},
                          'direction':{k:d[k] for k in ('camera','action','lighting','continuity_in','continuity_out','native_reference_slots','native_required_slots') if k in d}})
    images=[slot(s) for s in slots if s['owner_type'] in ('storyboard','keyframe')]
    if not images:return None
    # No selected asset IDs, QC, runtime state, paths or status in the input.
    ctx={'schema':VERSION,'project_id':pid,'scene_id':scene['id'],'scene_script':scene['script'],
         'scene_title':scene['title'],'shots':shot_rows,'root_masters':sorted([slot(s) for s in roots],key=lambda s:s['slot_id']),
         'sheets':sorted([slot(s) for s in sheets],key=lambda s:s['slot_id']),
         'image_slots':sorted(images,key=lambda s:s['slot_id']),
         'protected_sheet_ids':sorted(protected&{s['slot_id'] for s in sheets}),'owner_sha256':owner['sha256']}
    from .film_skill_recipe import production_reference
    reference=production_reference(owner,TASK)
    if reference is not None:ctx['ufs_recipe_reference']=reference
    ctx['input_sha256']=digest(ctx)
    return ctx

def validate(ctx,result):
    if not isinstance(result,dict) or set(result)!= {'schema','input_sha256','scene_id','sheets'}:raise RouteError('MASTER_REF_PLAN_SCHEMA')
    if any(result[k]!=ctx[k] for k in ('schema','input_sha256','scene_id')):raise RouteError('MASTER_REF_PLAN_IDENTITY')
    ids={x['slot_id'] for x in ctx['sheets']};images={x['slot_id'] for x in ctx['image_slots']}
    protected=set(ctx['protected_sheet_ids']);rows=result['sheets']
    if not isinstance(rows,list) or len(rows)!=len(ids):raise RouteError('MASTER_REF_PLAN_COVERAGE')
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!= {'sheet_id','required','image_slots','reason'}:raise RouteError('MASTER_REF_PLAN_ROW')
        sid=row['sheet_id'];targets=row['image_slots'];reason=row['reason']
        if not isinstance(sid,str) or sid not in ids or sid in seen:raise RouteError('MASTER_REF_PLAN_SLOT')
        if type(row['required']) is not bool or not isinstance(targets,list) or any(not isinstance(t,str) or t not in images for t in targets) or len(set(targets))!=len(targets):raise RouteError('MASTER_REF_PLAN_TARGETS')
        if (sid in protected or targets) and not row['required']:raise RouteError('MASTER_REF_PLAN_EXPLICIT_DEPENDENCY')
        if row['required'] and sid not in protected and not targets:raise RouteError('MASTER_REF_PLAN_NO_TARGET')
        if not isinstance(reason,str) or not reason.strip() or len(reason)>1600:raise RouteError('MASTER_REF_PLAN_REASON')
        seen.add(sid)
    return result

def task_id(ctx):
    return 'MASTERREF_'+digest({'project':ctx['project_id'],'scene':ctx['scene_id'],'owner':ctx['owner_sha256']})[:40]

def read_completed(store,pid,ctx):
    from .cp07_studio_candidate import read_owner
    owner=read_owner(store.path.parent,pid);tid=task_id(ctx)
    root=store.path.parent/'hf16'/pid/'unified_text_v1'
    p=root/(tid+'.json');q=root/(tid+'.result.json')
    if not p.is_file() or not q.is_file():return None
    rec=link.load(p);result=link.load(q)
    policy=owner['policy'];expected=plan_route(policy['mode'],TASK,enabled_providers=policy['enabled_providers'],priority=policy['priority'])
    identity=digest({'project':pid,'task_id':tid,'task':TASK,'context':ctx,'instruction':INSTRUCTION})
    conn=owner['connections'].get(rec.get('provider'),{})
    if (rec.get('schema')!='CP07_UNIFIED_TEXT_V1' or rec.get('task_id')!=tid or rec.get('state')!='COMPLETED' or rec.get('identity')!=identity or rec.get('plan')!=expected or rec.get('provider') not in expected['order'] or rec.get('connection_id')!=conn.get('connection_id') or rec.get('model_id')!=conn.get('model_id') or rec.get('result_sha256')!=digest(result)):
        raise RouteError('MASTER_REF_PLAN_RECEIPT_MISMATCH')
    return validate(ctx,result)

def decision(store,pid,plan,scene):
    # Fail closed: invalid, missing or stale plans cannot waive any role.
    try:
        ctx=scene_context(store,pid,plan,scene)
        return read_completed(store,pid,ctx) if ctx else None
    except (ValueError,TypeError,KeyError,OSError):return None

def acquire(store,pid,plan,scene,runtime):
    ctx=scene_context(store,pid,plan,scene)
    if ctx is None:return 'LEGACY_REQUIRED'
    if read_completed(store,pid,ctx):return 'REUSED'
    downstream={x['slot_id'] for x in ctx['image_slots']}|{x['id'] for x in ctx['shots']}
    if any(j['shot_id'] in downstream for j in store.jobs(pid)) or any(s.get('media_path') for s in store.shots(pid,scene['id'])) or scene.get('storyboard_path') or any(s['slot_id'] in downstream and s['selected_asset_id'] for s in plan.slots):
        return 'LEGACY_MEDIA_ALREADY_STARTED'
    router=UnifiedTextRouter(store.path.parent,pid,runtime.endpoints)
    result=router.run(task_id(ctx),TASK,ctx,INSTRUCTION,**runtime.args())
    validate(ctx,result)
    if read_completed(store,pid,ctx) is None:raise RouteError('MASTER_REF_PLAN_RECEIPT_REQUIRED')
    return 'AI_PLAN_READY'

def required_sheets(store,pid,plan,scene,slots):
    from . import pro_master
    sheets=pro_master.scoped_sheets(store,pid,slots)
    d=decision(store,pid,plan,scene)
    if d is None:return sheets
    ids={x['sheet_id'] for x in d['sheets'] if x['required']}
    return [s for s in sheets if s['slot_id'] in ids]

def filter_slots(store,pid,plan,scene,slots):
    from . import pro_master
    d=decision(store,pid,plan,scene)
    if d is None:return slots
    optional={x['sheet_id'] for x in d['sheets'] if not x['required']}
    return [s for s in slots if not pro_master.is_sheet(s) or s['slot_id'] not in optional]

def scope_sheets(store,pid,plan,scenes,sheets):
    # Use union over affected scenes; if any scene lacks a plan its full
    # original requirements remain. Never delete slots, candidates or receipts.
    from .cp07_studio_candidate import owner_path
    if not owner_path(store.path.parent,pid).is_file():return sheets
    required=set();covered=set()
    from . import pro_master
    for sc in scenes:
        _,_,ss=plan.scope(sc['episode_id'],sc['id'])
        full=pro_master.scoped_sheets(store,pid,ss)
        covered.update(x['slot_id'] for x in full)
        required.update(x['slot_id'] for x in required_sheets(store,pid,plan,sc,ss))
    return [s for s in sheets if s['slot_id'] not in covered or s['slot_id'] in required]


def targeted_required_ids(result,slots,shot=None):
    """Narrow supplemental requirements only using a verified AI plan.
    Explicit dependencies and required rows without targets stay conservative.
    The full scene gate and full plan remain unchanged.
    """
    if result is None:return None
    image_ids={s['slot_id'] for s in slots if s['owner_type'] in ('storyboard','keyframe')}
    explicit=set()
    for s in slots:
        spec=json.loads(s['spec'])
        for k in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys'):
            explicit.update(spec.get(k,[]))
    if shot is not None:
        spec=json.loads(shot.get('production_json') or '{}')
        for k in ('native_reference_slots','native_required_slots'):explicit.update(spec.get(k,[]))
    return {r['sheet_id'] for r in result['sheets'] if r['sheet_id'] in explicit or
            (r['required'] and (not r['image_slots'] or image_ids.intersection(r['image_slots'])))}

def targeted_slots(store,pid,plan,scene,slots,shot=None):
    from . import pro_master
    ids=targeted_required_ids(decision(store,pid,plan,scene),slots,shot)
    if ids is None:return slots
    return [s for s in slots if not pro_master.is_sheet(s) or s['slot_id'] in ids]

def targeted_sheets(store,pid,plan,scene,slots,shot=None):
    # Resolve full list against exact receipt; absent/tampered receipt = full.
    full=required_sheets(store,pid,plan,scene,slots)
    ids=targeted_required_ids(decision(store,pid,plan,scene),slots,shot)
    return full if ids is None else [s for s in full if s['slot_id'] in ids]

def image_ready(store,pid,plan,scene,slot):
    """Independent image eligibility, not QC or approval. Never waive an
    explicit dependency or a required supplemental reference for this image.
    """
    from . import native,asset_reuse
    d=decision(store,pid,plan,scene)
    if d is None or not store.gates(scene)['A']:return False
    try:
        _,_,scope=plan.scope(scene['episode_id'],scene['id'])
        for root in scope:
            if asset_reuse.is_master(root):native.resolve(store,pid,root['slot_id'])
        spec=json.loads(slot['spec'])
        for sid in set(spec.get('reference_asset_keys',[])+spec.get('depends_on_asset_keys',[])+spec.get('required_locked_asset_keys',[])):
            native.resolve(store,pid,sid)
        ids=targeted_required_ids(d,[slot])
        for sid in ids:native.resolve(store,pid,sid)
        return True
    except (ValueError,RuntimeError,OSError,KeyError,TypeError):return False
