"""P6B1: Studio screenplay candidate for new, history-free projects only.

Uses the same GatewayPanel current checkpoint and import gate. Deliberately
does not enable media production, revision, legacy provider switching, or
migrate old jobs. No secret persistence. A crash before a complete export
requires reconciliation; never make a substitute REQUEST.
"""
from pathlib import Path
import uuid
from filelock import FileLock
from . import gpt_gateway_link as link,native
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_production_policy import normalize,legacy_snapshot


def owner_path(home,pid):
    return Path(home)/'hf16'/require_id(pid)/'cp07_studio_candidate.json'


def current_path(home,pid):
    return Path(home)/'gpt2api_link'/require_id(pid)/'current.json'


def assert_legacy_allowed(home,pid):
    from .cp07_ufs_choice import intent_path
    from .cp07_ufs_setup import selection_path
    if selection_path(home,pid).exists() or selection_path(home,pid).is_symlink() or owner_path(home,pid).exists() or intent_path(home,pid).exists() or intent_path(home,pid).is_symlink():
        raise RouteError('CP07_CANDIDATE_OWNS_PROJECT · Dùng CP07 / Theo dõi Job; chưa kích hoạt sản xuất media.')


def ufs_owned(home,pid):
    from .cp07_ufs_choice import intent_path
    from .cp07_ufs_setup import selection_path
    for p in (selection_path(home,pid),intent_path(home,pid)):
        if p.exists() or p.is_symlink():return True
    p=owner_path(home,pid)
    if p.exists() or p.is_symlink():
        return 'ufs_recipe_plan' in link.load(p)
    return False


def assert_non_ufs(home,pid):
    if ufs_owned(home,pid):raise RouteError('UFS_PROJECT_REQUIRES_OWNED_CP07_ROUTE')


def assert_ufs_export(home,pid,request_id,recipe_plan,recipe_policy):
    if not ufs_owned(home,pid):return
    if not owner_path(home,pid).is_file():raise RouteError('UFS_PROJECT_REQUIRES_OWNED_CP07_ROUTE')
    owner=read_owner(home,pid)
    if owner.get('ufs_recipe_plan') is None or owner.get('ufs_recipe_plan')!=recipe_plan or owner['policy']!=recipe_policy or owner['request_id']!=request_id:
        raise RouteError('UFS_EXPORT_OWNER_MISMATCH')


