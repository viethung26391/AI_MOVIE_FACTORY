"""FIX01F scope selection and shot-level technical gate. No creative decisions.
Scene Gate B/C remain unchanged; a shot gate is not scene or artistic approval.
"""
import json
from . import native, asset_reuse, pro_master
from .media import file_sha256


def scope(plan, episode='', shot_ids=None):
    scenes, shots, slots = plan.scope(episode)
    if shot_ids is None:
        return scenes, shots, slots
    wanted=set(shot_ids)
    if not wanted or len(wanted)!=len(shot_ids) or not wanted <= {s['id'] for s in shots}:
        raise ValueError('Phạm vi Shot rỗng, trùng hoặc không thuộc dự án/tập')
    selected=[s for s in shots if s['id'] in wanted]
    scene_ids={s['scene_id'] for s in selected}; slot_ids=set()
    for sh in selected:
        sc=plan.scene_by[sh['scene_id']]
        slot_ids.update(s['slot_id'] for s in plan.scope(sc['episode_id'],sc['id'],sh['id'])[2])
    return [sc for sc in scenes if sc['id'] in scene_ids], selected, [s for s in plan.slots if s['slot_id'] in slot_ids]


def shot_slots(plan, sh, *, targeted=False):
    sc=plan.scene_by[sh['scene_id']]
    from .cp07_master_reference_plan import filter_slots,targeted_slots
    slots=filter_slots(plan.store,plan.pid,plan,sc,plan.scope(sc['episode_id'],sc['id'],sh['id'])[2])
    return targeted_slots(plan.store,plan.pid,plan,sc,slots,sh) if targeted else slots


def continuity_ready(store,pid,sh,ctx,errors,pending):
    """Only an explicit discontinuous cut removes the prior footage dependency."""
    c=ctx.get('continuity_contract',{}); mode=c.get('mode')
    prev=c.get('previous_shot_id')
    if not prev:
        return mode=='FIRST_SHOT'
    if mode=='DISCONTINUOUS':return True
    if mode=='CONTINUOUS' and not c.get('boundary'):return False
    p=store.shot(pid,prev)
    if not p or prev in errors or pending(prev):return False
    if p['status']=='QC_FAIL' and not p.get('qc_note','').startswith('R8 kỹ thuật tự động'):return False
    try:
        if not p['media_path'] or file_sha256(p['media_path'])!=p['media_hash']:return False
        if p['status']!='QC_PASS':
            from .media import probe_media
            if probe_media(p['media_path'])['duration_seconds']<=0:return False
        return True
    except (OSError,ValueError,RuntimeError):return False


def verify_shot_gate(store,pid,plan,sh,professional,*,targeted=False):
    sc=store.scene(pid,sh['scene_id'])
    if not store.gates(sc)['A']:raise ValueError('Chưa có Gate A')
    slots=shot_slots(plan,sh,targeted=targeted)
    if not slots:raise ValueError('Thiếu native slots')
    for s in slots:native.resolve(store,pid,s['slot_id'])
    if professional:
        owners={(s['owner_type'],s['owner_id']) for s in slots if asset_reuse.is_master(s)}
        from .cp07_master_reference_plan import required_sheets,targeted_sheets
        all_sheets=pro_master.scoped_sheets(store,pid,slots)
        have={(s['owner_type'],s['owner_id'],s['role']) for s in all_sheets}
        if any((t,o,r) not in have for t,o in owners for r in pro_master.ROLES[t]):raise ValueError('Thiếu bảng Master')
        required=targeted_sheets(store,pid,plan,sc,slots,sh) if targeted else required_sheets(store,pid,plan,sc,slots)
        for s in required:native.resolve(store,pid,s['slot_id'])
    refs=native.shot_assets(store,pid,sh)
    if not refs:raise ValueError('Thiếu native references')
    ids=[a['asset_id'] for a in refs]
    # Existing reference IDs may be a subset before scene Gate B is committed.
    # Validate every existing ID; never silently replace an inconsistent binding.
    for aid in json.loads(sh.get('reference_asset_ids') or '[]'):
        a=store.asset(pid,aid)
        if aid not in ids or not a:raise ValueError('Reference cũ không khớp native slots')
        native.verify_asset(store,pid,a,master=a['role']=='master' and a['owner_type'] in ('character','environment'))
    return refs


