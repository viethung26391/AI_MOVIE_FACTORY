"""P4C2B2 — pilot completion of a prepared screenplay request.

Uses the existing V8.6 local compiler and Studio preflight. Only explicit
injection into hf16_muse_screenplay.finish is supported. No Studio cutover,
research bypass, paid transport setup, or implicit import.
"""
import io
import zipfile
from pathlib import Path
from . import gpt_gateway_link as link, hf16_research as research
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest, require_id
from .cp07_production_policy import normalize

OWNER = 'cp07_screenplay_owner.json'


def assert_legacy_owner(folder):
    if (Path(folder)/OWNER).exists() or (Path(folder)/'cp07_research_owner.json').exists():
        raise RouteError('UNIFIED_SCREENPLAY_OWNER_NO_LEGACY_SEND')


class PreparedScreenplayEndpoint:
    def __init__(self,home,project_id,endpoints,*,mode,enabled_providers=None,priority=None,creativity='FAST',acquire_research=False,auto_fact_repair=False,research_get=None,draft_context_version=None,native_output_version=None,creative_output_version=None):
        self.home=Path(home).resolve()
        self.pid=require_id(project_id)
        self.core=UnifiedTextRouter(self.home,self.pid,endpoints)
        self.policy=normalize(mode,enabled_providers=enabled_providers,priority=priority,creativity=creativity)
        self.acquire_research=bool(acquire_research)
        self.auto_fact_repair=bool(auto_fact_repair)
        self.research_get=research_get
        from .cp07_screenplay_context import VERSION
        if draft_context_version is not None and (draft_context_version!=VERSION or mode!='MUSE ONLY' or creativity=='FAST'):
            raise RouteError('DRAFT_CONTEXT_POLICY_MISMATCH')
        self.draft_context_version=draft_context_version
        from .cp07_native_output import VERSION as NATIVE_VERSION
        if native_output_version is not None and (native_output_version!=NATIVE_VERSION or 'MUSE' not in self.policy['enabled_providers']):
            raise RouteError('NATIVE_OUTPUT_POLICY_MISMATCH')
        self.native_output_version=native_output_version
        from .cp07_creative_workflow import VERSION as CREATIVE_VERSION,check_policy
        if creative_output_version is not None:
            if creative_output_version!=CREATIVE_VERSION or draft_context_version is not None:
                raise RouteError('CREATIVE_OUTPUT_POLICY_MISMATCH')
            check_policy(self.policy,native_output_version==NATIVE_VERSION,True)
        self.creative_output_version=creative_output_version


def same_documents(a,b,*,ignore_manifest=False):
    with zipfile.ZipFile(io.BytesIO(a)) as x, zipfile.ZipFile(io.BytesIO(b)) as y:
        names=set(x.namelist())
        return names==set(y.namelist()) and all(x.read(n)==y.read(n) for n in names
                                                if not(ignore_manifest and n=='manifest.json'))


