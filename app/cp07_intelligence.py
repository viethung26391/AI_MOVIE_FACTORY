"""FIX04 P1: deterministic, auditable task intelligence preview.

This layer describes requested reasoning and reference budget, not creative
quality, provider support, tokenizer counts or a paid dispatch decision.
All provider/model choices remain bounded by the approved production mode.
No silent model/effort substitution; measured capability selection is P2.
"""
from .cp07_unified_router import RouteError,plan_route,digest
from .cp07_production_policy import normalize
from .hf16_ai_router import TASK_CAPABILITIES

SCHEMA='CP07_INTELLIGENCE_PLAN_V1'
LEVELS=('low','medium','high')
# task: reasoning target, task family, optional reference bytes.
# Mandatory context is never counted as optional reference material.
PROFILES={
    'SCREENPLAY':('high','CREATIVE',512000),
    # Both UFS tasks already carry exact scoped input; avoid a second capsule.
    'UFS_CONCEPT_SELECTION':('high','CREATIVE',0),
    'UFS_PUBLICATION_COPY':('medium','CREATIVE',0),
    'SCREENPLAY_PACKAGE':('high','CREATIVE',0), # already carries workflow/capsule
    # Native author, source mapping and staged package planning.
    # Their explicit task envelopes already contain the scoped reference data.
    'SCREENPLAY_MARKDOWN':('high','CREATIVE',0),
    'SCREENPLAY_MAP':('medium','CREATIVE_REVIEW',0),
    'PACKAGE_MASTER_PLAN':('high','DIRECTING',0),
    'PACKAGE_SCENE_DIRECTION':('high','DIRECTING',0),
    'PACKAGE_DOCUMENTS':('medium','DIRECTING',0),
    'SCENE_CONSULTATION':('high','CREATIVE',256000),
    'SCRIPT_DOCTOR':('high','CREATIVE_REVIEW',384000),
    'SCREENPLAY_REVISION':('high','CREATIVE',512000),
    'FACT_AUDIT':('high','FACT_EVIDENCE',0),
    'RESEARCH_PLAN':('medium','FACT_EVIDENCE',0),
    'FACT_CHECK':('high','FACT_EVIDENCE',0),
    'FACT_REPAIR':('medium','FACT_EVIDENCE',0),
    'MASTER_REFERENCE_PLAN':('high','DIRECTING',68000),
    'SHOT_DIRECTION':('high','DIRECTING',128000),
    'DIRECTION_FIX':('high','DIRECTING',64000),
    'MUSIC_SPOTTING':('medium','POSTPRODUCTION',64000),
    'MIX_GAIN':('medium','POSTPRODUCTION',32000),
    'PICTURE_REVIEW':('high','POSTPRODUCTION',128000),
    'FINAL_REVIEW':('high','POSTPRODUCTION',128000),
    'SCRIPT':('high','CREATIVE',512000),
    'TEXT':('high','UNCLASSIFIED',68000),
    'REVIEW':('high','CREATIVE_REVIEW',128000),
}
# Technical classification only. These are not automatically authorized AI
# tasks; existing local normalizers remain local.
TECHNICAL_LOW={'JSON_NORMALIZE','FORMAT_REPAIR','EXTRACT','CLASSIFY_GENRE'}
TRANSPORT_LIMIT=1400000
REFERENCE_LIMIT=1024000

def require(ok,code):
    if not ok:raise RouteError(code)

def profile(task):
    require(isinstance(task,str) and bool(task),'INTELLIGENCE_TASK_INVALID')
    task=task.upper()
    if task in TECHNICAL_LOW:
        return {'task':task,'family':'TECHNICAL','target_reasoning':'low',
                'reference_bytes':0,'dispatch_authorized':False}
    if task in PROFILES:
        effort,family,budget=PROFILES[task]
        return {'task':task,'family':family,'target_reasoning':effort,
                'reference_bytes':budget,'dispatch_authorized':False}
    cap=TASK_CAPABILITIES.get(task)
    require(cap is not None,'UNKNOWN_TASK_CAPABILITY')
    require(cap['kind']!='TEXT','INTELLIGENCE_PROFILE_MISSING')
    return {'task':task,'family':cap['kind'],'target_reasoning':None,
            'reference_bytes':0,'dispatch_authorized':False}

def preview(policy,task,models,*,reasoning='AUTO SMART',mandatory_bytes=0,
            reference_cap=REFERENCE_LIMIT):
    """Pure preview. Exact configured model per selected text provider.
    No scoring by brand or unverified model capability; priority retained.
    """
    policy=normalize(**policy)
    p=profile(task)
    require(p['task'] not in TECHNICAL_LOW,'TECHNICAL_TASK_NOT_ROUTER_AUTHORIZED')
    require(reasoning=='AUTO SMART' or reasoning in LEVELS,'INTELLIGENCE_REASONING_INVALID')
    require(type(mandatory_bytes) is int and mandatory_bytes>=0,'INTELLIGENCE_BYTES_INVALID')
    require(type(reference_cap) is int and 0<=reference_cap<=REFERENCE_LIMIT,'INTELLIGENCE_REFERENCE_CAP')
    allowed=set(policy['enabled_providers'])
    require(isinstance(models,dict) and set(models)==allowed,'INTELLIGENCE_MODEL_SELECTION')
    require(all(isinstance(m,str) and 0<len(m)<=200 and m.strip()==m and not any(ord(c)<32 for c in m)
                for m in models.values()),'INTELLIGENCE_MODEL_INVALID')
    cap=TASK_CAPABILITIES.get(p['task'],{'kind':'TEXT','providers':allowed})
    priority=[x for x in policy['priority'] if x in cap['providers']] if cap['kind']=='TEXT' else None
    route=plan_route(policy['mode'],p['task'],enabled_providers=policy['enabled_providers'],priority=priority)
    effort=p['target_reasoning'] if reasoning=='AUTO SMART' else reasoning
    if route['kind']!='TEXT':
        effort=None;optional=0;state='PREVIEW_NON_TEXT'
    else:
        # Conservative overhead for JSON escaping and receipt/envelope metadata.
        # Exact serialization must be checked before dispatch.
        optional=min(p['reference_bytes'],reference_cap,max(0,(TRANSPORT_LIMIT-mandatory_bytes-16000)//2))
        state='PREVIEW_ONLY' if mandatory_bytes<TRANSPORT_LIMIT else 'MANDATORY_CONTEXT_TOO_LARGE'
    rows=[]
    for provider in route['order']:
        rows.append({'provider':provider,'model':models.get(provider),
                     'requested_reasoning':effort,
                     'reasoning_support':'UNVERIFIED' if effort is not None else 'NOT_APPLICABLE'})
    body={'schema':SCHEMA,'state':state,'policy':policy,'route':route,'family':p['family'],
          'reasoning_policy':reasoning,'requested_reasoning':effort,
          'candidates':rows,'mandatory_bytes':mandatory_bytes,'optional_reference_budget_bytes':optional,
          'transport_limit_bytes':TRANSPORT_LIMIT if route['kind']=='TEXT' else None,
          'capability_source':'NOT_VERIFIED','dispatch_authorized':False,
          'mandatory_context_may_be_truncated':False}
    return dict(body,sha256=digest(body))
