"""R6 Muse Native schema 3.0. Logical slots never pretend to be real media."""
from __future__ import annotations
import json, uuid, zipfile, shutil, tempfile
from pathlib import Path
from .contracts import ContractError, validate_result, utcnow
from .production import package_zip, REQUIRED_DOCS, SAFE_ID, _file_hash
from .media import file_sha256

DOCS=REQUIRED_DOCS+('production/image_jobs.json','production/storyboard_plan.json')
KINDS={'character':'characters','environment':'environments','storyboard':'scenes','keyframe':'shots'}
MODES=['FULL_MOVIE','TV_SERIES','SHORT_FILM','ANIMATED_REELS','VERTICAL_MINI_SERIES','TRAILER','MOVIE_TO_REELS','ANIMATION','FACEBOOK_REELS','SHORTS_TIKTOK','AFFILIATE','UGC','PRODUCT_AD','PRODUCT_DEMO','DOCUMENTARY','EDUCATION','MUSIC_VIDEO']

def require(ok,msg):
    if not ok: raise ContractError(msg)

def install(store):
    store.db.execute('''CREATE TABLE IF NOT EXISTS native_slots(
        slot_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, request_id TEXT NOT NULL,
        asset_key TEXT NOT NULL, owner_type TEXT NOT NULL, owner_id TEXT NOT NULL,
        role TEXT NOT NULL, spec TEXT NOT NULL, selected_asset_id TEXT NOT NULL DEFAULT '',
        UNIQUE(project_id,request_id,asset_key))''')
    store.db.execute('''CREATE TABLE IF NOT EXISTS native_attempts(
        job_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, slot_id TEXT NOT NULL,
        inputs TEXT NOT NULL, asset_id TEXT NOT NULL DEFAULT '')''')
    store.db.commit()

def rows(store,pid):
    return store.many('SELECT * FROM native_slots WHERE project_id=? ORDER BY rowid',(pid,))

def get_slot(store,pid,sid):
    return store.one('SELECT * FROM native_slots WHERE project_id=? AND slot_id=?',(pid,sid))