def read_owner(home,pid):
    path=owner_path(home,pid)
    rec=link.load(path)
    body={k:v for k,v in rec.items() if k!='sha256'}
    if rec.get('schema')!='CP07_STUDIO_CANDIDATE_V1' or rec.get('project_id')!=pid or digest(body)!=rec.get('sha256'):
        raise RouteError('CP07_CANDIDATE_OWNER_INTEGRITY')
    if type(rec.get('studio_intelligence',False)) is not bool:raise RouteError('STUDIO_INTELLIGENCE_OWNER_INVALID')
    if normalize(**rec['policy'])!=rec['policy']:raise RouteError('CP07_CANDIDATE_POLICY_INVALID')
    from .cp07_screenplay_context import VERSION
    if 'draft_context_version' in rec and (rec['draft_context_version']!=VERSION
        or not rec.get('studio_intelligence',False) or rec['policy']['mode']!='MUSE ONLY'
        or rec['policy']['creativity']=='FAST'):
        raise RouteError('DRAFT_CONTEXT_OWNER_INVALID')
    from .cp07_native_output import VERSION as NATIVE_VERSION
    if 'native_output_version' in rec and (rec['native_output_version']!=NATIVE_VERSION or 'MUSE' not in rec['policy']['enabled_providers']):
        raise RouteError('NATIVE_OUTPUT_OWNER_INVALID')
    if 'conversation_version' in rec:
        from .cp07_conversation_integration import VERSION as CONVERSATION_VERSION
        if rec['conversation_version']!=CONVERSATION_VERSION or rec.get('native_output_version')!=NATIVE_VERSION:
            raise RouteError('CONVERSATION_OWNER_INVALID')
    if 'conversation_question_mode' in rec:
        from .cp07_conversation_integration import EXACT_MODE,VERSION as CV
        if rec['conversation_question_mode']!=EXACT_MODE or rec.get('conversation_version')!=CV:
            raise RouteError('CONVERSATION_QUESTION_MODE_OWNER_INVALID')
    if 'creative_output_version' in rec:
        from .cp07_creative_workflow import VERSION as CREATIVE_VERSION,check_policy
        if rec['creative_output_version']!=CREATIVE_VERSION or 'draft_context_version' in rec:
            raise RouteError('CREATIVE_OUTPUT_OWNER_INVALID')
        check_policy(rec['policy'],rec.get('native_output_version')==NATIVE_VERSION,True)
    if 'ufs_prompt_engine_version' in rec:
        from .cp07_ufs_prompt_engine import VERSION as PROMPT_VERSION,SOURCE_VERSION
        if rec['ufs_prompt_engine_version'] not in (PROMPT_VERSION,SOURCE_VERSION) or 'ufs_recipe_plan' not in rec:raise RouteError('UFS_PROMPT_ENGINE_OWNER_INVALID')
    if 'ufs_production_reference_version' in rec:
        from .film_skill_recipe import PRODUCTION_REFERENCE_VERSION
        if rec['ufs_production_reference_version']!=PRODUCTION_REFERENCE_VERSION or 'ufs_recipe_plan' not in rec:
            raise RouteError('UFS_PRODUCTION_REFERENCE_OWNER_INVALID')
    if 'ufs_media_reference_version' in rec:
        from .film_skill_recipe import MEDIA_REFERENCE_VERSION,PRODUCTION_REFERENCE_VERSION
        if (rec['ufs_media_reference_version']!=MEDIA_REFERENCE_VERSION or
            rec.get('ufs_production_reference_version')!=PRODUCTION_REFERENCE_VERSION or 'ufs_recipe_plan' not in rec):
            raise RouteError('UFS_MEDIA_REFERENCE_OWNER_INVALID')
    if 'ufs_review_reference_version' in rec:
        from .film_skill_recipe import REVIEW_REFERENCE_VERSION,MEDIA_REFERENCE_VERSION
        if (rec['ufs_review_reference_version']!=REVIEW_REFERENCE_VERSION or
            rec.get('ufs_media_reference_version')!=MEDIA_REFERENCE_VERSION or 'ufs_recipe_plan' not in rec):
            raise RouteError('UFS_REVIEW_REFERENCE_OWNER_INVALID')
    if 'ufs_prop_frame_review_version' in rec:
        from .cp07_ufs_frame_review import VERSION
        if rec['ufs_prop_frame_review_version']!=VERSION or 'ufs_prop_master_version' not in rec:
            raise RouteError('UFS_PROP_FRAME_REVIEW_OWNER_INVALID')
    if 'ufs_prop_master_version' in rec:
        from .cp07_ufs_prop_master import VERSION
        if rec['ufs_prop_master_version']!=VERSION or 'ufs_auto_version' not in rec or 'ufs_recipe_plan' not in rec:
            raise RouteError('UFS_PROP_MASTER_OWNER_INVALID')
    if 'ufs_prop_registry_version' in rec:
        from .cp07_ufs_props import VERSION
        if rec['ufs_prop_registry_version']!=VERSION or 'ufs_serial_continuity_version' not in rec:
            raise RouteError('UFS_PROP_REGISTRY_OWNER_INVALID')
    if 'ufs_serial_author_version' in rec:
        from .cp07_ufs_serial_author import VERSION
        if rec['ufs_serial_author_version']!=VERSION or 'ufs_serial_version' not in rec or 'creative_output_version' in rec:
            raise RouteError('UFS_SERIAL_AUTHOR_OWNER_INVALID')
    if 'ufs_serial_continuity_version' in rec:
        from .cp07_ufs_episode_context import VERSION
        if rec['ufs_serial_continuity_version']!=VERSION or 'ufs_serial_version' not in rec or not rec.get('studio_intelligence'):
            raise RouteError('UFS_SERIAL_CONTINUITY_OWNER_INVALID')
    if 'ufs_serial_publication_required' in rec and (rec['ufs_serial_publication_required'] is not True or 'ufs_serial_version' not in rec or 'ufs_publication_version' not in rec):
        raise RouteError('UFS_SERIAL_PUBLICATION_OWNER_INVALID')
    if 'ufs_serial_version' in rec:
        from .cp07_ufs_serial import VERSION,enabled
        if rec['ufs_serial_version']!=VERSION or not enabled(rec):raise RouteError('UFS_SERIAL_OWNER_INVALID')
    if 'ufs_auto_version' in rec:
        from .cp07_ufs_auto import VERSION,enabled
        if rec['ufs_auto_version']!=VERSION or not enabled(rec):raise RouteError('UFS_AUTO_OWNER_INVALID')
    if 'ufs_publication_visual_version' in rec:
        from .cp07_ufs_visual import VERSION
        if rec['ufs_publication_visual_version']!=VERSION or 'ufs_publication_version' not in rec:
            raise RouteError('UFS_PUBLICATION_VISUAL_OWNER_INVALID')
    if 'ufs_publication_version' in rec:
        from .cp07_ufs_publish import VERSION
        if rec['ufs_publication_version']!=VERSION or 'ufs_recipe_plan' not in rec or 'ufs_review_reference_version' not in rec:
            raise RouteError('UFS_PUBLICATION_OWNER_INVALID')
    if 'ufs_recipe_plan' in rec:
        from .film_skill_recipe import author_documents
        plan=rec['ufs_recipe_plan'];author_documents(plan)
        if plan['catalog_selection']['state']=='AI_SELECTED':
            from .cp07_ufs_choice import verify_owner
            verify_owner(home,pid,rec)
        inputs=plan['preview']['existing_inputs']
        if inputs['project'].get('id')!=pid or inputs['policy']!=rec['policy']:
            raise RouteError('UFS_RECIPE_OWNER_SCOPE')
    if rec['legacy']!=legacy_snapshot(home,pid):raise RouteError('CP07_CANDIDATE_LEGACY_CHANGED')
    return rec


