"""Single durable AUTO catalog selection through the existing CP07 text router."""
import json
from pathlib import Path
from . import gpt_gateway_link as link, film_skill_recipe as recipe
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest, require_id, plan_route

TASK='UFS_CONCEPT_SELECTION'
SCHEMA='UFS_CONCEPT_INTENT_V1'
INSTRUCTION=('Select exactly one allowed mechanism for the supplied A recipe and project idea. '
             'Do not write the screenplay, change the user settings, add a provider or invent a catalog ID. '
             'Return one JSON object with exactly recipe_id, selection_input_sha256 (echo supplied value), '
             'selected_id (one supplied option ID), reason (brief creative rationale).')


def intent_path(home,pid):
    return Path(home)/'hf16'/require_id(pid)/'ufs_concept_intent.json'


def request_context(plan):
    ref=recipe.stage_reference(plan,'concept')
    if plan['catalog_selection']['state']!='AI_PROPOSAL_REQUIRED':
        raise RouteError('UFS_AUTO_NOT_REQUIRED')
    preview=plan['preview'];inputs=preview['existing_inputs'];p=inputs['project']
    # Only creative inputs, never the entire DB/configuration or local asset paths.
    creative={k:p[k] for k in ('title','idea','style','mode','language','aspect','target_sec') if k in p}
    fields={x['id']:x.get('kieu') for x in preview.get('fields',[])}
    specific={k:v for k,v in preview['recipe_inputs'].items()
              if fields.get(k) in ('text','textarea','chon_nhanh','integer','existing_genre_registry','existing_ratio_selector')
              and (isinstance(v,str) or type(v) is int)}
    return {'recipe_id':plan['recipe_id'],'selection_input_sha256':plan['sha256'],
            'project':creative,'user_note':inputs['user_note'],
            'recipe_inputs':specific,'concept_guidance':ref['contract']['guidance_en'],
            'allowed_choices':plan['catalog_selection']['choices']}


def read_intent(home,pid):
    path=intent_path(home,pid)
    if path.is_symlink() or not path.is_file() or path.resolve()!=path.absolute():
        raise RouteError('UFS_AUTO_INTENT_SCOPE')
    rec=link.load(path)
    if (not isinstance(rec,dict) or set(rec)!={'schema','project_id','context','config','sha256'}
        or rec['schema']!=SCHEMA or rec['project_id']!=pid
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec['sha256']
        or not isinstance(rec['context'],dict) or not isinstance(rec['config'],dict)):
        raise RouteError('UFS_AUTO_INTENT_INTEGRITY')
    return rec


def router_root(home,pid):
    return Path(home)/'hf16'/require_id(pid)/'unified_text_v1'


def checked_receipt(home,pid,intent):
    root=router_root(home,pid);path=root/(TASK+'.json')
    if path.is_symlink() or root.resolve()!=root.absolute():raise RouteError('UFS_AUTO_RECEIPT_SCOPE')
    if not path.exists():return None
    rec=link.load(path);policy=intent['config']['policy']
    route=plan_route(policy['mode'],TASK,enabled_providers=policy['enabled_providers'],priority=policy['priority'])
    identity=digest({'project':pid,'task_id':TASK,'task':TASK,'context':intent['context'],'instruction':INSTRUCTION})
    if (rec.get('schema')!='CP07_UNIFIED_TEXT_V1' or rec.get('task_id')!=TASK
        or rec.get('identity')!=identity or rec.get('plan')!=route):
        raise RouteError('UFS_AUTO_RECEIPT_MISMATCH_NO_RESEND')
    provider=rec.get('provider')
    if provider is not None:
        binding=intent['config']['connections'].get(provider)
        if not binding or any(rec.get(k)!=binding[k] for k in ('connection_id','model_id')):
            raise RouteError('UFS_AUTO_CONNECTION_MISMATCH_NO_RESEND')
    return rec


