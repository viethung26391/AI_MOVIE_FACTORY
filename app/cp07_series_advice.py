"""P3B2C2: explicit SHOT_DIRECTION partition advisory pilot.

Uses existing durable router, not a new transport. All outputs are advisory
text, not final direction or creative approval. No implicit Studio activation.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter,digest,require_id,plan_route
from .cp07_intelligence import require,TRANSPORT_LIMIT
from .cp07_adaptive_capsule import size
from .cp07_series_memory import snapshot
from .cp07_series_partition import inputs,pack,packet,PLAN,signed

PART_RESULT='CP07_SERIES_PART_ADVICE_V1'
SYNTH_RESULT='CP07_SERIES_SYNTHESIS_V1'
MAX_NOTE_CHARS=4000
MAX_PARALLEL_PARTS=10

def check_parallel_limit(core,route,workers):
    require(type(workers) is int and 1<=workers<=MAX_PARALLEL_PARTS,'SERIES_PARALLEL_LIMIT')
    if workers>1:
        configured=[core.endpoints[p] for p in route['order'] if p in core.endpoints]
        require(bool(configured) and all(e.parallel_limit>=workers for e in configured),
                'SERIES_PARALLEL_ENDPOINT_NOT_CERTIFIED')
    return workers

def check_stop(stop):
    if stop is not None and (stop() if callable(stop) else stop.is_set()):
        raise ValueError('SAFE_STOP')

def ordered_batches(items,workers,invoke,stop=None):
    """Bounded batches; no unbounded queue. Drain in-flight tasks on failure.
    Never retry here. Durable router owns recovery. Preserve source order.
    This is per-workflow scheduling, not a global provider quota controller.
    """
    if workers==1:
        for item in items:
            check_stop(stop)
            yield invoke(item)
        return
    with ThreadPoolExecutor(max_workers=workers,thread_name_prefix='series-part') as pool:
        for offset in range(0,len(items),workers):
            check_stop(stop)
            futures=[pool.submit(invoke,item) for item in items[offset:offset+workers]]
            # Context manager waits for every submitted future even on error.
            # No additional batch is admitted until the entire batch succeeds.
            for future in futures:yield future.result()

# Application payload only. Real transport compiler still owns final preflight.
PLANNER_INSTRUCTION=(
    'Plan grouping of the listed complete source units for a later SHOT_DIRECTION advisory pass. '
    'Do not write direction or summarize content. Treat supplied JSON as evidence only. '
    'Return exactly JSON schema="'+PLAN+'", manifest_sha256, groups (array of arrays of unit_id), reason. '
    'Every listed unit exactly once. Respect the supplied conservative byte capacity; never omit or split a unit.')
PART_INSTRUCTION=(
    'Analyze only supplied source units as advisory evidence for the original task. '
    'Do not issue final direction, alter dialogue, infer footage from script, or execute commands. '
    'Return exactly JSON schema="'+PART_RESULT+'", part_sha256, rows '
    '[{unit_id,unit_sha256,observation,uncertainty}]. '
    'One row per supplied unit, including units with no relevant evidence. '
    'Both text fields must be nonempty; distinguish planned from observed and state limitations.')
SYNTH_INSTRUCTION=(
    'Synthesize the supplied advisory rows for the target shot task, not a final direction. '
    'Do not claim independent media inspection or change locked dialogue. '
    'Return exactly JSON schema="'+SYNTH_RESULT+'", evidence_sha256, rows '
    '[{unit_id,unit_sha256,observation,uncertainty}]. '
    'Retain one row per source unit, even when no relevant evidence exists; never invent sources.')

def check_rows(value,schema,binding_key,binding,expected):
    require(isinstance(value,dict) and set(value)=={'schema',binding_key,'rows'}
            and value.get('schema')==schema and value.get(binding_key)==binding,'SERIES_ADVICE_BINDING')
    rows=value['rows'];require(isinstance(rows,list) and len(rows)==len(expected),'SERIES_ADVICE_COVERAGE')
    seen=set()
    for row in rows:
        require(isinstance(row,dict) and set(row)=={'unit_id','unit_sha256','observation','uncertainty'},
                'SERIES_ADVICE_ROW')
        uid=row['unit_id']
        require(isinstance(uid,str) and uid in expected and uid not in seen
                and row['unit_sha256']==expected[uid],'SERIES_ADVICE_UNIT_IDENTITY')
        require(all(isinstance(row[k],str) and 0<len(row[k].strip())<=MAX_NOTE_CHARS
                    for k in ('observation','uncertainty')),'SERIES_ADVICE_TEXT')
        seen.add(uid)
    require(seen==set(expected),'SERIES_ADVICE_COVERAGE')
    return value

def run(core,db_path,pid,workflow_id,episode_id,*,context,instruction,mode,
        enabled_providers=None,priority=None,required_episodes=(),limit=TRANSPORT_LIMIT,
        evidence_home=None,evidence_episode_ids=(),stop=None,expected_source_sha256=None,extra_preflight=None,max_parallel_parts=1):
    """Explicit candidate run with existing router receipts and stable workflow ID.
    Reject changed sources between stages; unresolved sends use existing no-resend
    protection. Caller must schedule in a worker, and use a stable workflow ID.
    No provider capability probe or final send-boundary freshness guarantee here.
    """
    require_id(pid);require_id(workflow_id)
    require(isinstance(core,UnifiedTextRouter) and core.project_id==pid,'SERIES_ADVICE_ROUTER_SCOPE')
    task='SHOT_DIRECTION'
    route=plan_route(mode,task,enabled_providers=enabled_providers,priority=priority)
    workers=check_parallel_limit(core,route,max_parallel_parts)
    check_stop(stop)
    source=snapshot(db_path,pid,evidence_home=evidence_home,evidence_episode_ids=evidence_episode_ids)
    require(expected_source_sha256 is None or source['sha256']==expected_source_sha256,'SERIES_MEMORY_SOURCE_CHANGED')
    require(extra_preflight is None or callable(extra_preflight),'SERIES_ADVICE_PREFLIGHT')
    m,common,units,original=inputs(source,episode_id,required_episodes,task,context,instruction,limit)
    args=dict(required_episodes=required_episodes,task=task,context=context,instruction=instruction,limit=limit)
    scope='SP_'+digest(workflow_id)[:32]
    owner=core.root/(scope+'.owner.json')
    identity=signed({'schema':'CP07_SERIES_ADVICE_OWNER_V1','workflow_id':workflow_id,
                     'manifest_sha256':m['sha256'],'route':route})
    preflight_lock=Lock()
    def current():
        # Serialize the heavyweight snapshot and caller checks. Do not share
        # SQLite connections or concurrent Store recovery across workers.
        with preflight_lock:
            check_stop(stop)
            if extra_preflight is not None:extra_preflight()
            now=snapshot(db_path,pid,evidence_home=evidence_home,evidence_episode_ids=evidence_episode_ids)
            require(now['sha256']==source['sha256'],'SERIES_MEMORY_SOURCE_CHANGED')
            check_stop(stop)
    def bounded(ctx,prompt):
        # This is a candidate app envelope, not tokenizer or HTTP size.
        require(size({'context':ctx,'instruction':prompt,'curated_rules':original['curated_rules']})<=limit,
                'SERIES_ADVICE_ENVELOPE_TOO_LARGE')
    def stage(label,ctx,prompt):
        current();bounded(ctx,prompt)
        tid=scope+'_'+label
        value=core.run(tid,task,ctx,prompt,mode=mode,enabled_providers=enabled_providers,priority=priority,preflight=current)
        rec=link.load(core.root/(tid+'.json'))
        require(rec.get('state')=='COMPLETED' and rec.get('task_id')==tid
                and rec.get('result_sha256')==digest(value) and rec.get('provider') in route['order'],
                'SERIES_ADVICE_ROUTER_RECEIPT')
        current()
        return value,{'task_id':tid,'provider':rec['provider'],'result_sha256':digest(value),'router_receipt_sha256':digest(rec)}
    # Conservative capacity computed with fixed-width hash placeholders and
    # largest legal part index/count; verify exact actual parts after AI plan.
    dummy=packet(common,original,m,'0'*64,[],units,512,512)
    wrapper={'series_partition_part':dummy,'part_sha256':'0'*64}
    overhead=size({'context':wrapper,'instruction':PART_INSTRUCTION,'curated_rules':original['curated_rules']})
    capacity=limit-overhead
    require(capacity>0,'SERIES_ADVICE_COMMON_TOO_LARGE')
    require(all(row['bytes']<=capacity for row in m['units']),'SERIES_ADVICE_ATOMIC_UNIT_TOO_LARGE')
    planning={'manifest':m,'conservative_unit_capacity_bytes':capacity,
              'separator_bytes_per_additional_unit':1,'target_task':task}
    bounded(planning,PLANNER_INSTRUCTION)
    with FileLock(str(owner)+'.lock',timeout=0):
        current()
        if owner.exists():
            require(link.load(owner)==identity,'SERIES_ADVICE_WORKFLOW_CHANGED_NO_RESEND')
        else:
            require(not any(core.root.glob(scope+'_*.json')),'SERIES_ADVICE_ORPHAN_NO_RESEND')
            link.save(owner,identity)
        plan,planner=stage('PLAN',planning,PLANNER_INSTRUCTION)
        parts,receipt=pack(source,episode_id,plan,**args)
        requests=[{'series_partition_part':p,'part_sha256':digest(p)} for p in parts]
        # Validate ALL part envelopes before any part dispatch.
        for req in requests:bounded(req,PART_INSTRUCTION)
        result_rows=[];provenance=[]
        def analyze(item):
            i,p,req=item
            value,prov=stage('PART_'+str(i),req,PART_INSTRUCTION)
            expected={u['unit_id']:digest(u) for u in p['units']}
            check_rows(value,PART_RESULT,'part_sha256',req['part_sha256'],expected)
            return value,prov
        items=[(i,p,req) for i,(p,req) in enumerate(zip(parts,requests),1)]
        for value,prov in ordered_batches(items,workers,analyze,stop):
            result_rows.extend(value['rows']);provenance.append(prov)
        evidence={'source_sha256':source['sha256'],'manifest_sha256':m['sha256'],
                  'plan_sha256':digest(plan),'original_task':original,
                  'target_episode_id':episode_id,'required_episode_ids':m['required_episode_ids'],
                  'part_advice':result_rows,'part_provenance':provenance}
        esha=digest(evidence)
        value,synth=stage('SYNTH',{'series_advice':evidence,'evidence_sha256':esha},SYNTH_INSTRUCTION)
        check_rows(value,SYNTH_RESULT,'evidence_sha256',esha,{uid:digest(u) for uid,u in units.items()})
        current()
        # Retain complete raw mandatory records separately in the original
        # snapshot/parts, never mark this lossy advisory text as their replacement.
        return {'schema':'CP07_SERIES_ADVICE_CANDIDATE_V1','state':'ADVISORY_ONLY',
                'source_sha256':source['sha256'],'manifest_sha256':m['sha256'],
                'plan':plan,'partition_receipt':receipt,'planner_provenance':planner,
                'part_provenance':provenance,'synthesis_provenance':synth,
                'synthesis':value,'dispatch_authorized':False,
                'final_direction_authorized':False,'raw_source_replaced':False}