def validate(plan, members, jobs_doc, board):
    validate_result(plan)
    from .cinema_policy import validate_sheets
    validate_sheets(plan)
    require(plan.get('schema_version')=='3.0' and plan.get('task_type')=='PRODUCTION_PACKAGE','Sai schema/task V6')
    require(plan.get('production_readiness')=='READY_FOR_IMPORT' and plan.get('missing_requirements')==[], 'Gói chưa đủ điều kiện import')
    require(plan.get('assets')==[], 'R6 nhận ảnh cũ qua inventory local, không nhận file ảnh mới trong gói V6')
    require(all(x in members for x in DOCS),'Thiếu tài liệu V6')
    for f in DOCS: require(members[f][0]>=8,'Tài liệu rỗng: '+f)
    require(plan.get('scenes') and plan.get('shots'),'Thiếu Scene/Shot')
    entity={k:{x['key']:x for x in plan.get(v,[])} for k,v in KINDS.items()}
    require(len(set().union(*(set(x) for x in entity.values())))==sum(map(len,entity.values())),'Key entity phải duy nhất toàn gói')
    require(isinstance(plan.get('asset_slots'),list) and 0<len(plan['asset_slots'])<=1800,'Sai asset_slots')
    slots={}
    for s in plan['asset_slots']:
        k=s.get('asset_key'); typ=s.get('owner_type'); owner=s.get('owner_key')
        require(isinstance(k,str) and SAFE_ID.fullmatch(k) and k not in slots,'Slot key sai/trùng')
        require(typ in entity and owner in entity[typ],'Owner slot không tồn tại')
        require(s.get('source') in ('MUSE_JOB','EXISTING_LOCKED') and isinstance(s.get('role'),str) and s['role'],'Sai source/role slot')
        require(not s['role'].startswith('pro_'),'Role pro_* dành riêng cho Studio; không khai báo trong ZIP')
        require(not any(x in s for x in ('path','sha256','approved','status')),'Slot logic không chứa path/hash/approval')
        if s['source']=='EXISTING_LOCKED':
            require(typ in ('character','environment') and s.get('existing_asset_id') and s.get('existing_sha256'),'Thiếu inventory local')
            require(entity[typ][owner].get('existing_id'),'Ảnh cũ cần existing_id')
        slots[k]=s
    jobs={}; jobkeys=set()
    require(isinstance(jobs_doc,dict) and isinstance(jobs_doc.get('jobs'),list),'Thiếu image jobs')
    for j in jobs_doc['jobs']:
        k=j.get('output_asset_key'); jk=j.get('job_key'); s=slots.get(k)
        require(s and s['source']=='MUSE_JOB' and k not in jobs and isinstance(jk,str) and SAFE_ID.fullmatch(jk) and jk not in jobkeys,'Job/slot sai hoặc trùng')
        require(all(j.get(f)==s[f] for f in ('owner_type','owner_key','role')),'Job sai owner/role')
        require(j.get('generation_engine')=='MUSE' and j.get('initial_state')=='WAITING_IMAGE' and j.get('review_required') is True,'Job phải Muse, chờ tạo và duyệt')
        require(type(j.get('candidate_count')) is int and j['candidate_count']==1,'R6 preview: 1 candidate mỗi job; tạo thêm thủ công sau')
        require(j.get('aspect_ratio') in ('16:9','9:16','1:1'),'Tỷ lệ ảnh chưa hỗ trợ')
        require(isinstance(j.get('prompt'),str) and 0<len(j['prompt'].strip())<=5000,'Prompt ảnh thiếu/quá dài')
        require(isinstance(j.get('negative_prompt',''),str) and len(j.get('negative_prompt',''))<=1000,'Negative prompt sai')
        for f in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys'):
            a=j.get(f); require(isinstance(a,list) and all(isinstance(x,str) and x in slots and x!=k for x in a) and len(set(a))==len(a),'Dependency/ref sai: '+str(k))
        require(len(j['reference_asset_keys'])<=10 and set(j['reference_asset_keys']+j['required_locked_asset_keys'])<=set(j['depends_on_asset_keys']),'Dependency thiếu hoặc >10 refs')
        jobs[k]=j; jobkeys.add(jk)
    require(set(jobs)=={k for k,s in slots.items() if s['source']=='MUSE_JOB'},'Mỗi slot cần đúng một producer')
    done=set(slots)-set(jobs)
    while len(done)<len(slots):
        ready={k for k,j in jobs.items() if k not in done and set(j['depends_on_asset_keys'])<=done}
        require(ready,'Chu trình image jobs'); done|=ready
    def own(k,t,o): return k in slots and slots[k]['owner_type']==t and slots[k]['owner_key']==o
    def masters(item):
        a=[entity['character'][c]['master_asset_key'] for c in item.get('character_keys',[])]
        if item.get('environment_key'): a.append(entity['environment'][item['environment_key']]['master_asset_key'])
        return set(a)
    for typ in ('character','environment'):
        for k,e in entity[typ].items():
            m=e.get('master_asset_key'); require(own(m,typ,k) and slots[m]['role']=='master','Thiếu Master đúng owner')
            for sk,s in slots.items():
                if s['owner_type']==typ and s['owner_key']==k and sk!=m and sk in jobs:
                    require(m in jobs[sk]['reference_asset_keys'] and m in jobs[sk]['required_locked_asset_keys'],'Ảnh phụ thiếu Master đã khóa')
    dialogue={}; seen_dialogue=set()
    for k,s in entity['storyboard'].items():
        require(set(s.get('character_keys',[]))<=set(entity['character']) and (not s.get('environment_key') or s['environment_key'] in entity['environment']),'Scene sai subject')
        b=s.get('storyboard_asset_key'); require(own(b,'storyboard',k),'Scene thiếu storyboard')
        require(b in jobs and masters(s)<=set(jobs[b]['reference_asset_keys']) and masters(s)<=set(jobs[b]['required_locked_asset_keys']),'Storyboard thiếu Master')
        for d in s.get('dialogues',[]):
            did=d.get('dialogue_id'); require(isinstance(did,str) and SAFE_ID.fullmatch(did) and did not in dialogue and d['speaker_key'] in s.get('character_keys',[]),'Dialogue ID/speaker sai')
            dialogue[did]=(k,d['speaker_key'])
    for k,s in entity['keyframe'].items():
        sc=entity['storyboard'].get(s['scene_key']); require(sc is not None,'Shot sai Scene')
        require(set(s.get('character_keys',[]))<=set(sc.get('character_keys',[])) and s.get('environment_key','')==sc.get('environment_key',''),'Shot sai subject/location')
        require(s.get('estimated_seconds') in (5,6,8,10),'Adapter hiện hỗ trợ 5/6/8/10 giây')
        require(len(s['prompt'])<=5000,'Prompt video quá dài')
        for f in ('camera','action','lighting','audio','continuity_in','continuity_out'):
            require(s.get(f) not in (None,'',[],{}),'Shot thiếu '+f)
        require(isinstance(s['audio'],dict),'audio phải object')
        for did in s['audio'].get('dialogue_ids',[]):
            require(did in dialogue and dialogue[did][0]==s['scene_key'] and dialogue[did][1] in s.get('character_keys',[]) and did not in seen_dialogue,'Dialogue không đúng Shot hoặc trùng'); seen_dialogue.add(did)
        first=s.get('first_keyframe_asset_key'); require(own(first,'keyframe',k) and first in jobs,'Shot thiếu first keyframe')
        for frame in [first]+([s['last_keyframe_asset_key']] if s.get('last_keyframe_asset_key') else []):
            require(own(frame,'keyframe',k) and frame in jobs and masters(s)<=set(jobs[frame]['reference_asset_keys']) and masters(s)<=set(jobs[frame]['required_locked_asset_keys']),'Keyframe thiếu Master')
        ref=s.get('reference_asset_keys'); require(isinstance(ref,list) and 1<=len(ref)<=10 and ref[0]==first and len(set(ref))==len(ref) and masters(s)<=set(ref),'Refs video phải first frame trước, đủ Master')
        for a in ref:
            require(a in slots,'Ref không tồn tại'); r=slots[a]; t=r['owner_type']; o=r['owner_key']
            require((t=='character' and o in s.get('character_keys',[])) or (t=='environment' and o==s.get('environment_key')) or (t=='keyframe' and a==first),'Ref video sai owner hoặc dùng storyboard/last frame không hỗ trợ')
    require(set(dialogue)==seen_dialogue,'Có thoại chưa map Shot')
    require(isinstance(board,dict) and isinstance(board.get('scenes'),list),'Thiếu storyboard plan')
    require([x.get('scene_key') for x in board['scenes']]==list(entity['storyboard']),'Storyboard plan sai thứ tự Scene')
    for b in board['scenes']:
        require(b.get('storyboard_asset_key')==entity['storyboard'][b['scene_key']]['storyboard_asset_key'],'Storyboard slot mismatch')
        require([x.get('shot_key') for x in b.get('panels',[])]==[x['key'] for x in plan['shots'] if x['scene_key']==b['scene_key']],'Panel thiếu hoặc sai thứ tự')
    return plan