def ensure_fresh(store,pid,*,allow_auto_intent=False):
    home=Path(store.path.parent)
    from .cp07_ufs_choice import intent_path,read_intent,verify_pending_history
    pending=intent_path(home,pid)
    auto_intent=None
    if pending.exists() or pending.is_symlink():
        if not allow_auto_intent:raise RouteError('UFS_AUTO_INTENT_OWNS_PROJECT')
        auto_intent=read_intent(home,pid)
        verify_pending_history(home,pid,auto_intent)
    from .cp07_ufs_batch import read_member
    read_member(store,pid)
    project=store.project(pid)
    if (not project or project['revision'] not in (0,1) or store.scenes(pid) or store.shots(pid)
        or store.jobs(pid) or store.proposals(pid)):
        raise RouteError('CP07_NEW_PROJECT_ONLY')
    from .cp07_ufs_setup import load_selection
    from .cp07_ufs_master_seed import selected_rows,verify_initial_registry
    setup=load_selection(home,pid)
    seeds=selected_rows(setup['recipe_id'],setup['recipe_inputs']) if setup else []
    if seeds:verify_initial_registry(store,pid,seeds)
    elif store.characters(pid) or store.environments(pid) or store.assets(pid):
        raise RouteError('CP07_NEW_PROJECT_ONLY')
    if store.one('SELECT request_id FROM package_requests WHERE project_id=?',(pid,)):
        raise RouteError('CP07_EXISTING_REQUEST_RECONCILE')
    if current_path(home,pid).exists() or owner_path(home,pid).exists():
        raise RouteError('CP07_EXISTING_CHECKPOINT_RECONCILE')
    # Studio.create_project initializes dialogue policy and increments revision
    # once. Accept only that exact initialization history, not arbitrary REV 1.
    kinds=[r['kind'] for r in store.many(
        'SELECT kind FROM events WHERE project_id=? ORDER BY id LIMIT 3',(pid,))]
    expected=['PROJECT_CREATED']+(['DIALOGUE_POLICY'] if project['revision']==1 else [])
    if kinds!=expected:raise RouteError('CP07_NEW_PROJECT_ONLY')
    if project['revision']==1 and not (
        store.one('SELECT mode FROM r7_policy WHERE project_id=?',(pid,))
        and store.one('SELECT min_percent FROM r7_coverage_policy WHERE project_id=?',(pid,))):
        raise RouteError('CP07_NEW_PROJECT_ONLY')
    for table in ('ai_exchanges','approvals','native_slots','native_attempts','r7_voice','r7_audio','r7_repairs'):
        if table=='r7_voice' and seeds:continue  # exact voice rows already verified above
        if store.one('SELECT 1 AS present FROM '+table+' WHERE project_id=? LIMIT 1',(pid,)):
            raise RouteError('CP07_EXISTING_HISTORY_RECONCILE')
    # A valid QC settings file alone is initialization, not execution history.
    # Any other file, symlink or invalid settings still requires reconciliation.
    qc=home/'fix01j'/pid
    if qc.is_symlink():raise RouteError('CP07_EXISTING_HISTORY_RECONCILE')
    if qc.exists():
        for item in qc.rglob('*'):
            if item.is_symlink() or (item.is_file() and item!=qc/'settings.json'):
                raise RouteError('CP07_EXISTING_HISTORY_RECONCILE')
        if (qc/'settings.json').exists():
            from .hf16_fix01j import settings
            try:
                if not (qc/'settings.json').is_file():raise ValueError('Invalid settings path')
                settings(home,pid)
            except Exception as ex:raise RouteError('CP07_EXISTING_HISTORY_RECONCILE') from ex
    # Reject old AI execution folders even if SQLite no longer has their jobs.
    for root in (home/'hf15'/pid,home/'ai_exchanges'/pid,home/'gpt2api_link'/pid):
        if root.is_symlink() or (root.exists() and any(x.is_file() or x.is_symlink() for x in root.rglob('*'))):
            raise RouteError('CP07_EXISTING_HISTORY_RECONCILE')
    root=home/'hf16'/pid
    if root.exists():
        for name in ('muse','gpt','unified_text_v1','revision_intents','revisions','prepared_screenplay_pilot','runtime_studio','native_text_v1'):
            if auto_intent and name in ('unified_text_v1','runtime_studio'):continue
            p=root/name
            if p.exists() and any(x.is_file() or x.is_symlink() for x in p.rglob('*')):raise RouteError('CP07_EXISTING_HISTORY_RECONCILE')


