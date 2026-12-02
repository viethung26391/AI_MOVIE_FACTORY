"""P4C2B2 prepared screenplay collaboration and audit, offline-testable.

Stages share the enclosing request lock and policy. Muse consultation is
strictly Muse-only within the selected production mode. No media generation.
Research acquisition, automatic fact repair and Studio cutover are separate.
"""
import io,json,zipfile
from pathlib import Path
from . import gpt_gateway_link as link, hf16_research as research
from . import hf16_collaboration as legacy
from .cp07_unified_router import RouteError,digest

AUTHORITY=legacy.AUTHORITY.replace(
    'GPT is final creative authority, Muse advice is not approval or capability evidence.',
    'The selected final screenplay specialist owns creative decisions. Muse scene advice is advisory, not approval or capability evidence.')


def dispatch_stage(client,folder,base_id,stage,task,context,instruction,*,muse_only=False):
    task_id=base_id+'_'+stage
    receipt=client.core.root/(task_id+'.json')
    claim=Path(folder)/(task_id+'.dispatch.json')
    identity={'task_id':task_id,'payload_sha256':digest({'task':task,'context':context,'instruction':instruction})}
    if claim.exists():
        if link.load(claim)!=identity or not receipt.exists():
            raise RouteError('SCREENPLAY_STAGE_UNRESOLVED_NO_RESEND')
    elif receipt.exists():
        raise RouteError('SCREENPLAY_STAGE_ORPHAN_NO_RESEND')
    else:
        link.save(claim,identity)
    policy=client.policy
    result=client.core.run(task_id,task,context,instruction,mode=policy['mode'],
                           enabled_providers=policy['enabled_providers'],
                           priority=['MUSE'] if muse_only else policy['priority'])
    return result,link.load(receipt)['provider']


def advisory_workers(client,count,recipe_author):
    """Admit only independent advisory work using observed free Muse capacity."""
    if recipe_author is None or count<2:return 1
    endpoint=client.core.endpoints.get('MUSE')
    observe=getattr(client,'muse_parallel_capacity',None)
    if endpoint is None or endpoint.parallel_limit<2 or not callable(observe):return 1
    free=observe()
    if type(free) is not int or free<1:return 1
    return min(10,count,free,endpoint.parallel_limit)