def export_request(store,pid,path,user_note='',workflow='V6',skill_v8=False,*,request_id=None,smart_duration=False,recipe_plan=None,recipe_policy=None):
    from .cp07_studio_candidate import assert_ufs_export
    assert_ufs_export(store.path.parent,pid,request_id,recipe_plan,recipe_policy)
    from .bridge import request_payload
    from .asset_reuse import sync,request_master_inventory,inventory as reuse_inventory
    sync(store,pid)
    task,context=request_payload(store,pid,'PRODUCTION_PACKAGE',user_note=user_note,request_id=request_id)
    task['requirements'].update(package_schema_version='3.0',production_package_must_include_real_images=False,production_modes=MODES)
    task['operation']='CONTINUE_EPISODE' if context['scenes'] else 'CREATE_PROJECT'
    task['operation_note']='Chỉ tạo Scene/Shot mới; không ghi đè. Nếu đã có Scene thì làm phần kế tiếp chưa có; nếu yêu cầu sửa, trả cảnh báo giới hạn preview.'
    files={'task.json':task}
    if recipe_plan is not None:
        require(workflow=='V7' and skill_v8 and task['operation']=='CREATE_PROJECT','UFS_AUTHOR_NEW_PROJECT_ONLY')
        from .film_skill_recipe import author_documents,verify_author_inputs
        verify_author_inputs(recipe_plan,context['project'],user_note,recipe_policy)
        files.update(author_documents(recipe_plan))
    elif recipe_policy is not None:raise ValueError('UFS_AUTHOR_POLICY_WITHOUT_PLAN')
    # Export only project data, not accounts, cookies, gateway keys or local absolute paths.
    for k,items in context.items():
        if k=='project': files['context/project.json']=items; continue
        clean=[]
        for obj in items:
            clean.append({f:v for f,v in obj.items() if f not in ('master_path','scene_video','storyboard_path','media_path')})
        files['context/'+k+'.json']=clean
    inventory,locked_files=request_master_inventory(store,pid,text_only=recipe_plan is not None)
    files.update(locked_files)
    files['context/locked_assets.json']=inventory
    if recipe_plan is not None:
        task['requirements']['locked_master_transport']='LOCAL_NATIVE_REGISTRY: Use existing_id, existing_asset_id and existing_sha256 exactly as supplied. No binary image is attached to this TEXT request; never claim visual inspection. Tool verifies the physical Master again before production.'
    if workflow=='V7':
        files['context/shared_resource_inventory.json']=reuse_inventory(store,pid,inventory)
        task['shared_resource_policy']='PROJECT_MASTER_REUSE_V1'
        from .pro_master import inventory as professional_inventory
        files['context/professional_master_inventory.json']=professional_inventory(store,pid)
        from .cinema_policy import POLICY
        task['professional_master_policy']=POLICY
        from .character_design import POLICY as CHARACTER_POLICY, load as load_character_design
        task['character_design_policy']=CHARACTER_POLICY
        task['character_design_preferences']=load_character_design(store.path.parent,pid)
    # Keep planning history accessible without copying credentials or arbitrary files.
    history=[]
    for p in store.many("SELECT data FROM proposals WHERE project_id=? AND status='APPLIED' ORDER BY created_at DESC LIMIT 4",(pid,)):
        d=json.loads(p['data']); src=d.get('_production_source',{}); root=Path(src.get('staging_dir',''))
        if src and (store.path.parent/'packages'/'incoming'/pid).resolve() in root.resolve().parents:
            for name in ('script/story_bible.md','script/continuity.md'):
                f=root/name
                if f.is_file() and f.stat().st_size<=300000:history.append({'name':name,'text':f.read_text(encoding='utf-8')})
    files['context/bible_history.json']=history
    root=Path(__file__).resolve().parents[1]/'workflows'/workflow
    if workflow=='V7':
        from .dialogue_r7 import policy,experience,voice_profiles
        from .github_docs import cached_docs
        task['workflow_version']='7.0';task['dialogue_policy']=policy(store,pid)
        from .hf12_director import planning_contract
        hf12=None if smart_duration else planning_contract(store,pid)
        if hf12:task['hf12_duration_contract']=hf12
        if smart_duration:
            from .cp07_smart_duration import for_project
            task['smart_duration_policy']=for_project(store,pid)
        task['episode_id_rule']='S01E01 (season and episode each exactly two digits); never EP01'
        task['scene_duration_rule']='sum of shot estimated_seconds equals scene estimated_seconds'
        task['requirements']['project_isolation']='Use only current PROJECT_ID data in this REQUEST. New project: new story/assets; continuation/repair: only same-project verified history. Shared workflow/skills are knowledge, not other project content.'
        task['requirements']['adaptive_dialogue']='Dialogue targets are creative preferences; allow intentional silence/action and justify exceptions when policy permits. Plan edit handles, natural delivery, preserve exact dialogue. Do not invent measured timings.'
        task['requirements']['master_lock_rule']='For each Storyboard and first/last Keyframe, derive all subject/location master_asset_key values from its Scene/Shot. Include them in reference_asset_keys, depends_on_asset_keys, required_locked_asset_keys. Auxiliary image jobs must include their own Master in all three; no self dependency. This describes future approval dependencies, not approved assets.'
        require(task['dialogue_policy']['language'] in ('vi-VN','en-US','none'),'V7 chỉ hỗ trợ Việt, Anh Mỹ hoặc không thoại; chọn V6 legacy nếu cần')
        files['context/dialogue_experience.json']=experience(store,pid)
        files['context/voice_bible.json']=voice_profiles(store,pid)
        from .hf11_skill import route
        from .github_docs import registry
        if skill_v8:
            from . import hf16_rules as hf16
            caps=hf16.capabilities(store.path.parent)
            task['dialogue_policy']['multi_speaker_verified']=caps['multi_speaker']['status']=='MEASURED_LOCAL' and caps['multi_speaker'].get('supported') is True
            task['dialogue_policy']['multi_speaker_policy']='ALLOW_ORDERED_TURNS_CAPABILITY_ADVISORY'
            if hf12 and hf12.get('mode')!='FIX01J_RANGE':task['dynamic_timeline_policy']={'mode':'PART_BUDGET','target_ms':hf12['target_seconds']*1000,'planned_markers_required':True}
            files['context/hf16_capability_snapshot.json']=caps
            from .hf16_adaptive import thresholds
            from .hf16_skill_pro import capsule
            limits=store.path.parent/'hf16_estimate_limits.json'
            task['dialogue_policy']['estimate_tolerance_percent']=list(thresholds(json.loads(limits.read_text(encoding='utf-8')) if limits.is_file() else None))
            files['context/hf16_rule_bundle.json']=hf16.route('SCREENPLAY')
            files['context/hf16_skill_capsule.json']=capsule('SCREENPLAY',store.path.parent,context={'project':context.get('project',{}),'user_note':user_note},project_id=pid)
            task['operation_note']='Create new scenes/shots only. Continue only the next requested, unproduced scope. Do not overwrite an applied screenplay.'
            from .hf16_collaboration import AUTHORITY
            task['creative_authority_v326']=AUTHORITY
            task['dialogue_review_schema_note']='All five dialogue_review editorial fields including revision_notes must be nonempty strings, not arrays. Tool creates manifest and hashes; avoid redundant commentary. Preserve full creative content.'
            # Original source text and status now live in the task-scoped capsule.
        else:files.update(route(registry(),cached_docs(store.path.parent/'github_skills'),context['project']))
    if workflow=='V7' and skill_v8:root=Path(__file__).resolve().parents[1]/'workflows'/'V86'
    require((root/'START_HERE.md').is_file(),'Thiếu bộ Workflow V6 trong source')
    for f in root.rglob('*'):
        if f.is_file() and f.suffix in ('.md','.json') and f.name not in ('RULE_PACK.json','PACK_MANIFEST.json','SOURCE_REGISTRY.json'):
            name=f.relative_to(root).as_posix(); files[name if name=='START_HERE.md' else 'workflow/'+name]=f.read_bytes()
    files['context/muse_capabilities.json']={'engine':'MUSE','gateway':'Muse2API existing adapter','durations_seconds':[5,6,8,10],'max_image_references':10,'image_generation':'USER_REPORTED_OK','video_generation':'USER_REPORTED_OK','video_reference':'requires runtime confirmation','last_frame_semantics':'NOT_VERIFIED','candidate_count':1,'runtime_limits':'verify on local gateway'}
    meta={k:task[k] for k in ('project_id','request_id','base_revision','task_type')}; meta.update(package_type='REQUEST',schema_version='3.0')
    package_zip(path,meta,files); store.create_package(pid,task['request_id'],'PRODUCTION_PACKAGE',task['base_revision'],path)
    return task['request_id']