def finish_prepared(store,rec,client,notify):
    # Called under the existing finish wrapper's request-folder lock.
    from .hf16_muse_screenplay import compiler
    from .hf11_repair import prepare_import
    from .hf10_repair import preflight
    pid=require_id(rec['project_id'])
    rid=require_id(rec['request_id'])
    home=Path(store.path.parent).resolve()
    request=Path(rec['request_path']).resolve()
    folder=request.parent
    if client.home!=home or client.pid!=pid:
        raise RouteError('SCREENPLAY_PROJECT_MISMATCH')
    # Pilot uses an explicit new scope, not an existing GPT/Muse job folder.
    expected=home/'hf16'/pid/'prepared_screenplay_pilot'/rid
    if folder!=expected or request.name!='REQUEST.zip':
        raise RouteError('SCREENPLAY_PILOT_SCOPE_REQUIRED')
    if rec.get('cinema_mode')!=client.policy['creativity']:
        raise RouteError('SCREENPLAY_COLLABORATION_NOT_WIRED_POLICY_MISMATCH')
    if any(rec.get(k) for k in ('job_id','result_path','gateway_id')):
        raise RouteError('SCREENPLAY_EXISTING_JOB_REQUIRES_RECONCILIATION')
    raw=request.read_bytes()
    m=link.inspect(raw,'REQUEST')
    link.require(link.sha(raw)==rec['request_sha256'],'REQUEST_CHANGED')
    link.require(all(m[k]==rec[k] for k in ('project_id','request_id','base_revision')),'REQUEST_IDENTITY_MISMATCH')
    link.require(store.project(pid)['revision']==rec['base_revision'] and not store.one('SELECT id FROM proposals WHERE request_id=?',(rid,)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
    # Validate a new recipe-bound request before research or any provider call.
    # Historical request/owner bytes and task IDs are never rewritten.
    from .film_skill_recipe import verify_author_request
    from .cp07_studio_candidate import owner_path,read_owner,verify_recipe_checkpoint
    serial_author=False
    if 'ufs_recipe_plan_sha256' in rec:
        if not owner_path(home,pid).is_file():raise RouteError('UFS_RECIPE_OWNER_REQUIRED')
        recipe_owner=read_owner(home,pid)
        if recipe_owner['policy']!=client.policy or rec.get('cp07_candidate')!=recipe_owner['sha256']:
            raise RouteError('UFS_RECIPE_OWNER_SCOPE')
        verify_recipe_checkpoint(home,pid,recipe_owner,rec)
        from .cp07_ufs_serial_author import VERSION as SERIAL_AUTHOR_VERSION
        serial_author=recipe_owner.get('ufs_serial_author_version')==SERIAL_AUTHOR_VERSION
    else:
        verify_author_request(raw,None,client.policy)
    task_id='PKG_'+digest({'request_id':rid,'project_id':pid,'request_sha256':rec['request_sha256']})
    from .cp07_screenplay_research import acquire_pack, repair_once
    acquired=False
    if client.acquire_research:
        pack=acquire_pack(client,folder,task_id,raw,rec,notify)
        rec=dict(rec,evidence_sha256=research.hash_obj(pack))
        acquired=True
        if pack['status']=='INSUFFICIENT':
            return dict(rec,state='REVIEW_REQUIRED',validation_error='RESEARCH_INSUFFICIENT')
    else:
        if (folder/'cp07_research_owner.json').exists():
            raise RouteError('RESEARCH_OWNER_REQUIRES_ORIGINAL_POLICY')
        pack=link.load(folder/'research_pack.json')
    link.require(research.hash_obj(pack)==rec['evidence_sha256'],'EVIDENCE_PACK_CHANGED')
    research.validate_pack(pack,m)
    if pack.get('status') not in ('NOT_REQUIRED','EVIDENCE_READY'):
        raise RouteError('SCREENPLAY_RESEARCH_INSUFFICIENT')
    enriched=research.attach(raw,pack)  # validates plan, forced research and request hash
    marker=folder/OWNER
    binding={'schema':'CP07_PREPARED_SCREENPLAY_V1','project_id':pid,'request_id':rid,
             'request_sha256':rec['request_sha256'],'evidence_sha256':rec['evidence_sha256'],
             'policy':client.policy,'auto_fact_repair':client.auto_fact_repair}
    if 'ufs_recipe_plan_sha256' in rec:binding['ufs_recipe_plan_sha256']=rec['ufs_recipe_plan_sha256']
    if serial_author:binding['ufs_serial_author_version']=SERIAL_AUTHOR_VERSION
    if client.draft_context_version is not None:binding['draft_context_version']=client.draft_context_version
    if client.native_output_version is not None:binding['native_output_version']=client.native_output_version
    if client.creative_output_version is not None:binding['creative_output_version']=client.creative_output_version
    receipt=client.core.root/(task_id+'.json')
    enriched_path=folder/'UNIFIED_REQUEST_ENRICHED.zip'
    dispatch=folder/'cp07_screenplay_dispatch.json'
    if marker.exists():
        if link.load(marker)!=binding:
            raise RouteError('SCREENPLAY_OWNER_OR_POLICY_CHANGED_NO_RESEND')
    else:
        allowed={'REQUEST.zip','research_pack.json','cp07_screenplay.lock'}
        if acquired:allowed.update({'cp07_research_owner.json','research_acquisition'})
        if receipt.exists() or any(p.name not in allowed for p in folder.iterdir()):
            raise RouteError('SCREENPLAY_EXISTING_ARTIFACTS_RECONCILE')
        link.save(marker,binding)
    from .cp07_screenplay_collaboration import collaborate, audit_prepared
    collaboration=collaborate(client,folder,task_id,raw,pack,notify,serial_author=True) if serial_author else collaborate(client,folder,task_id,raw,pack,notify)
    if collaboration is not None:
        from .hf16_collaboration import attach_advice
        from .cp07_screenplay_collaboration import AUTHORITY
        enriched=attach_advice(enriched,collaboration,authority=AUTHORITY)
    if enriched_path.exists():
        saved=enriched_path.read_bytes()
        if not same_documents(saved,enriched):
            raise RouteError('SCREENPLAY_ENRICHED_INPUT_CHANGED')
        enriched=saved
    else:
        if dispatch.exists():
            raise RouteError('SCREENPLAY_ENRICHED_INPUT_MISSING_NO_RESEND')
        link.atomic(enriched_path,enriched)
    prompt=compiler(enriched)+'\nENGINE ROLE: The selected AI is responsible for this screenplay. Any workflow reference to GPT as creative specialist means the selected AI here. Do not call other AI, external tools or render media. Follow the exact JSON file-map contract. Tool is the sole intermediary.'
    ctx={'request_identity':{k:m[k] for k in ('project_id','request_id','base_revision')},
         'request_sha256':rec['request_sha256'],'enriched_sha256':link.sha(enriched)}
    claim={'task_id':task_id,'payload_sha256':digest({'context':ctx,'instruction':prompt})}
    if dispatch.exists():
        if link.load(dispatch)!=claim or not receipt.exists():
            raise RouteError('SCREENPLAY_DISPATCH_UNRESOLVED_NO_RESEND')
    elif receipt.exists():
        raise RouteError('SCREENPLAY_ORPHAN_RECEIPT_NO_RESEND')
    else:
        link.save(dispatch,claim)
    policy=client.policy
    notify('Unified AI · hoàn thiện kịch bản V8.6')
    result=client.core.run(task_id,'SCREENPLAY_PACKAGE',ctx,prompt,mode=policy['mode'],
                           enabled_providers=policy['enabled_providers'],priority=policy['priority'])
    provider=link.load(receipt)['provider']
    # Direct adapters may attach measured usage outside the creative file map.
    # Remove only that known metadata field, not any malformed creative fields.
    answer=dict(result)
    usage=answer.pop('_usage',None)
    if usage is not None and (not isinstance(usage,dict) or any(type(v) is not int or v<0 for v in usage.values())):
        raise RouteError('SCREENPLAY_USAGE_METADATA_INVALID')
    data=compiler(enriched,answer)
    dest=folder/'UNIFIED_RESULT.zip'
    if dest.exists():
        if not same_documents(dest.read_bytes(),data,ignore_manifest=True):
            raise RouteError('SCREENPLAY_COMPILER_RESULT_CHANGED')
    else:
        link.atomic(dest,data)
    # Existing local repair and actual import validator; never apply a proposal.
    dest=Path(prepare_import(store,pid,dest,provider,notify))
    check=preflight(store,pid,dest)
    link.save(folder/'PREFLIGHT_UNIFIED.json',check)
    audit={'state':'NOT_RUN_TECHNICAL_PREFLIGHT_FAILED','evidence_sha256':research.hash_obj(pack),
           'result_sha256':link.sha(dest.read_bytes())}
    if check['ok']:
        audit=audit_prepared(client,folder,task_id,dest.read_bytes(),pack,notify)
    repair_report=None
    if check['ok'] and client.auto_fact_repair and audit['state']=='REVIEW_REQUIRED' and audit.get('review',{}).get('unsupported'):
        dest,audit,repair_report=repair_once(store,pid,client,folder,task_id,dest,pack,audit,notify)
    ready=check['ok'] and audit['state'] in ('NOT_REQUIRED','AI_REVIEWED_PASS')
    return dict(rec,state='DRAFT_READY' if ready else 'REVIEW_REQUIRED',
                validation_error='' if ready else (check['error'] if not check['ok'] else 'FACT_AUDIT_REVIEW_REQUIRED'),
                result_path=str(dest),result_sha256=link.sha(dest.read_bytes()),
                creative_provider=provider,routing='CP07_FIX02_P4C2B1',
                research_version=research.SCHEMA,
                fact_audit=audit,collaboration=collaboration,fact_repair=repair_report)