def connection_snapshot(runtime):
    return {p:{'connection_id':e.connection_id,'model_id':e.model_id} for p,e in runtime.endpoints.items()}


def check_intelligence_owner(owner,runtime):
    if owner.get('studio_intelligence',False)!=getattr(runtime,'studio_intelligence',False):
        raise RouteError('STUDIO_INTELLIGENCE_OWNER_CHANGED')
    from .cp07_native_output import VERSION
    if owner.get('native_output_version')!=(VERSION if getattr(runtime,'native_screenplay',False) else None):
        raise RouteError('NATIVE_OUTPUT_OWNER_CHANGED')
    from .cp07_creative_workflow import VERSION as CREATIVE_VERSION
    if owner.get('creative_output_version')!=(CREATIVE_VERSION if getattr(runtime,'creative_markdown',False) else None):
        raise RouteError('CREATIVE_OUTPUT_OWNER_CHANGED')

def execute(store,pid,runtime,notify=lambda _:None,*,resume=False,note='',auto_fact_repair=True,recipe_bundle=None,recipe_id=None,recipe_inputs=None,auto_az=False,batch_attempts=None):
    home=Path(store.path.parent).resolve();require_id(pid)
    if runtime.home!=home or runtime.pid!=pid:raise RouteError('CP07_STUDIO_SCOPE_MISMATCH')
    selected=recipe_bundle is not None or recipe_id is not None or recipe_inputs is not None
    from .cp07_ufs_auto import requested,VERSION as AUTO_VERSION
    if type(auto_az) is not bool or (auto_az and (not selected or resume or not requested(recipe_inputs))):
        raise RouteError('UFS_AUTO_EXPLICIT_CONSENT_REQUIRED')
    if selected and (resume or not isinstance(recipe_bundle,bytes) or recipe_id is None):
        raise RouteError('UFS_RECIPE_SELECTION_REQUIRES_NEW_OWNER')
    path=owner_path(home,pid);path.parent.mkdir(parents=True,exist_ok=True)
    current=current_path(home,pid)
    with FileLock(str(home/'r8_production.lock'),timeout=0), FileLock(str(path)+'.lock',timeout=0):
        if selected:
            from .cp07_ufs_setup import verify_project_inputs
            verify_project_inputs(recipe_id,recipe_inputs or {},store.project(pid)['episodes'])
        from .cp07_ufs_batch_run import admission
        if batch_attempts is not None and not auto_az:raise RouteError('UFS_BATCH_EXPLICIT_AUTO_REQUIRED')
        batch_grant=admission(store,pid,runtime,auto_fact_repair,note,resume=resume,attempts=batch_attempts)
        if batch_grant is not None and not (auto_az or resume):raise RouteError('UFS_BATCH_AUTO_REQUIRED')
        if resume:
            owner=read_owner(home,pid)
            check_intelligence_owner(owner,runtime)
            if owner['policy']!=runtime.policy or owner['connections']!=connection_snapshot(runtime):
                raise RouteError('CP07_CANDIDATE_CONNECTION_OR_POLICY_CHANGED')
            if not current.is_file():raise RouteError('CP07_CANDIDATE_EXPORT_INCOMPLETE_NO_RESEND')
            rec=link.load(current)
            if (rec.get('cp07_candidate')!=owner['sha256'] or rec.get('request_id')!=owner['request_id'] or
                rec.get('project_id')!=pid or rec.get('cinema_mode')!=owner['policy']['creativity']):
                raise RouteError('CP07_CANDIDATE_CHECKPOINT_IDENTITY')
            if 'ufs_recipe_plan' in owner:
                verify_recipe_checkpoint(home,pid,owner,rec)
            if rec.get('state') in ('DRAFT_READY','IMPORT_PENDING','IMPORTED'):return rec
            if rec.get('state') not in ('CP07_PENDING','REVIEW_REQUIRED'):
                raise RouteError('CP07_CANDIDATE_STATE_INVALID')
            if rec.get('result_path') or rec.get('terminal_refusal'):return rec  # retain reviewed terminal result; no resend
        else:
            ensure_fresh(store,pid,allow_auto_intent=True)
            from .cp07_ufs_setup import load_selection
            first=load_selection(home,pid)
            if first is not None and first!={'recipe_bundle':recipe_bundle,'recipe_id':recipe_id,'recipe_inputs':recipe_inputs}:
                raise RouteError('UFS_SETUP_SELECTION_CHANGED')
            from .cp07_ufs_choice import intent_path,resolve as resolve_auto
            pending=intent_path(home,pid)
            if pending.exists() and not selected:raise RouteError('UFS_AUTO_INTENT_REQUIRES_ORIGINAL_SELECTION')
            rid='REQ_'+uuid.uuid4().hex[:14].upper()
            body={'schema':'CP07_STUDIO_CANDIDATE_V1','project_id':pid,'request_id':rid,
                  'policy':runtime.policy,'connections':connection_snapshot(runtime),'legacy':legacy_snapshot(home,pid),
                  'auto_fact_repair':auto_fact_repair is True}
            if selected:
                from .film_skill_recipe import compile_research_recipe,author_input_snapshot,author_documents,PRODUCTION_REFERENCE_VERSION,MEDIA_REFERENCE_VERSION,REVIEW_REFERENCE_VERSION
                if not getattr(runtime,'studio_intelligence',False):
                    raise RouteError('UFS_RECIPE_REQUIRES_STUDIO_INTELLIGENCE')
                recipe_plan=compile_research_recipe(recipe_bundle,recipe_id,
                    author_input_snapshot(store.project(pid),note,runtime.policy),recipe_inputs)
                if auto_az:
                    body['ufs_auto_version']=AUTO_VERSION
                    from .cp07_ufs_prop_master import VERSION as PROP_MASTER_VERSION
                    body['ufs_prop_master_version']=PROP_MASTER_VERSION
                    from .cp07_ufs_frame_review import VERSION as FRAME_REVIEW_VERSION
                    body['ufs_prop_frame_review_version']=FRAME_REVIEW_VERSION
                if recipe_plan['catalog_selection']['state']=='AI_PROPOSAL_REQUIRED':
                    if first is None:
                        # A late Skill selection must have the same durable input
                        # as Skill First before any concept send can be claimed.
                        if pending.exists():raise RouteError('UFS_RECOVERY_ORIGINAL_SETUP_REQUIRED_NO_RESEND')
                        from .cp07_ufs_setup import prepare,save_selection
                        from .cp07_ufs_master_seed import selected_rows
                        if selected_rows(recipe_id,recipe_inputs or {}):raise RouteError('UFS_SEED_REQUIRES_PROJECT_CREATION')
                        save_selection(home,pid,prepare(home,recipe_bundle,recipe_id,recipe_inputs or {}))
                    config={k:body[k] for k in ('policy','connections','legacy','auto_fact_repair')}
                    config['runtime_flags']={k:bool(getattr(runtime,k,False)) for k in ('studio_intelligence','native_screenplay','creative_markdown')}
                    if auto_az:config['ufs_auto_version']=AUTO_VERSION
                    recipe_plan=resolve_auto(home,pid,runtime,recipe_plan,config,notify)
                elif pending.exists():raise RouteError('UFS_AUTO_INTENT_REQUIRES_ORIGINAL_SELECTION')
                author_documents(recipe_plan)  # fail before the immutable author owner
                from .cp07_ufs_serial import requested as serial_requested,VERSION as SERIAL_VERSION
                if serial_requested(recipe_id,recipe_inputs):
                    body['ufs_serial_version']=SERIAL_VERSION
                    body['ufs_serial_publication_required']=True
                    from .cp07_ufs_episode_context import VERSION as CONTINUITY_VERSION
                    body['ufs_serial_continuity_version']=CONTINUITY_VERSION
                    from .cp07_ufs_props import VERSION as PROP_VERSION
                    body['ufs_prop_registry_version']=PROP_VERSION
                    if not getattr(runtime,'creative_markdown',False):
                        from .cp07_ufs_serial_author import VERSION as SERIAL_AUTHOR_VERSION
                        body['ufs_serial_author_version']=SERIAL_AUTHOR_VERSION
                body['ufs_recipe_plan']=recipe_plan
                from .cp07_ufs_prompt_engine import VERSION as PROMPT_VERSION,SOURCE_VERSION
                from .cp07_ufs_setup import cache_path
                body['ufs_prompt_engine_version']=SOURCE_VERSION if cache_path(home).is_file() else PROMPT_VERSION
                body['ufs_production_reference_version']=PRODUCTION_REFERENCE_VERSION
                body['ufs_media_reference_version']=MEDIA_REFERENCE_VERSION
                body['ufs_review_reference_version']=REVIEW_REFERENCE_VERSION
                from .cp07_ufs_publish import VERSION as PUBLICATION_VERSION
                body['ufs_publication_version']=PUBLICATION_VERSION
                from .cp07_ufs_visual import VERSION as VISUAL_VERSION
                body['ufs_publication_visual_version']=VISUAL_VERSION
            if getattr(runtime,'studio_intelligence',False):
                body['studio_intelligence']=True
                if runtime.policy['mode']=='MUSE ONLY' and runtime.policy['creativity']!='FAST' and not getattr(runtime,'creative_markdown',False):
                    from .cp07_screenplay_context import VERSION
                    body['draft_context_version']=VERSION
            if getattr(runtime,'native_screenplay',False):
                from .cp07_native_output import VERSION as NATIVE_VERSION
                body['native_output_version']=NATIVE_VERSION
            from .cp07_conversation_integration import VERSION as CONVERSATION_VERSION,EXACT_MODE,pilot_enabled
            pilot=pilot_enabled()
            native_enabled=bool(getattr(runtime,'native_screenplay',False))
            if pilot and not native_enabled:
                raise RouteError('CONVERSATION_PILOT_REQUIRES_NATIVE_MUSE')
            observe=getattr(runtime,'native_conversation_available',None)
            # Fresh owner only. Never decorate or rewrite a persisted request.
            if pilot or (native_enabled and callable(observe) and observe() is True):
                body['conversation_version']=CONVERSATION_VERSION
                body['conversation_question_mode']=EXACT_MODE
            if getattr(runtime,'creative_markdown',False):
                from .cp07_creative_workflow import VERSION as CREATIVE_VERSION,check_policy
                check_policy(runtime.policy,getattr(runtime,'native_screenplay',False),True)
                body['creative_output_version']=CREATIVE_VERSION
            owner=dict(body,sha256=digest(body));link.save(path,owner)
            folder=home/'hf16'/pid/'prepared_screenplay_pilot'/rid
            folder.mkdir(parents=True,exist_ok=False)
            req=folder/'REQUEST.zip'
            recipe_options={}
            if 'ufs_recipe_plan' in owner:
                recipe_options={'recipe_plan':owner['ufs_recipe_plan'],'recipe_policy':owner['policy']}
            native.export_request(store,pid,req,note,workflow='V7',skill_v8=True,request_id=rid,smart_duration=bool(owner.get('studio_intelligence')),**recipe_options)
            raw=req.read_bytes();m=link.inspect(raw,'REQUEST')
            rec={k:m[k] for k in ('project_id','request_id','base_revision')}
            rec.update(cp07_candidate=owner['sha256'],provider='CP07',state='CP07_PENDING',
                       request_path=str(req),request_sha256=link.sha(raw),cinema_mode=runtime.policy['creativity'])
            if 'ufs_recipe_plan' in owner:
                rec['ufs_recipe_plan_sha256']=owner['ufs_recipe_plan']['sha256']
                verify_recipe_checkpoint(home,pid,owner,rec)
            link.save(current,rec)
        from .hf16_muse_screenplay import finish
        # Keep pending checkpoint before any network call. Exact task owners
        # in finish() decide whether a prior completed result can be reused.
        options={'draft_context_version':owner['draft_context_version']} if 'draft_context_version' in owner else {}
        endpoint=runtime.screenplay(acquire_research=True,auto_fact_repair=owner['auto_fact_repair'],**options)
        from .hf16_ai_router import MuseRefused
        try:out=finish(store,rec,endpoint,notify)
        except MuseRefused as ex:
            out=dict(rec,state='REVIEW_REQUIRED',
                     validation_error='MUSE_REFUSED · Job '+ex.job_id[:12]+' · Muse từ chối yêu cầu; không tự gửi lại hoặc đổi tài khoản.',
                     terminal_refusal={'provider':'MUSE','job_id':ex.job_id,
                                       'output_sha256':link.sha(ex.response.encode())})
        link.save(current,out)
        if out.get('state')=='DRAFT_READY':
            # Verify persisted request, compiled result, fact audit and owner before
            # handing off to the existing explicit Studio review/import gate.
            try:verified_draft(home,pid)
            except (OSError,ValueError,KeyError,TypeError):
                out=dict(out,state='REVIEW_REQUIRED',validation_error='CP07_DRAFT_HANDOFF_INTEGRITY')
                link.save(current,out)
        return out