def stage_native(store,path,source='CHATGPT_WEB',progress=None,expected_pid=None,repair_episode=False):
    from .production import inspect_production_zip
    manifest,plan=inspect_production_zip(path,progress=progress)
    require(manifest['schema_version']=='3.0','Sai schema V6')
    pid,rid=plan['project_id'],plan['request_id']
    from .cp07_studio_candidate import owner_path,verified_draft
    recipe_owner=None
    if owner_path(store.path.parent,pid).exists():
        from .gpt_gateway_link import sha
        try:recipe_owner,candidate=verified_draft(store.path.parent,pid)
        except (ValueError,OSError,KeyError,TypeError) as ex:raise ContractError('CP07 draft verification failed') from ex
        require(source=={'GPT':'GPT2API','MUSE':'MUSE2API','CLAUDE':'CLAUDE','GEMINI':'GEMINI'}[candidate['creative_provider']] and
                rid==candidate['request_id'] and sha(Path(path).read_bytes())==candidate['result_sha256'],'CP07 chỉ nhập gói chính xác đã qua Fact Audit')
    else:
        from .cp07_studio_candidate import assert_non_ufs
        assert_non_ufs(store.path.parent,pid)
        require(source in ('CHATGPT_WEB','GPT2API','MUSE2API'),'Schema 3.0 cần nguồn GPT hợp lệ')
    require(expected_pid is None or pid==expected_pid,'ZIP không thuộc dự án đang chọn')
    require(SAFE_ID.fullmatch(pid) and SAFE_ID.fullmatch(rid),'Project/Request ID sai')
    req=store.one('SELECT * FROM package_requests WHERE request_id=?',(rid,)); require(req and req['project_id']==pid,'Không có request tương ứng')
    with zipfile.ZipFile(req['path']) as original:
        request_manifest=json.loads(original.read('manifest.json'))
        require(request_manifest.get('schema_version')=='3.0' and request_manifest.get('request_id')==rid,'Request không phải V6')
        inventory={a['asset_id']:a for a in json.loads(original.read('context/locked_assets.json'))}
        task_bytes=original.read('task.json')
        from .contracts import sha256
        entry=next((x for x in request_manifest.get('files',[]) if x.get('path')=='task.json'),{})
        require(entry.get('sha256')==sha256(task_bytes) and entry.get('bytes')==len(task_bytes),'REQUEST gốc bị thay đổi')
        request_task=json.loads(task_bytes)
        from .cinema_policy import POLICY,validate_sheets
        validate_sheets(plan,required=request_task.get('professional_master_policy')==POLICY)
        if request_task.get('workflow_version')=='7.0':
            from .dialogue_r7 import validate_plan
            validate_plan(plan,request_task['dialogue_policy'])
            from .hf12_director import check_plan_budget
            try:check_plan_budget(plan,request_task.get('hf12_duration_contract'))
            except ValueError as exc:raise ContractError(str(exc)) from exc
            if request_task.get('smart_duration_policy'):
                from .cp07_smart_duration import check_plan
                try:check_plan(plan,request_task['smart_duration_policy'])
                except ValueError as exc:raise ContractError(str(exc)) from exc
            if request_task.get('dynamic_timeline_policy'):
                from .hf16_dynamic import budget
                try:budget(plan,request_task['dynamic_timeline_policy']['target_ms'],strict=True)
                except ValueError as exc:raise ContractError(str(exc)) from exc
            from .character_design import POLICY as CHARACTER_POLICY, validate_voice_targets
            if request_task.get('character_design_policy')==CHARACTER_POLICY:
                try:validate_voice_targets(plan,required=True,preferences=request_task.get('character_design_preferences',[]))
                except ValueError as exc:raise ContractError(str(exc)) from exc
            from .dialogue_r7 import voice_profiles
            voices=voice_profiles(store,pid)
            for c in plan['characters']:
                if c.get('existing_id') in voices:require(c.get('voice_profile')==voices[c['existing_id']],'Voice Bible cũ không được thay đổi')
        else:require(plan.get('workflow_version')!='7.0','Gói V7 cần REQUEST V7')
    for typ in ('character','environment'):
        current_owners=store.characters(pid) if typ=='character' else store.environments(pid)
        def norm(v):return ' '.join(v.casefold().split())
        used=set()
        for item in plan[KINDS[typ]]:
            if request_task.get('shared_resource_policy')=='PROJECT_MASTER_REUSE_V1':
                key=item.get('existing_id') or norm(item['name'])
                require(key not in used,'Owner trùng trong gói; dùng chung một CHAR/LOC: '+item['name']);used.add(key)
                if not item.get('existing_id'):
                    require(not any(norm(o['name'])==norm(item['name']) for o in current_owners),'Tài nguyên đã có; dùng existing_id và EXISTING_LOCKED: '+item['name'])
            if item.get('existing_id'):
                current=store.one(f'SELECT * FROM {KINDS[typ]} WHERE project_id=? AND id=?',(pid,item['existing_id']))
                require(current and item['name']==current['name'] and item.get('description','')==current['description'],'Không đổi hồ sơ existing owner')
                master=next(x for x in plan['asset_slots'] if x['asset_key']==item['master_asset_key'])
                require(master['source']=='EXISTING_LOCKED','Owner cũ phải dùng Master đã khóa')
    require(store.project(pid)['revision']==plan['base_revision'] and req['base_revision']==plan['base_revision'],'Revision đã thay đổi')
    from .package_guard import episode_changes,apply_episode_changes,validate_episodes,check_duration
    changes=episode_changes(store,pid,plan)
    if changes:
        require(repair_episode,'episode_id phải dạng S01E01. Có thể sửa EP01 cho dự án mới; bật sửa an toàn khi nhập.')
        apply_episode_changes(plan,changes)
    validate_episodes(plan);check_duration(plan)
    if recipe_owner and 'ufs_recipe_plan' in recipe_owner:
        from .cp07_ufs_batch import validate_episode_coverage
        validate_episode_coverage(plan['scenes'],store.project(pid)['episodes'])
    with zipfile.ZipFile(path) as z:
        jobs=json.loads(z.read('production/image_jobs.json'))['jobs']
        plan['_native_jobs']=jobs
        for s in plan['asset_slots']:
            if s['source']=='EXISTING_LOCKED':
                if request_task.get('shared_resource_policy')=='PROJECT_MASTER_REUSE_V1':require(s['role']=='master','EXISTING_LOCKED chỉ dành cho Master hiện có; không giả ảnh phụ')
                owner=next(x for x in plan[KINDS[s['owner_type']]] if x['key']==s['owner_key'])
                inv=inventory.get(s['existing_asset_id']);require(inv and inv['sha256']==s['existing_sha256'] and inv['owner_id']==owner['existing_id'],'Ảnh không nằm trong inventory của request')
                a=store.asset(pid,s['existing_asset_id']); require(a and a['owner_id']==owner['existing_id'] and a['owner_type']==s['owner_type'] and a['sha256']==s['existing_sha256'],'Ảnh khóa không khớp DB')
                verify_asset(store,pid,a,master=True)
        require(not any(s.get('existing_id') for s in plan['scenes']),'V6 preview chỉ thêm Scene mới, không sửa Scene cũ')
        incoming=store.path.parent/'packages'/'incoming'/pid/rid
        require(not incoming.exists(),'Request đã nhập')
        incoming.parent.mkdir(parents=True,exist_ok=True)
        tmp=Path(tempfile.mkdtemp(prefix='native_',dir=incoming.parent))
        try:
            for name in DOCS:
                f=tmp/name;f.parent.mkdir(parents=True,exist_ok=True);payload=z.read(name)
                from .contracts import sha256
                entry=next(x for x in manifest['files'] if x['path']==name)
                require(sha256(payload)==entry['sha256'],'ZIP thay đổi khi import')
                f.write_bytes(payload)
            tmp.rename(incoming)
            plan['_production_source']={'staging_dir':str(incoming),'version':'3.0','package_file_sha256':_file_hash(path)}
            try:return store.stage(pid,rid,plan['base_revision'],plan,source)
            except Exception:shutil.rmtree(incoming,ignore_errors=True);raise
        finally:
            if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)

