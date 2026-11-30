"""P3B2C1: lossless mandatory series context partition candidates.

Tool verifies coverage, identity and canonical application JSON byte budgets.
A supplied grouping is not proof of AI approval. No dispatch, no creative
summary, no final direction, no mutation of Studio or the original snapshot.
"""
from copy import deepcopy
from . import hf16_rules
from .cp07_intelligence import require,TRANSPORT_LIMIT,profile
from .cp07_unified_router import digest,require_id
from .cp07_adaptive_capsule import size
from .cp07_series_memory import verify,snapshot,previous_episode
from .storage import re_episode

MANIFEST='CP07_SERIES_PARTITION_MANIFEST_V1'
PLAN='CP07_SERIES_PARTITION_PLAN_V1'
PART='CP07_SERIES_PARTITION_PART_V1'
MAX_PARTS=512
MAX_UNITS=20000
KEY='series_partition'

def signed(value):
    return dict(value,sha256=digest(value))

def inputs(source,episode_id,required_episodes,task,context,instruction,limit):
    verify(source)
    require(isinstance(episode_id,str) and re_episode(episode_id) and episode_id in source['episodes'],
            'PARTITION_TARGET_MISSING')
    require(isinstance(required_episodes,(list,tuple)) and all(isinstance(x,str) and re_episode(x) for x in required_episodes),
            'PARTITION_DEPENDENCIES')
    require(isinstance(task,str) and isinstance(context,dict) and KEY not in context
            and 'series_context' not in context and isinstance(instruction,str),'PARTITION_INPUT')
    require(type(limit) is int and 1<=limit<=TRANSPORT_LIMIT,'PARTITION_LIMIT')
    task=task.upper()
    require(profile(task)['target_reasoning'] is not None,'PARTITION_TEXT_ONLY')
    eps=source['episodes']
    prev=previous_episode(episode_id)
    mandatory={episode_id,*required_episodes}
    if prev in eps:mandatory.add(prev)
    require(mandatory<=set(eps),'PARTITION_DEPENDENCY_MISSING')
    index=[{'episode_id':ep,'sha256':row['sha256'],'scene_count':len(row['scenes']),
            'shot_count':sum(len(sc['shots']) for sc in row['scenes'])} for ep,row in sorted(eps.items())]
    common={'project':source['project'],'masters':source['masters'],'voice_profiles':source['voice_profiles'],
            'basis':source['basis'],'source_sha256':source['sha256'],'target_episode_id':episode_id,
            'required_episode_ids':sorted(mandatory),'episode_index':index,
            'previous_episode_id':prev,'previous_episode_state':'PRESENT' if prev in eps else 'MISSING' if prev else 'SEASON_START_OR_BOUNDARY',
            'evidence_episode_ids':source.get('evidence_episode_ids',[])}
    units={}
    for ep in sorted(mandatory):
        row=eps[ep]
        header={'unit_id':ep+'/HEADER','episode_id':ep,'kind':'EPISODE_HEADER',
                'value':{k:v for k,v in row.items() if k!='scenes'},
                'scene_ids':[sc['id'] for sc in row['scenes']]}
        units[header['unit_id']]=header
        for sc in row['scenes']:
            require_id(sc['id'])
            uid=ep+'/SCENE/'+sc['id']
            require(uid not in units,'PARTITION_DUPLICATE_SOURCE_UNIT')
            units[uid]={'unit_id':uid,'episode_id':ep,'kind':'SCENE','value':sc}
    require(0<len(units)<=MAX_UNITS,'PARTITION_UNIT_COUNT')
    original={'target_task':task,'target_instruction':instruction,'caller_context':context,
              'curated_rules':hf16_rules.route(task)}
    manifest=signed({'schema':MANIFEST,'project_id':source['project']['id'],'source_sha256':source['sha256'],
                     'target_episode_id':episode_id,'required_episode_ids':sorted(mandatory),
                     'common_sha256':digest(common),'original_sha256':digest(original),'limit_bytes':limit,
                     'units':[{'unit_id':uid,'episode_id':u['episode_id'],'kind':u['kind'],
                               'sha256':digest(u),'bytes':size(u)} for uid,u in units.items()],
                     'dispatch_authorized':False})
    return manifest,common,units,original