def verify_recipe_checkpoint(home,pid,owner,rec):
    from .film_skill_recipe import verify_author_request
    plan=owner.get('ufs_recipe_plan')
    if rec.get('ufs_recipe_plan_sha256')!=(plan['sha256'] if plan is not None else None):
        raise RouteError('UFS_RECIPE_CHECKPOINT_HASH')
    request=Path(rec['request_path'])
    expected=Path(home).resolve()/'hf16'/pid/'prepared_screenplay_pilot'/owner['request_id']/'REQUEST.zip'
    if request.resolve()!=expected or request.is_symlink() or not request.is_file():
        raise RouteError('UFS_RECIPE_REQUEST_SCOPE')
    raw=request.read_bytes()
    if link.sha(raw)!=rec['request_sha256']:raise RouteError('UFS_RECIPE_REQUEST_HASH')
    verify_author_request(raw,plan,owner['policy'])


def verified_checkpoint(home,pid):
    owner=read_owner(home,pid)
    rec=link.load(current_path(home,pid))
    if (rec.get('cp07_candidate')!=owner['sha256'] or rec.get('project_id')!=pid or
        rec.get('request_id')!=owner['request_id'] or rec.get('cinema_mode')!=owner['policy']['creativity']):
        raise RouteError('CP07_CANDIDATE_CHECKPOINT_IDENTITY')
    if 'ufs_recipe_plan' in owner or 'ufs_recipe_plan_sha256' in rec:
        verify_recipe_checkpoint(home,pid,owner,rec)
    return owner,rec