def add_slots(store,pid,plan,mapping,scenemap,shotmap):
    if plan.get('workflow_version')=='7.0':
        for c in plan['characters']:
            if c.get('voice_profile'):
                store.db.execute('INSERT OR IGNORE INTO r7_voice VALUES(?,?,?)',(pid,mapping[c['key']],json.dumps(c['voice_profile'],ensure_ascii=False)))
    maps={'character':mapping,'environment':mapping,'storyboard':scenemap,'keyframe':shotmap}
    ids={s['asset_key']:'SLOT_'+uuid.uuid4().hex[:16].upper() for s in plan['asset_slots']}
    jobs={j['output_asset_key']:j for j in plan['_native_jobs']}
    owner_prompts={c['master_asset_key']:c.get('professional_master_prompts') for c in plan['characters']+plan['environments']}
    for s in plan['asset_slots']:
        k=s['asset_key']; job=jobs.get(k); spec=dict(job or {})
        if owner_prompts.get(k):spec['professional_master_prompts']=owner_prompts[k]
        for f in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys'):
            spec[f]=[ids[x] for x in spec.get(f,[])]
        selected=s.get('existing_asset_id','')
        if selected:verify_asset(store,pid,store.asset(pid,selected),master=True)
        store.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',(ids[k],pid,plan['request_id'],k,s['owner_type'],maps[s['owner_type']][s['owner_key']],s['role'],json.dumps(spec,ensure_ascii=False),selected))
    for sh in plan['shots']:
        sid=shotmap[sh['key']]; row=store.shot(pid,sid); detail=json.loads(row['production_json'])
        detail['native_reference_slots']=[ids[x] for x in sh['reference_asset_keys']]
        detail['native_required_slots']=[ids[sh['last_keyframe_asset_key']]] if sh.get('last_keyframe_asset_key') else []
        store.db.execute('UPDATE shots SET production_json=? WHERE project_id=? AND id=?',(json.dumps(detail,ensure_ascii=False),pid,sid))

