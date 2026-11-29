"""FIX04 P2A: evidence-gated model recommendation, no dispatch.

The caller supplies explicitly authorized model/connection identities,
task-specific acceptance records and recent local capacity observations.
An acceptance record is NOT independently verified by this module. A health
probe, marketing context window or model name is not a task acceptance.
Do not infer artistic quality, support for an effort knob or upstream quota.
"""
from .cp07_intelligence import profile,LEVELS,TRANSPORT_LIMIT,require
from .cp07_production_policy import normalize
from .cp07_unified_router import plan_route,require_id,digest
from .hf16_ai_router import TASK_CAPABILITIES
from .gpt_gateway_link import SHA

SCHEMA='CP07_MODEL_SELECTION_V1'
EVIDENCE_MAX_AGE=30*86400
AVAILABILITY_MAX_AGE=15
STATES={'READY','BUSY','UNVERIFIED','DISABLED','REVOKED','QUOTA_EXHAUSTED','COOLDOWN','UNKNOWN','NOT_CONFIGURED'}
IDENTITY={'provider','model_id','connection_id'}

def identity(row):
    require(isinstance(row,dict) and IDENTITY<=set(row),'MODEL_IDENTITY_REQUIRED')
    p=row['provider'];m=row['model_id'];cid=require_id(row['connection_id'])
    require(p in ('GPT','CLAUDE','GEMINI','MUSE'),'MODEL_PROVIDER_INVALID')
    require(isinstance(m,str) and 0<len(m)<=200 and m.strip()==m and
            all(32<=ord(c)<127 for c in m),'MODEL_ID_INVALID')
    return p,m,cid

def stamp(v):
    return type(v) is int and 0<=v<10**11

def age_ok(value,now,limit):
    return stamp(value) and 0<=now-value<=limit

def capacity(v,upper):
    return type(v) is int and 0<v<=upper

def acceptance(row):
    fields=IDENTITY|{'task','source','observed_at','input_bytes','output_budget_tokens',
                     'requested_reasoning','applied_reasoning','evidence_sha256'}
    require(isinstance(row,dict) and set(row)==fields,'MODEL_ACCEPTANCE_SCHEMA')
    key=identity(row)
    require(row['source'] in ('LIVE_TASK_ACCEPTANCE','OFFLINE_FIXTURE','HEALTH_ONLY','DOCUMENTED_ONLY'),
            'MODEL_ACCEPTANCE_SOURCE')
    require(isinstance(row['task'],str) and row['task']==row['task'].upper(),'MODEL_ACCEPTANCE_TASK')
    require(profile(row['task'])['target_reasoning'] is not None,'MODEL_ACCEPTANCE_TEXT_ONLY')
    require(stamp(row['observed_at']) and capacity(row['input_bytes'],TRANSPORT_LIMIT) and
            capacity(row['output_budget_tokens'],10**9),'MODEL_ACCEPTANCE_BUDGET')
    require(row['requested_reasoning'] in LEVELS and
            row['applied_reasoning'] in (*LEVELS,'PROVIDER_MANAGED'),'MODEL_ACCEPTANCE_REASONING')
    require(isinstance(row['evidence_sha256'],str) and SHA.fullmatch(row['evidence_sha256']),
            'MODEL_ACCEPTANCE_EVIDENCE_ID')
    return key

def observation(row):
    fields=IDENTITY|{'state','observed_at','local_capacity'}
    require(isinstance(row,dict) and set(row)==fields,'MODEL_AVAILABILITY_SCHEMA')
    key=identity(row)
    require(row['state'] in STATES and stamp(row['observed_at']) and
            type(row['local_capacity']) is bool,'MODEL_AVAILABILITY_INVALID')
    return key