def verified_draft(home,pid):
    owner,rec=verified_checkpoint(home,pid)
    if rec.get('state') not in ('DRAFT_READY','IMPORT_PENDING','IMPORTED'):
        raise RouteError('CP07_DRAFT_NOT_READY')
    folder=Path(home).resolve()/'hf16'/pid/'prepared_screenplay_pilot'/owner['request_id']
    req=Path(rec['request_path']).resolve();result=Path(rec['result_path']).resolve()
    if req!=folder/'REQUEST.zip' or (folder not in result.parents and
        (Path(home).resolve()/'diagnostics'/'hf11_repair'/pid/owner['request_id']) not in result.parents):
        raise RouteError('CP07_DRAFT_SCOPE')
    raw=req.read_bytes();data=result.read_bytes()
    if link.sha(raw)!=rec['request_sha256'] or link.sha(data)!=rec['result_sha256']:
        raise RouteError('CP07_DRAFT_HASH')
    m=link.inspect(data,'PRODUCTION_PACKAGE')
    if any(m[k]!=rec[k] for k in ('project_id','request_id','base_revision')):
        raise RouteError('CP07_DRAFT_IDENTITY')
    from . import hf16_research as research
    pack=link.load(folder/'research_pack.json')
    if research.hash_obj(pack)!=rec.get('evidence_sha256'):
        raise RouteError('CP07_DRAFT_EVIDENCE_HASH')
    a=rec.get('fact_audit',{})
    if a.get('state') not in ('AI_REVIEWED_PASS','NOT_REQUIRED') or a.get('result_sha256')!=rec['result_sha256'] or a.get('evidence_sha256')!=rec['evidence_sha256']:
        raise RouteError('CP07_DRAFT_FACT_AUDIT')
    if rec.get('creative_provider') not in owner['policy']['enabled_providers']:
        raise RouteError('CP07_DRAFT_PROVIDER')
    return owner,rec