def verify_asset(store,pid,a,master=False):
    require(a and a['approved'] and Path(a['local_path']).is_file() and file_sha256(a['local_path'])==a['sha256'],'Ảnh chưa duyệt, thiếu hoặc sai SHA-256')
    if master:
        table=KINDS[a['owner_type']]; o=store.one(f'SELECT * FROM {table} WHERE project_id=? AND id=?',(pid,a['owner_id']))
        require(o and o['status']=='APPROVED' and o['master_path']==a['local_path'],'Master đã đổi; cần lập lại kế hoạch, không tự thay ảnh')
    return a

def resolve(store,pid,sid,seen=None):
    s=get_slot(store,pid,sid); require(s and s['selected_asset_id'],'Slot chưa có ảnh đã chọn: '+str(sid))
    a=verify_asset(store,pid,store.asset(pid,s['selected_asset_id']),master=s['role']=='master' and s['owner_type'] in ('character','environment'))
    require(a['owner_type']==s['owner_type'] and a['owner_id']==s['owner_id'],'Ảnh sai owner')
    if s['owner_type']=='prop':
        from .cp07_ufs_prop_master import assert_review
        assert_review(store,pid,s,a)
    # Check parent reference versions that generated this candidate; never silently rebind.
    attempt=store.one('SELECT * FROM native_attempts WHERE slot_id=? AND asset_id=?',(sid,a['asset_id']))
    if attempt:
        for parent,aid in json.loads(attempt['inputs']).items():
            require(resolve(store,pid,parent)['asset_id']==aid,'Ảnh phụ đã cũ so với reference hiện tại')
    if s['owner_type']=='keyframe':
        from .cp07_ufs_frame_review import assert_frame_review
        assert_frame_review(store,pid,s,a)
    return a

