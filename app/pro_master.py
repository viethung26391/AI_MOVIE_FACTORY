"""Project-wide supplemental visual sheets anchored to a human-approved Master.
No new ZIP schema or DB table. Slots are local, immutable, and not sent back as master IDs.
"""
import hashlib,json,sqlite3,os,tempfile
from pathlib import Path
from . import native
from .media import file_sha256

ROLES={
 'character':('pro_character_turnaround','pro_character_expression'),
 'environment':('pro_environment_views','pro_environment_layout'),
}
LABELS={'pro_character_turnaround':'Bảng nhân vật nhiều góc','pro_character_expression':'Bảng biểu cảm','pro_environment_views':'Bảng bối cảnh nhiều góc','pro_environment_layout':'Sơ đồ không gian'}
PROMPTS={
 'pro_character_turnaround':'Create a professional model turnaround reference sheet of EXACTLY the same character in the input image. Five separate evenly spaced full-body views: front, left profile, right profile, rear, and three-quarter. Same face, hairstyle, silhouette, proportions, outfit, materials and palette. Neutral pose and lighting, plain background, no extra characters, no labels. All five views clearly visible and not cropped. This is a reference sheet, not a video frame.',
 'pro_character_expression':'Create a reference sheet with six distinct close-up facial expressions of EXACTLY the character in the input: neutral, happy, sad, angry, afraid, surprised. Keep identity, proportions, hair, costume, palette and style unchanged. Consistent lighting, no text, clean separated views. This is a reference sheet, not a video frame.',
 'pro_environment_views':'Create four separate coherent reference panels of EXACTLY the same location shown in the input image: establishing view, reverse view, left oblique, right oblique. Keep fixed architecture, landmarks, doors, windows, props, colors, scale and time of day. Infer only unseen surfaces consistently; do not invent new entrances or change layout. No characters, no text. This is a reference sheet, not a video frame.',
 'pro_environment_layout':'Create one readable overhead or elevated isometric spatial reference of the EXACT location shown in the input. Preserve buildings, doors, windows, paths, furniture and fixed landmarks, relative sizes and orientations. Infer unseen geometry conservatively. Same style, clean image, no text or characters. This is a layout reference, not a video frame.'}

def is_sheet(s):return s['role'] in LABELS

def scoped_sheets(store,pid,slots):
    owners={(s['owner_type'],s['owner_id']) for s in slots if s['role']=='master' and s['owner_type'] in ROLES}
    return [s for s in native.rows(store,pid) if is_sheet(s) and (s['owner_type'],s['owner_id']) in owners]

def ensure(store,pid,slots):
    """Create logical jobs only. No HTTP. Parent is one existing Master slot.
    Never change selected slots, request revision or already generated media.
    """
    allrows=native.rows(store,pid);groups={}
    for s in slots:
        if s['role']=='master' and s['owner_type'] in ROLES:groups.setdefault((s['owner_type'],s['owner_id']),[]).append(s)
    existing={(s['owner_type'],s['owner_id'],s['role']) for s in allrows}
    new=[]
    for (typ,oid),group in groups.items():
        # Prefer a locked Master, otherwise oldest existing slot. Asset reuse keeps it canonical.
        parents=[s for s in allrows if s['owner_type']==typ and s['owner_id']==oid and s['role']=='master']
        anchor=next((s for s in parents if s['selected_asset_id']),parents[0])
        for role in ROLES[typ]:
            if (typ,oid,role) in existing:continue
            tag=hashlib.sha256((pid+'|'+typ+'|'+oid+'|'+role).encode()).hexdigest()[:24].upper();sid='PRO_'+tag
            supplied=next((json.loads(x['spec']).get('professional_master_prompts',{}).get(role) for x in parents if json.loads(x['spec']).get('professional_master_prompts',{}).get(role)),None)
            spec={'prompt':supplied['prompt'] if supplied else PROMPTS[role],'negative_prompt':supplied.get('negative_prompt','') if supplied else 'identity drift, missing views, duplicated panels, altered layout, cropped subject','aspect_ratio':supplied.get('aspect_ratio','16:9') if supplied else '16:9','prompt_source':'GPT' if supplied else 'LEGACY_TEMPLATE','reference_asset_keys':[anchor['slot_id']],'depends_on_asset_keys':[anchor['slot_id']],'required_locked_asset_keys':[anchor['slot_id']],'candidate_count':1,'generation_engine':'MUSE','review_required':True,'initial_state':'WAITING_IMAGE'}
            new.append((sid,pid,anchor['request_id'],sid,typ,oid,role,json.dumps(spec,ensure_ascii=False),''))
    if new:
        backup=store.path.parent/'backups'/'before_professional_master'/(pid+'.sqlite3')
        if not backup.is_file():
            backup.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=backup.parent,suffix='.sqlite3');os.close(fd)
            try:
                target=sqlite3.connect(tmp)
                try:store.db.backup(target)
                finally:target.close()
                os.replace(tmp,backup)
            finally:Path(tmp).unlink(missing_ok=True)
        with store.transaction():
            store.db.executemany('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',new)
            store._event(pid,'R8_PRO_MASTER_SLOTS',str(len(new)))
    return bool(new)

