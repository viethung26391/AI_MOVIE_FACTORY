"""A3C3A: explicit offline pilot from verified independent Markdown to V8.6.
No network or AI dispatch, no live Studio activation, no import or approval.
Only a fresh prepared request is eligible; refused/unknown histories must not
be converted into another request through this path.
"""
import io,json,tempfile,zipfile
from pathlib import Path
from . import gpt_gateway_link as link,hf16_research as research
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_markdown_draft_bridge import build_draft
from .hf16_muse_screenplay import compiler
from .hf16_collaboration import attach_advice
from .cp07_screenplay_collaboration import AUTHORITY
from .hf10_repair import preflight
from .cp07_studio_candidate import owner_path,current_path

VERSION='CP07_CREATIVE_PACKAGE_PREVIEW_V1'

def request_scope(raw):
    m=link.inspect(raw,'REQUEST')
    identity={k:m[k] for k in ('project_id','request_id','base_revision')}
    identity['request_sha256']=link.sha(raw)
    return identity

def source_marker(raw):
    """For independently authored, explicitly scoped future draft requests."""
    return 'CP07_CREATIVE_SOURCE_'+digest(request_scope(raw))

def check_scope(store,rec):
    pid=require_id(rec['project_id']);rid=require_id(rec['request_id'])
    home=Path(store.path.parent).resolve()
    folder=home/'hf16'/pid/'prepared_screenplay_pilot'/rid
    path=Path(rec['request_path']).absolute()
    if path!=folder/'REQUEST.zip' or path.resolve()!=path or not path.is_file():
        raise RouteError('CREATIVE_PACKAGE_SCOPE')
    if rec.get('terminal_refusal') or rec.get('state') not in (None,'CP07_PENDING') or any(rec.get(k) for k in ('job_id','result_path','gateway_id')):
        raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    # No adoption of an old Studio candidate, even if its current UI is empty.
    if owner_path(home,pid).exists() or current_path(home,pid).exists():
        raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    if any((folder/n).exists() for n in ('cp07_screenplay_owner.json','cp07_research_owner.json','cp07_screenplay_dispatch.json')):
        raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    if set(p.name for p in folder.iterdir())!={'REQUEST.zip','research_pack.json'}:
        raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    for root in (home/'hf16'/pid,home/'hf15'/pid,home/'ai_exchanges'/pid,home/'gpt2api_link'/pid,home/'fix01j'/pid):
        if root.is_symlink():raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
        if root.exists():
            for p in root.rglob('*'):
                if p.is_symlink() or (p.is_file() and p not in (path,folder/'research_pack.json')):
                    raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    raw=path.read_bytes();scope=request_scope(raw)
    if any(rec.get(k)!=v for k,v in scope.items()):
        raise RouteError('CREATIVE_PACKAGE_REQUEST_CHANGED')
    proj=store.project(pid)
    if (not proj or proj['revision']!=scope['base_revision'] or store.proposals(pid)
        or store.jobs(pid) or store.scenes(pid) or store.shots(pid)
        or store.characters(pid) or store.environments(pid) or store.assets(pid)):
        raise RouteError('CREATIVE_PACKAGE_PROJECT_CHANGED')
    rows=store.many('SELECT request_id,base_revision,task_type FROM package_requests WHERE project_id=?',(pid,))
    if (len(rows)!=1 or rows[0]['request_id']!=rid or rows[0]['base_revision']!=scope['base_revision']
        or rows[0]['task_type']!='PRODUCTION_PACKAGE'):
        raise RouteError('CREATIVE_PACKAGE_REQUEST_HISTORY')
    for table in ('ai_exchanges','approvals','native_slots','native_attempts'):
        if store.one('SELECT 1 AS present FROM '+table+' WHERE project_id=? LIMIT 1',(pid,)):
            raise RouteError('CREATIVE_PACKAGE_EXISTING_EXECUTION')
    pack=link.load(folder/'research_pack.json')
    if research.hash_obj(pack)!=rec.get('evidence_sha256'):raise RouteError('CREATIVE_PACKAGE_EVIDENCE_CHANGED')
    research.validate_pack(pack,link.inspect(raw,'REQUEST'))
    if pack['status'] not in ('NOT_REQUIRED','EVIDENCE_READY'):
        raise RouteError('CREATIVE_PACKAGE_RESEARCH_REQUIRED')
    return raw,scope,pack