def bound_runtime(home,pid,runtime):
    owner,rec=verified_checkpoint(home,pid)
    if runtime is None:
        raise RouteError('CP07_RUNTIME_SESSION_REQUIRED · Mở CP07 · Kết nối lại AI cho dự án.')
    if runtime.home!=Path(home).resolve() or runtime.pid!=pid or runtime.policy!=owner['policy'] or connection_snapshot(runtime)!=owner['connections']:
        raise RouteError('CP07_CANDIDATE_CONNECTION_OR_POLICY_CHANGED')
    check_intelligence_owner(owner,runtime)
    return runtime


def verify_production_inputs(store,pid,runtime,mode):
    """Read-only project binding and import checks, not permission to dispatch."""
    from .cp07_ufs_auto import script_ready
    home=store.path.parent
    bound_runtime(home,pid,runtime)
    owner,rec=verified_draft(home,pid)
    if mode not in ('master','film'):raise RouteError('CP07_PRODUCTION_MODE_UNSUPPORTED')
    if rec['state']!='IMPORTED':raise RouteError('CP07_IMPORT_REQUIRED')
    if 'ufs_recipe_plan' in owner:
        from .cp07_ufs_batch import validate_episode_coverage,read_member
        read_member(store,pid)
        validate_episode_coverage(store.scenes(pid),store.project(pid)['episodes'])
    from .cp07_revision_chain import verify_chain
    verify_chain(store,pid)
    if not script_ready(store,pid):raise RouteError('CP07_SCRIPT_APPROVAL_REQUIRED')
    from .cp07_ufs_batch_run import production_admission
    production_admission(store,pid,runtime,owner)
    return runtime


def authorize_production(store,pid,runtime,mode):
    """Strict engine admission; local preflight never bypasses QC."""
    from .hf16_fix01j import settings
    verify_production_inputs(store,pid,runtime,mode)
    if mode=='film':
        cfg=settings(store.path.parent,pid)
        if not (cfg['enabled'] and cfg['auto_muse_qc'] and cfg['unattended']):
            raise RouteError('CP07_SCRIPT_FIRST_REQUIRED · Bật FIX01J QC Muse và Unattended trong Cài đặt.')
    return runtime