def verify_pending_history(home,pid,intent):
    """Permit only this exact pre-owner claim, never unrelated project history."""
    root=router_root(home,pid)
    rec=checked_receipt(home,pid,intent)
    allowed={TASK+'.json',TASK+'.result.json',TASK+'.json.lock'}
    if root.exists() and any(x.is_symlink() or not x.is_file() or x.name not in allowed for x in root.iterdir()):
        raise RouteError('UFS_AUTO_OTHER_TEXT_HISTORY')
    if (root/(TASK+'.result.json')).exists() and rec is None:
        raise RouteError('UFS_AUTO_ORPHAN_RESULT')
    runtime=Path(home)/'hf16'/pid/'runtime_studio'
    if runtime.resolve()!=runtime.absolute():raise RouteError('UFS_AUTO_RUNTIME_SCOPE')
    ctx=intent['context']
    serialized=json.dumps(ctx,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
    if runtime.exists():
        for p in runtime.rglob('*'):
            if p.is_symlink():raise RouteError('UFS_AUTO_RUNTIME_SCOPE')
            if p.is_dir():
                if p.parent!=runtime or p.name not in ('gpt','muse'):raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
                continue
            if p.parent.parent!=runtime or p.parent.name not in ('gpt','muse'):
                raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
            if p.suffix=='.lock':
                if not p.with_suffix('').is_file():raise RouteError('UFS_AUTO_ORPHAN_LOCK')
                continue
            if p.suffix!='.json' or rec is None:raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
            old=link.load(p);prompt=old.get('outbound_prompt')
            if not isinstance(prompt,str):raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
            if p.parent.name=='gpt':
                if (old.get('reasoning_route',{}).get('task')!=TASK or old.get('idem')!=p.stem
                    or ('\nTASK: '+TASK+'\n'+INSTRUCTION+'\n') not in prompt
                    or not prompt.endswith('\nDATA:\n'+serialized)):
                    raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
            else:
                key=digest({'task':TASK,'context':ctx,'instruction':INSTRUCTION})
                if (old.get('task')!=TASK or old.get('logical_key')!=key
                    or old.get('id')!=p.stem or old.get('prompt_sha256')!=link.sha(prompt.encode())):
                    raise RouteError('UFS_AUTO_OTHER_RUNTIME_HISTORY')
    outputs=Path(home)/'hf16'/pid/'output_artifacts_v1'
    if outputs.resolve()!=outputs.absolute():raise RouteError('UFS_AUTO_OUTPUT_SCOPE')
    if outputs.exists() and any(x.is_symlink() or not x.is_dir() or x.name!=TASK for x in outputs.iterdir()):
        raise RouteError('UFS_AUTO_OTHER_OUTPUT_HISTORY')


def resolve(home,pid,runtime,plan,config,notify):
    path=intent_path(home,pid)
    if path.resolve()!=path.absolute() or path.is_symlink():raise RouteError('UFS_AUTO_INTENT_SCOPE')
    body={'schema':SCHEMA,'project_id':pid,'context':request_context(plan),'config':config}
    record=dict(body,sha256=digest(body))
    if path.exists() or path.is_symlink():
        if read_intent(home,pid)!=record:raise RouteError('UFS_AUTO_INPUT_OR_CONFIG_CHANGED_NO_RESEND')
        verify_pending_history(home,pid,record)
    else:
        # Caller has already checked fresh project under existing production + owner lock.
        link.save(path,record)
    notify('UFS · AI chọn công thức theo ý tưởng')
    policy=config['policy']
    core=UnifiedTextRouter(home,pid,runtime.endpoints)
    response=core.run(TASK,TASK,record['context'],INSTRUCTION,mode=policy['mode'],
                      enabled_providers=policy['enabled_providers'],priority=policy['priority'])
    rec=checked_receipt(home,pid,record)
    if not rec or rec.get('state')!='COMPLETED' or rec.get('result_sha256')!=digest(response):
        raise RouteError('UFS_AUTO_RESULT_UNVERIFIED')
    return recipe.apply_auto_selection(plan,response)


def verify_owner(home,pid,owner):
    plan=owner['ufs_recipe_plan']
    source=recipe.verify_auto_selection(plan)
    intent=read_intent(home,pid)
    if (intent['context']!=request_context(source)
        or any(intent['config'].get(k)!=owner[k] for k in ('policy','connections','auto_fact_repair','legacy'))
        or intent['config'].get('ufs_auto_version')!=owner.get('ufs_auto_version')):
        raise RouteError('UFS_AUTO_OWNER_SCOPE')
    from .cp07_native_output import VERSION as NATIVE_VERSION
    from .cp07_creative_workflow import VERSION as CREATIVE_VERSION
    flags={'studio_intelligence':owner.get('studio_intelligence',False),
           'native_screenplay':owner.get('native_output_version')==NATIVE_VERSION,
           'creative_markdown':owner.get('creative_output_version')==CREATIVE_VERSION}
    if intent['config'].get('runtime_flags')!=flags:raise RouteError('UFS_AUTO_RUNTIME_FLAGS_CHANGED')
    rec=checked_receipt(home,pid,intent)
    path=router_root(home,pid)/(TASK+'.result.json')
    if (not rec or rec.get('state')!='COMPLETED' or path.is_symlink() or not path.is_file()
        or link.load(path)!=plan['auto_selection']['response']
        or rec.get('result_sha256')!=digest(plan['auto_selection']['response'])):
        raise RouteError('UFS_AUTO_OWNER_RESULT')