def candidates(store,pid,s):
    rows=store.many('SELECT DISTINCT l.* FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.project_id=? AND n.slot_id=? AND l.role=? ORDER BY l.created_at DESC,l.rowid DESC',(pid,s['slot_id'],s['role']))
    if json.loads(s['spec']).get('prompt_source')!='GPT':return rows
    try:parent,anchor=draft_anchor(store,pid,s)
    except (ValueError,RuntimeError,OSError,KeyError):return []
    valid=[]
    for a in rows:
        attempt=store.one('SELECT inputs FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,s['slot_id'],a['asset_id']))
        if attempt and json.loads(attempt['inputs']).get(parent['slot_id'])==anchor['asset_id'] and Path(a['local_path']).is_file():valid.append(a)
    return valid

def approve(store,pid,sid,aid):
    s=native.get_slot(store,pid,sid)
    if not s or not is_sheet(s) or not any(a['asset_id']==aid for a in candidates(store,pid,s)):raise ValueError('Ảnh không thuộc đúng bảng tham chiếu')
    native.select_candidate(store,pid,sid,aid)

def references(store,pid,slot,spec,refs):
    """Add at most one appropriate approved sheet per referenced owner. Preserve declared order.
    Persist exact supplemental slot IDs and asset IDs in native_attempts.inputs via caller.
    Do not add a multi-panel sheet to video or use it as the first keyframe.
    """
    keys=list(spec['reference_asset_keys']);extra={}
    if slot['owner_type'] not in ('storyboard','keyframe'):return keys,extra
    from .cp07_studio_candidate import owner_path
    if owner_path(store.path.parent,pid).is_file():
        from .canvas_direct import Plan
        from .cp07_master_reference_plan import decision
        plan=Plan(store,pid)
        scene_id=slot['owner_id'] if slot['owner_type']=='storyboard' else store.shot(pid,slot['owner_id'])['scene_id']
        scene=store.scene(pid,scene_id)
        authored=decision(store,pid,plan,scene) if scene else None
        if authored is not None:
            for row in authored['sheets']:
                sid=row['sheet_id']
                if slot['slot_id'] not in row['image_slots'] or sid in keys:continue
                aa=native.resolve(store,pid,sid)
                if aa['asset_id'] in [refs[x]['asset_id'] for x in keys if x in refs] or aa['asset_id'] in [x['asset_id'] for x in extra.values()]:continue
                if len(keys)>=10:raise ValueError('AI Master reference plan exceeds 10 image references')
                keys.append(sid);extra[sid]=aa
            return keys,extra
    text=spec.get('prompt','').lower()
    close=any(w in text for w in ('close-up','close up','closeup','expression','reaction','extreme close'))
    layout=any(w in text for w in ('overhead','top-down','bird\'s-eye','floor plan','isometric'))
    for k in list(keys):
        if len(keys)>=10:break
        a=refs[k];typ=a['owner_type'];oid=a['owner_id']
        if typ not in ROLES:continue
        role=ROLES[typ][int(close if typ=='character' else layout)]
        s=next((x for x in native.rows(store,pid) if x['owner_type']==typ and x['owner_id']==oid and x['role']==role and x['selected_asset_id']),None)
        if s and s['slot_id'] not in keys:
            aa=native.resolve(store,pid,s['slot_id'])
            if aa['asset_id'] not in [refs[x]['asset_id'] for x in keys if x in refs] and aa['asset_id'] not in [x['asset_id'] for x in extra.values()]:keys.append(s['slot_id']);extra[s['slot_id']]=aa
    return keys,extra

def inventory(store,pid):
    out=[]
    for s in native.rows(store,pid):
        if not is_sheet(s):continue
        a=None
        if s['selected_asset_id']:
            try:a=native.resolve(store,pid,s['slot_id'])
            except Exception:pass
        out.append({'owner_type':s['owner_type'],'owner_id':s['owner_id'],'role':s['role'],'asset_id':a['asset_id'] if a else '', 'sha256':a['sha256'] if a else '', 'ready':bool(a)})
    return out


def draft_anchor(store,pid,s):
    """Find a concrete version of the same owner. Drafts only feed review-only sheets."""
    deps=json.loads(s['spec'])['depends_on_asset_keys']
    if len(deps)!=1:raise ValueError('Bảng Master phải có đúng một ảnh neo')
    parent=native.get_slot(store,pid,deps[0])
    if not parent or parent['role']!='master' or (parent['owner_type'],parent['owner_id'])!=(s['owner_type'],s['owner_id']):raise ValueError('Sai owner ảnh neo')
    if parent['selected_asset_id']:return parent,native.resolve(store,pid,parent['slot_id'])
    a=store.one("SELECT l.* FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id JOIN muse_jobs j ON j.id=n.job_id WHERE n.project_id=? AND n.slot_id=? AND LOWER(j.status)='downloaded' ORDER BY j.created_at DESC,j.rowid DESC LIMIT 1",(pid,parent['slot_id']))
    if not a or a['owner_type']!=parent['owner_type'] or a['owner_id']!=parent['owner_id'] or not Path(a['local_path']).is_file() or file_sha256(a['local_path'])!=a['sha256']:raise ValueError('Chờ ảnh neo nháp hợp lệ')
    return parent,a

def prepare_draft(store,pid,s):
    if not is_sheet(s) or s['selected_asset_id']:raise ValueError('Chỉ dùng ảnh nháp cho bảng Master chưa duyệt')
    from .asset_reuse import active
    if active(store,pid,s['slot_id']):raise ValueError('Bảng còn job chưa giải quyết')
    spec=json.loads(s['spec']);parent,a=draft_anchor(store,pid,s)
    if active(store,pid,parent['slot_id']):raise ValueError('Ảnh gốc đang tạo lại')
    for sc in store.scenes(pid):
        if (s['owner_type']=='character' and s['owner_id'] in json.loads(sc['character_ids'])) or (s['owner_type']=='environment' and s['owner_id']==sc['environment_id']):
            if not store.gates(sc)['A']:raise ValueError('Kịch bản chưa đạt Gate A')
    return s,spec,{parent['slot_id']:a}

def all_ready(store,pid):
    from .canvas_direct import Plan
    _,_,slots=Plan(store,pid).scope('')
    masters=[s for s in slots if s['role']=='master' and s['owner_type'] in ROLES]
    if not masters:return False
    sheets=scoped_sheets(store,pid,slots)
    expected={(s['owner_type'],s['owner_id'],r) for s in masters for r in ROLES[s['owner_type']]}
    if expected!={(s['owner_type'],s['owner_id'],s['role']) for s in sheets}:return False
    from .cp07_master_reference_plan import scope_sheets
    plan=Plan(store,pid);sheets=scope_sheets(store,pid,plan,plan.scenes,sheets)
    try:
        for s in masters+sheets:native.resolve(store,pid,s['slot_id'])
        return True
    except (ValueError,RuntimeError,OSError,KeyError):return False

def needs_sheets(store,pid):
    from .canvas_direct import Plan
    _,_,slots=Plan(store,pid).scope('')
    for s in scoped_sheets(store,pid,slots):
        if s['selected_asset_id']:continue
        try:draft_anchor(store,pid,s)
        except (ValueError,RuntimeError,OSError,KeyError):continue
        if not candidates(store,pid,s):return True
    return False

def gpt_ready(store,pid):
    from .canvas_direct import Plan
    _,_,slots=Plan(store,pid).scope('')
    masters=[s for s in slots if s['role']=='master' and s['owner_type'] in ROLES]
    allrows=native.rows(store,pid)
    for s in masters:
        peers=[x for x in allrows if x['owner_type']==s['owner_type'] and x['owner_id']==s['owner_id']]
        for role in ROLES[s['owner_type']]:
            if any(x['role']==role and x['selected_asset_id'] for x in peers):continue
            if any(x['role']==role and json.loads(x['spec']).get('prompt_source')!='GPT' for x in peers):return False
            if not any(x['role']=='master' and json.loads(x['spec']).get('professional_master_prompts',{}).get(role) for x in peers):return False
    return bool(masters)