def history_states(home,pid):
    """Read-only display; never use history as approval for actual render."""
    from pathlib import Path
    from contextlib import closing
    import sqlite3
    p=Path(home)/'hf16'/'direction.sqlite3'
    if not p.is_file():return {}
    try:
        with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)) as db:
            return dict(db.execute('SELECT shot,state FROM attempts WHERE project=? ORDER BY created,attempt',(pid,)))
    except sqlite3.Error:return {}


def gate_assets(store,pid,plan,sh,professional,*,targeted=False):
    slots=shot_slots(plan,sh,targeted=targeted)
    if professional:
        from .cp07_master_reference_plan import required_sheets,targeted_sheets
        scene=store.scene(pid,sh['scene_id'])
        slots+=targeted_sheets(store,pid,plan,scene,slots,sh) if targeted else required_sheets(store,pid,plan,scene,slots)
    result=[]
    for s in sorted({s['slot_id']:s for s in slots}.values(),key=lambda x:x['slot_id']):
        a=native.resolve(store,pid,s['slot_id'])
        result.append({'slot_id':s['slot_id'],'asset_id':a['asset_id'],'sha256':a['sha256']})
    return result


def verify_video_evidence(store,pid,sh):
    """For new scoped video, recheck exact planned direction + refs before QC/assembly.
    Legacy videos lack this receipt: preserve existing workflow, do not fabricate one.
    """
    from .hf14_policy import read
    from .hf16_direction import context_for,approved
    from .hf16_rules import digest
    from .canvas_direct import Plan
    j=store.one("SELECT id FROM muse_jobs WHERE project_id=? AND shot_id=? AND kind='video' AND media_path=? AND LOWER(status)='downloaded' ORDER BY created_at DESC LIMIT 1",(pid,sh['id'],sh['media_path']))
    if not j:return
    rec=read(store.path.parent/'hf14'/pid/'job_evidence'/(j['id']+'.json'))
    gate=rec.get('shot_gate')
    marker=read(store.path.parent/'hf16'/pid/'muse_prompt_receipts'/(j['id']+'.json'))
    if not gate:
        if marker.get('shot_gate_required'):raise ValueError('Thiếu receipt kiểm định Shot; giữ video, không tự tạo lại')
        return
    ctx=context_for(store,pid,sh);obj,_=approved(store,pid,sh)
    # Old video receipts preserve their original whole-scene asset set.
    targeted=gate.get('reference_scope')=='AI_IMAGE_TARGETS_V1'
    if targeted and 'master_reference_plan_sha256' not in gate:raise ValueError('Targeted gate missing AI plan hash')
    refs=verify_shot_gate(store,pid,Plan(store,pid),sh,gate.get('professional',False),targeted=targeted)
    if 'master_reference_plan_sha256' in gate:
        from .cp07_master_reference_plan import decision
        d=decision(store,pid,Plan(store,pid),store.scene(pid,sh['scene_id']))
        if d is None or digest(d)!=gate['master_reference_plan_sha256']:raise ValueError('Master reference plan changed; keep video, no resend')
    from .cp07_studio_candidate import owner_path,read_owner
    from .cp07_ufs_prop_master import enabled,resolve_refs,append_refs
    home=store.path.parent;owner=read_owner(home,pid) if owner_path(home,pid).is_file() else {}
    if enabled(owner):
        props=resolve_refs(store,pid,owner,ctx,obj)
        if gate.get('prop_refs')!=[{'slot_id':sid,'asset_id':a['asset_id'],'sha256':a['sha256']} for sid,a in props]:
            raise ValueError('UFS prop reference receipt changed; keep video, no resend')
        refs=append_refs(refs,[a for _,a in props])
    elif 'prop_refs' in gate:raise ValueError('UFS prop owner missing; keep video, no resend')
    actual=[{'asset_id':a['asset_id'],'sha256':a['sha256']} for a in refs]
    if gate['shot_id']!=sh['id'] or gate['input_sha256']!=ctx['input_sha256'] or gate['direction_sha256']!=digest(obj) or gate['refs']!=actual or gate.get('assets')!=gate_assets(store,pid,Plan(store,pid),sh,gate.get('professional',False),targeted=targeted):
        raise ValueError('Video Shot có Direction/reference đã thay đổi; giữ file, cần đối soát, không tự gửi lại')