def recommend(policy,task,approved,acceptances,availability,*,now,input_bytes,output_budget_tokens,
              reasoning='AUTO SMART',allow_managed=(),task_priority=None):
    """Recommend a single eligible text route from explicit approved candidates.

    input_bytes must be the measured serialized mandatory outbound envelope
    for the planned request, not source video bytes or an advertised context
    window. P4 must remeasure the complete envelope including optional skills.
    output_budget_tokens is the requested cap tested in acceptance, not a claim
    that the model produced that many tokens. A record only applies to its
    exact provider/model/connection/task. No extrapolation to different tasks.
    """
    policy=normalize(**policy);task=profile(task)['task']
    require(profile(task)['target_reasoning'] is not None,'MODEL_SELECTION_TEXT_ONLY')
    require(reasoning=='AUTO SMART' or reasoning in LEVELS,'INTELLIGENCE_REASONING_INVALID')
    require(stamp(now) and capacity(input_bytes,10**9) and capacity(output_budget_tokens,10**9),
            'MODEL_SELECTION_BUDGET')
    allowed=set(policy['enabled_providers'])
    require(isinstance(approved,dict) and set(approved)==allowed,'MODEL_APPROVED_SCOPE')
    require(isinstance(allow_managed,(list,tuple,set)) and set(allow_managed)<=allowed,'MODEL_MANAGED_SCOPE')
    # Explicit manual effort is never substituted with provider-managed.
    require(reasoning=='AUTO SMART' or not allow_managed,'MODEL_MANUAL_REASONING_NO_SUBSTITUTION')
    wanted=profile(task)['target_reasoning'] if reasoning=='AUTO SMART' else reasoning
    capable=TASK_CAPABILITIES.get(task,{'kind':'TEXT','providers':allowed})
    priority=[p for p in policy['priority'] if p in capable['providers']]
    if task_priority is not None:
        require(policy['mode']=='AUTO SMART PRO','MODEL_TASK_PRIORITY_AUTO_ONLY')
        require(isinstance(task_priority,(list,tuple)) and len(task_priority)==len(priority) and
                set(task_priority)==set(priority),'MODEL_TASK_PRIORITY_INVALID')
        priority=list(task_priority)
    route=plan_route(policy['mode'],task,enabled_providers=policy['enabled_providers'],priority=priority)
    require(route['kind']=='TEXT','MODEL_SELECTION_TEXT_ONLY')
    choices={}
    seen=set()
    for p,rows in approved.items():
        require(isinstance(rows,(list,tuple)) and len(rows)<=128,'MODEL_APPROVED_LIST')
        choices[p]=[]
        for row in rows:
            require(isinstance(row,dict) and set(row)==IDENTITY,'MODEL_APPROVED_SCHEMA')
            key=identity(row)
            require(key[0]==p and key not in seen,'MODEL_APPROVED_IDENTITY')
            seen.add(key);choices[p].append(key)
    require(isinstance(acceptances,(list,tuple)) and len(acceptances)<=10000,'MODEL_ACCEPTANCE_LIST')
    require(isinstance(availability,(list,tuple)) and len(availability)<=512,'MODEL_AVAILABILITY_LIST')
    evidence={}
    for row in acceptances:
        key=acceptance(row)
        # Supplied evidence for other authorized models or tasks can coexist.
        if key in seen:evidence.setdefault(key,[]).append(row)
    observed={}
    for row in availability:
        key=observation(row)
        require(key not in observed,'MODEL_AVAILABILITY_DUPLICATE')
        observed[key]=row
    rows=[];selected=None
    for p in route['order']:
        if not choices[p]:
            rows.append({'provider':p,'model_id':None,'connection_id':None,'state':'NOT_CONFIGURED'})
        for key in choices[p]:
            _,model,cid=key
            r={'provider':p,'model_id':model,'connection_id':cid}
            avail=observed.get(key)
            ev=[x for x in evidence.get(key,[]) if x['task']==task and
                x['source']=='LIVE_TASK_ACCEPTANCE' and age_ok(x['observed_at'],now,EVIDENCE_MAX_AGE)]
            fits=[x for x in ev if x['input_bytes']>=input_bytes and
                  x['output_budget_tokens']>=output_budget_tokens]
            exact=[x for x in fits if x['requested_reasoning']==wanted and x['applied_reasoning']==wanted]
            managed=[x for x in fits if x['requested_reasoning']==wanted and
                     x['applied_reasoning']=='PROVIDER_MANAGED' and p in allow_managed]
            chosen=None
            if input_bytes>=TRANSPORT_LIMIT:state='MANDATORY_CONTEXT_TOO_LARGE'
            elif not ev:state='TASK_EVIDENCE_MISSING_OR_STALE'
            elif not fits:state='TESTED_BUDGET_INSUFFICIENT'
            elif not (exact or managed):state='REASONING_NOT_VERIFIED'
            elif avail is None or not age_ok(avail['observed_at'],now,AVAILABILITY_MAX_AGE):
                state='AVAILABILITY_MISSING_OR_STALE'
            elif avail['state']!='READY' or not avail['local_capacity']:state='NOT_READY_OR_NO_LOCAL_CAPACITY'
            else:
                state='ELIGIBLE'
                # Prefer exact requested effort evidence within the same
                # authorized candidate; never rank artistic ability by size.
                chosen=max(exact or managed,key=lambda x:(x['observed_at'],x['evidence_sha256']))
                r.update(evidence_sha256=chosen['evidence_sha256'],evidence_observed_at=chosen['observed_at'],
                         applied_reasoning=chosen['applied_reasoning'],availability_observed_at=avail['observed_at'])
            r['state']=state;rows.append(r)
            if selected is None and state=='ELIGIBLE':selected=dict(r)
    body={'schema':SCHEMA,'policy':policy,'route':route,'requested_reasoning':wanted,
          'input_bytes':input_bytes,'output_budget_tokens':output_budget_tokens,'as_of':now,
          'candidates':rows,'selected':selected,
          'state':'RECOMMENDATION_ONLY' if selected else 'NO_EVIDENCED_CANDIDATE',
          'source':'CALLER_SUPPLIED_ACCEPTANCE_AND_LOCAL_AVAILABILITY_NOT_INDEPENDENTLY_VERIFIED',
          'dispatch_authorized':False,'upstream_quota_verified':False}
    return dict(body,sha256=digest(body))