def prepare(store,pid,sid,*,ufs_auto_frame=False):
    from .asset_reuse import sync,master_block,is_master
    s=get_slot(store,pid,sid)
    if s and is_master(s) and not s['selected_asset_id']:
        sync(store,pid,s['owner_type'],s['owner_id']);s=get_slot(store,pid,sid)
    require(s and not s['selected_asset_id'],'Slot đã duyệt hoặc không tồn tại')
    require(s['owner_type']!='prop','Master đạo cụ thuộc AUTO đã khóa; tiếp tục từ Sản xuất phim')
    if s['owner_type']=='keyframe':
        from .cp07_ufs_frame_review import required
        if required(store,pid,s):require(ufs_auto_frame is True,'UFS Keyframe thuộc AUTO đã khóa; tiếp tục từ Sản xuất phim')
    block=master_block(store,pid,s);require(not block,block)
    spec=json.loads(s['spec']);require(spec.get('prompt'),'Slot không có producer')
    active=store.one("SELECT j.id FROM native_attempts a JOIN muse_jobs j ON j.id=a.job_id WHERE a.slot_id=? AND LOWER(j.status) NOT IN ('failed','error','cancelled','downloaded')",(sid,));require(not active,'Slot còn job chưa giải quyết')
    # Gate A for all newly produced assets: every affected Scene must be approved.
    affected=[]
    for sc in store.scenes(pid):
        if (s['owner_type']=='character' and s['owner_id'] in json.loads(sc['character_ids'])) or (s['owner_type']=='environment' and s['owner_id']==sc['environment_id']) or (s['owner_type']=='storyboard' and s['owner_id']==sc['id']): affected.append(sc)
    if s['owner_type']=='keyframe':affected=[store.scene(pid,store.shot(pid,s['owner_id'])['scene_id'])]
    require(all(store.gates(sc)['A'] for sc in affected),'Cần duyệt Gate A trước tạo ảnh')
    refs={x:resolve(store,pid,x) for x in spec['depends_on_asset_keys']}
    return s,spec,refs