def collaborate(client,folder,base_id,raw,pack,notify,*,serial_author=False):
    mode=client.policy['creativity']
    if mode=='FAST' and not serial_author:
        return None
    _,ctx=research.request_data(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        ctx['project']=json.loads(z.read('context/project.json'))
        ctx['task_contract']=json.loads(z.read('task.json'))
        # Keep complete text planning inputs and delivered skill references.
        ctx['request_documents']={n:z.read(n).decode('utf-8') for n in z.namelist()
                                  if n.startswith('context/') and n.endswith(('.json','.md','.txt','.srt'))}
    from .film_skill_recipe import AUTHOR_DOCUMENT,PACKAGE_DOCUMENT,strict_json
    # Package-only guidance belongs to the final compiler, not the author.
    # The immutable original ZIP retains both documents.
    ctx['request_documents'].pop(PACKAGE_DOCUMENT,None)
    recipe_author=ctx['request_documents'].get(AUTHOR_DOCUMENT)
    recipe_author=strict_json(recipe_author.encode('utf-8')) if recipe_author is not None else None
    ctx['request_identity']={k:pack[k] for k in ('project_id','request_id','base_revision')}
    ctx['facts']=pack['facts']
    instruction=AUTHORITY+'\n'+legacy.DRAFT_CONTRACT
    draft_ctx=ctx
    # Version only a new ordinary UFS draft. Existing dispatch claims must
    # replay the original exact context and instruction (including old Skill).
    if recipe_author is not None and not serial_author and getattr(client,'draft_context_version',None) is None and getattr(client,'creative_output_version',None) is None:
        prompt_marker=Path(folder)/'ufs_author_prompt_v2.json'
        draft_claim=Path(folder)/(base_id+'_DRAFT.dispatch.json')
        binding={'schema':'UFS_AUTHOR_PROMPT_V2','recipe_plan_sha256':recipe_author['recipe_plan_sha256']}
        if prompt_marker.is_symlink():raise RouteError('UFS_AUTHOR_PROMPT_LINK')
        if prompt_marker.exists() or (not draft_claim.exists() and not (client.core.root/(base_id+'_DRAFT.json')).exists()):
            if prompt_marker.exists():
                if link.load(prompt_marker)!=binding:raise RouteError('UFS_AUTHOR_PROMPT_CHANGED_NO_RESEND')
            else:link.save(prompt_marker,binding)
            instruction+='\nUNIFIED FILM SKILL PRO: Apply the selected UFS author reference as the primary creative method for this task. Legacy craft examples are advisory only; retain all approved locks, safety and native technical contracts. Return script and continuity as nonempty strings; structured planning may be encoded as JSON inside those strings. Every overview field is a nonempty string; priority is a JSON boolean. Preserve all creative details.'
            draft_ctx=dict(ctx,request_documents=dict(ctx['request_documents']))
            # The transport adds its task-specific rule/craft capsule once.
            # Avoid a second embedded copy on this new request only.
            for n in ('context/hf16_rule_bundle.json','context/hf16_skill_capsule.json'):
                draft_ctx['request_documents'].pop(n,None)
    if not serial_author and getattr(client,'draft_context_version',None) is not None:
        from .cp07_screenplay_context import compact,VERSION
        if client.draft_context_version!=VERSION or client.policy['mode']!='MUSE ONLY':
            raise RouteError('DRAFT_CONTEXT_POLICY_MISMATCH')
        draft_ctx,report=compact(ctx,instruction)
        marker=Path(folder)/'draft_context_compaction.json'
        if marker.exists():
            if link.load(marker)!=report:raise RouteError('DRAFT_CONTEXT_CHANGED_NO_RESEND')
        else:
            if (client.core.root/(base_id+'_DRAFT.json')).exists():
                raise RouteError('DRAFT_CONTEXT_REPORT_MISSING_NO_RESEND')
            link.save(marker,report)
    notify('Unified AI · xây dựng bản nháp')
    source_mapping=None;serial_proof=None
    if serial_author:
        if getattr(client,'creative_output_version',None) is not None:raise RouteError('UFS_SERIAL_AUTHOR_FORMAT_CHANGED')
        from .cp07_ufs_serial_author import draft_series
        draft,draft_provider,serial_proof=draft_series(client,folder,base_id,ctx,notify,dispatch_stage)
    elif getattr(client,'creative_output_version',None) is not None:
        from .cp07_creative_workflow import creative_draft
        draft,draft_provider,source_mapping=creative_draft(client,folder,base_id,raw,ctx,notify)
    else:
        draft,draft_provider=dispatch_stage(client,folder,base_id,'DRAFT','SCREENPLAY',draft_ctx,instruction)
    if recipe_author is not None:
        from .cp07_ufs_draft_normalize import prepare
        # Router has already verified the original completed receipt. Preserve it.
        draft=prepare(folder,draft)
    else:draft=legacy.validate_draft(draft)
    if serial_proof is not None and mode=='FAST':
        return {'mode':mode,'status':'AUTHORED_DRAFT_ONLY','pipeline':'CP07_UNIFIED_SPECIALIST_V1','draft_provider':draft_provider,
                'gpt_draft':draft,'muse_proposal':[],'serial_draft':serial_proof,'final_authority':AUTHORITY}
    scenes=draft['scenes'] if mode=='CINEMA MAX' else [s for s in draft['scenes'] if s['priority']]
    if not scenes:
        raise RouteError('SCREENPLAY_PRO_REQUIRES_PRIORITY_SCENE')
    project={k:ctx['project'][k] for k in ('title','idea','style','mode','language','aspect','target_sec') if k in ctx['project']}
    project['request_identity']=ctx['request_identity']
    rows=[];deferred=[];omitted=[]
    from .hf16_ai_router import MuseAdvisoryUnavailable
    from .cp07_ufs_auto import enabled as auto_enabled
    from .cp07_studio_candidate import owner_path,read_owner
    auto_advisory=bool(recipe_author is not None and client.policy['mode']=='GPT + MUSE' and owner_path(client.home,client.pid).is_file() and auto_enabled(read_owner(client.home,client.pid)))
    progress_file=Path(folder)/'scene_advisory_progress.json'
    def consult(sc):
        scene_context={'project':project,'user_note':ctx.get('user_note',''),'story':draft['overview']['story'],
                       'scene':sc,'facts':pack['facts']}
        if recipe_author is not None:
            scene_context['ufs_scene_reference']={k:recipe_author[k] for k in ('recipe_id','recipe_plan_sha256','specialization','policy','dispatch_authorized')}
            scene_context['ufs_scene_reference']['screenplay']=recipe_author['stage_guidance']['screenplay']
        from .cp07_scene_advice_recovery import recovered_advice
        stage='SC_'+digest(sc['id'])[:32]
        recovered=recovered_advice(client.core.root,folder,base_id+'_'+stage,sc['id'])
        if recovered is not None:
            return 'ADVICE',{'scene_id':sc['id'],'provider':'USER_SUPPLIED','advice':recovered['advice'],
                         'note':'User-provided advisory text, not a verified Gateway result. Original Muse job remains UNKNOWN.',
                         'recovery_sha256':recovered['sha256']}
        prompt='Enrich the existing draft scene. Preserve story, facts, identities and continuity; suggestions only, no independent screenplay.\n'+legacy.ADVICE
        omission=Path(folder)/(base_id+'_'+stage+'.advisory_note.json')
        if omission.exists():
            if not auto_advisory:raise RouteError('ADVISORY_NOTE_POLICY_CHANGED')
            note=link.load(omission);body={k:v for k,v in note.items() if k!='sha256'}
            route=link.load(client.core.root/(base_id+'_'+stage+'.json'))
            if omission.is_symlink() or note.get('sha256')!=digest(body) or body.get('scene_id')!=sc['id'] or body.get('draft_sha256')!=digest(draft) or body.get('route_sha256')!=digest(route) or route.get('state')!='UNKNOWN':raise RouteError('ADVISORY_NOTE_CHANGED_NO_RESEND')
            return 'NOTE',note
        try:
            advice,provider=dispatch_stage(client,folder,base_id,stage,
                                           'SCENE_CONSULTATION',scene_context,prompt,muse_only=True)
        except MuseAdvisoryUnavailable as ex:
            if not auto_advisory:raise
            route=link.load(client.core.root/(base_id+'_'+stage+'.json'))
            if route.get('state')!='UNKNOWN' or route.get('provider')!='MUSE' or 'pending_result_sha256' in route:raise
            body={'schema':'UFS_ADVISORY_NOTE_V1','scene_id':sc['id'],'draft_sha256':digest(draft),'route_sha256':digest(route),'job_id':ex.job_id,'prompt_sha256':ex.prompt_sha256,'account_id':ex.account_id,'state':'UNKNOWN_NO_RESEND','note':'Muse advice unavailable after exact gateway RESPONSE_RECEIVE UNKNOWN. No resend or cancellation; cleanup may be unreported and a late result may still exist. Final GPT specialist must independently evaluate this scene using the existing draft and locks. No Muse result or approval claimed.'}
            note=dict(body,sha256=digest(body));link.save(omission,note)
            return 'NOTE',note
        except RouteError as ex:
            from .cp07_scene_advice_recovery import deferred_missing_artifact
            observation=deferred_missing_artifact(client.core,folder,base_id+'_'+stage,sc['id'],
                                                  scene_context,prompt,ex)
            if observation is None:raise
            return 'DEFERRED',observation
        return 'ADVICE',{'scene_id':sc['id'],'provider':provider,'advice':legacy.validate_advice(advice)}
    # Reuse the existing bounded scheduler; workers have distinct HTTP sessions
    # and per-scene claims. The main worker alone projects results in story order.
    from .cp07_series_advice import ordered_batches
    workers=advisory_workers(client,len(scenes),recipe_author)
    notify('Muse · tham vấn '+str(len(scenes))+' Scene · tối đa '+str(workers)+' song song theo health')
    for kind,value in ordered_batches(scenes,workers,consult):
        if kind=='ADVICE':
            rows.append(value);notify('Muse · nhận tham vấn '+value['scene_id'])
        elif kind=='NOTE':
            omitted.append(value);notify('Scene '+value['scene_id']+' · NOTE: Muse UNKNOWN; không gửi lại, GPT tự đánh giá khi hoàn thiện.')
        else:
            deferred.append(value)
            link.save(progress_file,{'schema':'CP07_SCENE_ADVISORY_PROGRESS_V1',
                 'draft_sha256':digest(draft),'state':'INCOMPLETE',
                 'required_scene_ids':[v['id'] for v in scenes],
                 'completed_scene_ids':[v['scene_id'] for v in rows],
                 'deferred':deferred,'final_package_authorized':False})
            notify('Scene '+value['scene_id']+' · UNKNOWN, không gửi lại; tiếp tục Scene độc lập.')
    if deferred or progress_file.exists():
        link.save(progress_file,{'schema':'CP07_SCENE_ADVISORY_PROGRESS_V1',
             'draft_sha256':digest(draft),'state':'INCOMPLETE' if deferred else 'ALL_ADVICE_RECEIVED',
             'required_scene_ids':[v['id'] for v in scenes],
             'completed_scene_ids':[v['scene_id'] for v in rows],
             'deferred':deferred,'final_package_authorized':False})
    if deferred:
        raise RouteError('SCENE_ADVISORY_INCOMPLETE_NO_RESEND')
    return {**({'serial_draft':serial_proof} if serial_proof is not None else {}),
            **({'source_mapping':source_mapping} if source_mapping is not None else {}),
            'mode':mode,'status':'TEXT_ADVISORY_ONLY','pipeline':'CP07_UNIFIED_SPECIALIST_V1',
            'draft_provider':draft_provider,'gpt_draft':draft,
            'muse_proposal':rows,**({'advisory_notes':omitted} if omitted else {}),'final_authority':'The selected final screenplay specialist reviews the draft and scene-specific Muse suggestions; rejects irrelevant or unverified advice; preserves user locks and facts. Tool is the sole intermediary. The historical gpt_draft field names the draft, not its provider.'}


def audit_prepared(client,folder,base_id,raw,pack,notify,*,stage='AUDIT',report_name='FACT_AUDIT_UNIFIED.json'):
    if pack['status']=='NOT_REQUIRED':
        return {'state':'NOT_REQUIRED','result_sha256':link.sha(raw),'evidence_sha256':research.hash_obj(pack)}
    notify('Unified AI · kiểm định dữ kiện trên gói phim')
    ctx=research.audit_context(raw,pack)
    # Tie the stage to exact artifact bytes and evidence, not a free new attempt.
    ctx['draft_sha256']=link.sha(raw)
    ctx['evidence_sha256']=research.hash_obj(pack)
    instruction=research.AUDIT_INSTRUCTION.replace('GPT owns scientific/semantic judgment','The selected AI owns scientific/semantic judgment')
    value,provider=dispatch_stage(client,folder,base_id,stage,'FACT_AUDIT',ctx,instruction)
    report=research.assess_audit(raw,pack,value,ctx)
    report['review_provider']=provider
    link.save(Path(folder)/report_name,report)
    return report
