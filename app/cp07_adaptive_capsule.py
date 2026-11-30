"""FIX04 P3A: task-scoped existing skill library with exact app-envelope budget.

No new skill cache, no remote execution or creative rewriting. The caller's
mandatory context, instruction and curated rules are retained intact. Only
optional whole references may be omitted. This is a local canonical JSON
byte limit, not an HTTP payload size, tokenizer count or model capability.
Runtime integration and cross-episode context are subsequent checkpoints.
"""
from copy import deepcopy
from . import hf16_rules,hf16_skill_pro
from .cp07_intelligence import profile,TRANSPORT_LIMIT,REFERENCE_LIMIT,require
from .cp07_unified_router import digest,require_id
from .hf16_ai_router import authorize_task

SCHEMA='CP07_ADAPTIVE_CAPSULE_V1'
CONSUMERS={'GPT':'GPT','CLAUDE':'CLAUDE','GEMINI':'GEMINI','MUSE':'MUSE_TEXT_ADVISORY'}

def size(value):
    return len(hf16_rules.canonical(value).encode('utf-8'))

def validate_refs(cap):
    require(isinstance(cap,dict) and isinstance(cap.get('references'),list),'CAPSULE_SCHEMA')
    ids=set()
    for r in cap['references']:
        require(isinstance(r,dict) and isinstance(r.get('id'),str) and bool(r['id']) and r['id'] not in ids and
                isinstance(r.get('text'),str) and bool(r['text'].strip()),'CAPSULE_REFERENCE_SCHEMA')
        require(hf16_rules.hashlib.sha256(r['text'].encode()).hexdigest()==r.get('text_sha256'),
                'CAPSULE_REFERENCE_HASH')
        ids.add(r['id'])

def selected_capsule(original,refs,removed):
    """Keep legacy metadata consistent with the references actually included."""
    cap=deepcopy(original);cap['references']=refs
    ids={r['id'] for r in refs}
    if isinstance(cap.get('user_skill_selection'),list):
        cap['user_skill_selection']=[x for x in cap['user_skill_selection'] if x in ids]
    upstream_count=0
    for row in cap.get('upstream',[]):
        files=row.get('files',[])
        row['files']=[x for x in files if x in ids]
        upstream_count+=len(row['files'])
        if files and not row['files']:row['reason']='Not included in final serialized envelope'
    if isinstance(cap.get('retrieval'),dict):
        rec=cap['retrieval'];rec['selected_sections']=upstream_count
        rec['final_envelope_omitted']=sum(1 for x in removed if x['id'].startswith('github_skills/'))
    cap['text_bytes']=sum(len(r['text'].encode()) for r in refs)
    cap['estimated_text_tokens']=(cap['text_bytes']+3)//4
    cap['final_envelope_omitted']=len(removed)
    return cap

def build(home,pid,task,context,instruction,*,provider,mode,enabled_providers=None,
          envelope_limit=TRANSPORT_LIMIT,reference_cap=REFERENCE_LIMIT):
    """Return immutable-by-digest candidate body plus metadata-only receipt.

    envelope_limit must be chosen by caller from conservative local transport
    limits and tested capability. The result never authorizes sending.
    Existing SCREENPLAY_PACKAGE already carries its workflow and skill kit.
    """
    require_id(pid)
    require(provider in CONSUMERS,'CAPSULE_PROVIDER')
    require(isinstance(task,str) and isinstance(context,dict) and isinstance(instruction,str),'CAPSULE_INPUT')
    task=task.upper();p=profile(task)
    require(p['target_reasoning'] is not None,'CAPSULE_TEXT_ONLY')
    authorize_task(mode,task,provider,enabled_providers=enabled_providers)
    require(type(envelope_limit) is int and 1<=envelope_limit<=TRANSPORT_LIMIT,'CAPSULE_ENVELOPE_LIMIT')
    require(type(reference_cap) is int and 0<=reference_cap<=REFERENCE_LIMIT,'CAPSULE_REFERENCE_CAP')
    if provider=='GEMINI':
        from .ai_provider_adapters import GeminiTextAdapter
        GeminiTextAdapter._text_only(context)
    mandatory={'instruction':instruction,'context':deepcopy(context),'curated_rules':hf16_rules.route(task)}
    base=size(mandatory)
    require(base<=envelope_limit,'CAPSULE_MANDATORY_CONTEXT_TOO_LARGE')
    budget=min(p['reference_bytes'],reference_cap,envelope_limit-base)
    body=dict(mandatory);refs=[];removed=[];reason='NO_OPTIONAL_BUDGET'
    if budget>0:
        original=hf16_skill_pro.capsule(task,home,budget=budget,context={'task_context':context,'instruction':instruction},
                        consumer=CONSUMERS[provider],project_id=pid,strict_roles=True)
        validate_refs(original)
        hashes=set()
        for r in original['references']:
            h=r['text_sha256']
            if h in hashes:removed.append({'id':r['id'],'reason':'DUPLICATE_TEXT_SHA256'})
            else:hashes.add(h);refs.append(deepcopy(r))
        # Preserve existing priority order: kit / supplied specialist / ranked
        # references. Drop only the lowest-priority whole reference when over.
        while refs:
            candidate=dict(mandatory,skill_reference_data=selected_capsule(original,refs,removed))
            total=size(candidate)
            if total<=envelope_limit and total-base<=budget:
                body=candidate;break
            removed.append({'id':refs.pop()['id'],'reason':'SERIALIZED_ENVELOPE_BUDGET'})
        reason='REFERENCES_INCLUDED' if refs else 'NO_REFERENCE_FITS_OR_SELECTED'
    elif task=='SCREENPLAY_PACKAGE':reason='PACKAGE_ALREADY_CONTAINS_CAPSULE'
    final=size(body)
    require(final<=envelope_limit and final-base<=budget,'CAPSULE_FINAL_BUDGET')
    if provider=='GEMINI':GeminiTextAdapter._text_only(body)
    rec={'schema':SCHEMA,'project_id':pid,'task':task,'provider':provider,'mode':mode,
         'mandatory_sha256':digest(mandatory),'body_sha256':digest(body),
         'mandatory_bytes':base,'body_bytes':final,'optional_bytes':final-base,
         'optional_budget_bytes':budget,'envelope_limit_bytes':envelope_limit,
         'reference_state':reason,'references':[{'id':r['id'],'text_sha256':r['text_sha256'],
                 'text_bytes':len(r['text'].encode())} for r in refs],
         'omitted_after_retrieval':removed,'dispatch_authorized':False,
         'size_basis':'CANONICAL_APP_JSON_NOT_HTTP_OR_TOKENS'}
    return body,dict(rec,sha256=digest(rec))