def select_candidate(store,pid,sid,aid):
    s=get_slot(store,pid,sid); require(s and not s['selected_asset_id'],'Slot đã khóa; không tự đổi')
    a=store.asset(pid,aid); require(a and a['owner_type']==s['owner_type'] and a['owner_id']==s['owner_id'] and file_sha256(a['local_path'])==a['sha256'],'Candidate sai owner/hash')
    from PIL import Image
    with Image.open(a['local_path']) as im:
        require(im.width>=64 and im.height>=64,'Ảnh quá nhỏ');im.verify()
    attempt=store.one('SELECT * FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,sid,aid));require(attempt,'Ảnh không phải candidate của slot')
    for parent,old in json.loads(attempt['inputs']).items(): require(resolve(store,pid,parent)['asset_id']==old,'Reference thay đổi trong khi tạo')
    if s['owner_type']=='prop':
        from .cp07_ufs_prop_master import assert_review
        assert_review(store,pid,s,a)
    if s['owner_type']=='keyframe':
        from .cp07_ufs_frame_review import assert_frame_review
        assert_frame_review(store,pid,s,a)
    # Never replace an established Master via a second request's candidate.
    from .asset_reuse import is_master,owner
    if is_master(s):
        o=owner(store,pid,s['owner_type'],s['owner_id'])
        require(not o or o['status']!='APPROVED' or o['master_path']==a['local_path'],'Master đã duyệt; không thay ảnh bằng candidate khác')
        require(not any(x['selected_asset_id'] and x['selected_asset_id']!=aid for x in rows(store,pid) if is_master(x) and x['owner_type']==s['owner_type'] and x['owner_id']==s['owner_id']),'Master đã khóa ở tập khác')
    # Master and storyboard use existing store gate invalidation.
    if s['role']=='master' and s['owner_type'] in ('character','environment'):store.approve_master(pid,KINDS[s['owner_type']],s['owner_id'],a['local_path'])
    elif s['owner_type']=='storyboard':store.set_storyboard(pid,s['owner_id'],a['local_path'])
    with store.transaction():
        store.db.execute('UPDATE asset_library SET approved=1 WHERE asset_id=?',(aid,))
        store.db.execute('UPDATE native_slots SET selected_asset_id=? WHERE slot_id=?',(aid,sid))
        store._bump(pid,'NATIVE_SLOT_APPROVED',sid)
    if s['role']=='master' and s['owner_type'] in ('character','environment'):
        from .asset_reuse import sync
        sync(store,pid,s['owner_type'],s['owner_id'])

def shot_assets(store,pid,shot):
    d=json.loads(shot.get('production_json') or '{}'); slots=d.get('native_reference_slots')
    if slots is None:return None
    for sid in d.get('native_required_slots',[]):resolve(store,pid,sid)
    board=store.one("SELECT * FROM native_slots WHERE project_id=? AND owner_type='storyboard' AND owner_id=?",(pid,shot['scene_id']))
    require(board and resolve(store,pid,board['slot_id'])['local_path']==store.scene(pid,shot['scene_id'])['storyboard_path'],'Storyboard chưa khóa hoặc đã đổi')
    return [resolve(store,pid,sid) for sid in slots]