def manifest(source,episode_id,*,required_episodes=(),task,context,instruction,limit=TRANSPORT_LIMIT):
    """Local inventory for a future planner; no content summary or remote call."""
    m,_,_,_=inputs(source,episode_id,required_episodes,task,context,instruction,limit)
    return m

def validate_plan(m,plan,units):
    require(isinstance(plan,dict) and set(plan)=={'schema','manifest_sha256','groups','reason'}
            and plan.get('schema')==PLAN and plan.get('manifest_sha256')==m['sha256'],
            'PARTITION_PLAN_BINDING')
    require(isinstance(plan['reason'],str) and 0<len(plan['reason'].strip())<=16000,'PARTITION_PLAN_REASON')
    groups=plan['groups']
    require(isinstance(groups,list) and 1<=len(groups)<=MAX_PARTS,'PARTITION_GROUP_COUNT')
    seen=set()
    for group in groups:
        require(isinstance(group,list) and bool(group),'PARTITION_GROUP_EMPTY')
        for uid in group:
            require(isinstance(uid,str) and uid in units and uid not in seen,'PARTITION_UNIT_UNKNOWN_OR_DUPLICATE')
            seen.add(uid)
    require(seen==set(units),'PARTITION_REQUIRED_UNIT_MISSING')
    return groups

def packet(common,original,m,plan_sha,group,units,index,total):
    return {'schema':PART,'manifest_sha256':m['sha256'],'plan_sha256':plan_sha,
            'part_index':index,'part_count':total,'purpose':'PARTIAL_EVIDENCE_CANDIDATE_NOT_FINAL_TASK',
            'dispatch_authorized':False,'common':common,'original_task':original,
            'units':[units[uid] for uid in group]}

def pack(source,episode_id,plan,*,required_episodes=(),task,context,instruction,limit=TRANSPORT_LIMIT):
    """Verify a supplied complete grouping, then produce all parts or none.
    This is a local candidate format, not an authorized provider request.
    """
    m,common,units,original=inputs(source,episode_id,required_episodes,task,context,instruction,limit)
    groups=validate_plan(m,plan,units)
    ph=digest(plan);total=len(groups);parts=[];rows=[]
    for i,group in enumerate(groups,1):
        body=packet(common,original,m,ph,group,units,i,total)
        if size(body)>limit:
            # Report whether even one whole unit cannot fit; no automatic split
            # inside a scene, no trimming of dialogue, no partial success.
            for uid in group:
                single=packet(common,original,m,ph,[uid],units,i,total)
                require(size(single)<=limit,'PARTITION_ATOMIC_UNIT_TOO_LARGE:'+uid)
            raise ValueError('PARTITION_GROUP_TOO_LARGE:'+str(i))
        parts.append(deepcopy(body))
        rows.append({'part_index':i,'unit_ids':list(group),'body_sha256':digest(body),'body_bytes':size(body)})
    receipt=signed({'schema':'CP07_SERIES_PARTITION_RECEIPT_V1','project_id':m['project_id'],
                    'source_sha256':source['sha256'],'manifest_sha256':m['sha256'],'plan_sha256':ph,
                    'limit_bytes':limit,'part_count':total,'parts':rows,
                    'approval_state':'SUPPLIED_PLAN_NOT_AI_APPROVAL_VERIFIED',
                    'dispatch_authorized':False})
    return parts,receipt

def assert_current(db_path,pid,parts,receipt,plan,*,episode_id,required_episodes=(),task,context,instruction,
                   limit=TRANSPORT_LIMIT,evidence_home=None,evidence_episode_ids=()):
    require_id(pid)
    require(isinstance(receipt,dict) and receipt.get('project_id')==pid
            and receipt.get('dispatch_authorized') is False,'PARTITION_RECEIPT')
    source=snapshot(db_path,pid,evidence_home=evidence_home,evidence_episode_ids=evidence_episode_ids)
    require(source['sha256']==receipt.get('source_sha256'),'SERIES_MEMORY_SOURCE_CHANGED')
    expected,expected_receipt=pack(source,episode_id,plan,required_episodes=required_episodes,
                                   task=task,context=context,instruction=instruction,limit=limit)
    require(parts==expected and receipt==expected_receipt,'PARTITION_CANDIDATE_CHANGED')
    return True