def prepare(store,rec,source_request,source_receipt,mapping):
    raw,scope,pack=check_scope(store,rec)
    # The source claim must have been authored for this exact original request.
    # This is a local scope marker, not a signature or proof of semantic identity.
    if not isinstance(source_request.get('prompt'),str) or source_request['prompt'].count(source_marker(raw))!=1:
        raise RouteError('CREATIVE_PACKAGE_SOURCE_SCOPE')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        task=json.loads(z.read('task.json'))
    scene_scope=task.get('scope_scenes')
    if scene_scope==[]:scene_scope=None
    draft,proof=build_draft(source_request,source_receipt,mapping,scope_scenes=scene_scope)
    collaboration={'mode':'PRO','status':'MAPPED_REFERENCE_NOT_APPROVED',
        'pipeline':VERSION,'draft_provider':'MUSE','gpt_draft':draft,'muse_proposal':[],
        'source_mapping':proof,
        'final_authority':'Selected creative specialist reviews source draft, facts and user locks. No scene consultation or creative equivalence has been certified.'}
    enriched=attach_advice(research.attach(raw,pack),collaboration,authority=AUTHORITY)
    body={'schema':VERSION,**scope,'evidence_sha256':research.hash_obj(pack),
        'source_job_id':source_request['id'],'mapping_proof':proof,
        'status':'PREVIEW_CONTEXT_NOT_APPROVED'}
    # Use stable member hashes, not ZIP container timestamps, to bind the next step.
    with zipfile.ZipFile(io.BytesIO(enriched)) as z:
        body['document_hashes']={n:link.sha(z.read(n)) for n in sorted(z.namelist()) if n!='manifest.json'}
    context_sha=digest(body)
    return enriched,dict(body,sha256=context_sha),compiler(enriched)

def compile_preview(store,rec,source_request,source_receipt,mapping,answer):
    enriched,context,_=prepare(store,rec,source_request,source_receipt,mapping)
    if (not isinstance(answer,dict) or set(answer)!={'context_sha256','filemap'}
        or answer['context_sha256']!=context['sha256']
        or not isinstance(answer['filemap'],dict)):
        raise RouteError('CREATIVE_PACKAGE_CONTEXT_MISMATCH')
    data=compiler(enriched,answer['filemap'])
    m=link.inspect(data,'PRODUCTION_PACKAGE')
    if any(m[k]!=context[k] for k in ('project_id','request_id','base_revision')):
        raise RouteError('CREATIVE_PACKAGE_RESULT_SCOPE')
    # Existing preflight rehearses import on an isolated SQLite clone.
    # Do not run prepare_import: it can write repair events into the original DB.
    from .workspace_paths import runtime_directory
    with tempfile.TemporaryDirectory(prefix='cp07_creative_preview_',dir=runtime_directory()) as tmp:
        path=Path(tmp)/'PREVIEW.zip';path.write_bytes(data)
        check=preflight(store,context['project_id'],path)
    report={'schema':VERSION,'context_sha256':context['sha256'],'filemap_sha256':digest(answer['filemap']),
        'result_sha256':link.sha(data),'preflight':check,
        'status':'TECHNICAL_PREFLIGHT_PASS_NOT_APPROVED' if check['ok'] else 'TECHNICAL_PREFLIGHT_FAILED',
        'creative_equivalence':'NOT_VERIFIED','fact_audit':'NOT_RUN',
        'production_authorized':False,'import_authorized':False}
    return data,dict(report,sha256=digest(report))
