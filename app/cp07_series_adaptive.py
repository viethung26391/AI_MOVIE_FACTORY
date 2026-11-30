"""P3B2A: one bounded series + skill candidate, no network or dispatch.
Gate evidence is recorded Studio approval, never verified footage.
"""
from copy import deepcopy
from . import hf16_rules
from .cp07_intelligence import TRANSPORT_LIMIT,REFERENCE_LIMIT,require
from .cp07_unified_router import digest,require_id
from .cp07_adaptive_capsule import build,size
from .cp07_series_memory import snapshot,capsule,previous_episode
from .storage import re_episode

SCHEMA='CP07_SERIES_ADAPTIVE_V1'
KEY='series_context'

def prepare(home,db_path,pid,task,context,instruction,*,episode_id,provider,mode,
            required_episodes=(),enabled_providers=None,envelope_limit=TRANSPORT_LIMIT,
            reference_cap=REFERENCE_LIMIT,series_optional_bytes=256000,skill_reserve_bytes=32000,
            include_local_evidence=False):
    """Mandatory series context and caller context cannot be silently trimmed.
    Reserve optional room for skills, then admit whole earlier episodes.
    Explicit cross-season dependencies supported; no inferred season order.
    """
    require_id(pid)
    require(isinstance(context,dict) and KEY not in context and isinstance(task,str)
            and isinstance(instruction,str),'SERIES_ADAPTIVE_INPUT')
    require(type(envelope_limit) is int and 1<=envelope_limit<=TRANSPORT_LIMIT
            and type(reference_cap) is int and 0<=reference_cap<=REFERENCE_LIMIT
            and type(series_optional_bytes) is int and 0<=series_optional_bytes<=TRANSPORT_LIMIT
            and type(skill_reserve_bytes) is int and 0<=skill_reserve_bytes<=TRANSPORT_LIMIT,
            'SERIES_ADAPTIVE_BUDGET')
    require(type(include_local_evidence) is bool and re_episode(episode_id)
            and isinstance(required_episodes,(list,tuple)) and all(re_episode(x) for x in required_episodes),
            'SERIES_EVIDENCE_SCOPE')
    scope=[]
    if include_local_evidence:
        scope=sorted({episode_id,*required_episodes,*([previous_episode(episode_id)] if previous_episode(episode_id) else [])})
    source=snapshot(db_path,pid,evidence_home=home if scope else None,evidence_episode_ids=scope)
    task=task.upper()
    base={'instruction':instruction,'context':dict(deepcopy(context),series_context={}),
          'curated_rules':hf16_rules.route(task)}
    # Replacing {} removes exactly two canonical JSON bytes.
    series_limit=envelope_limit-(size(base)-size({}))
    require(series_limit>0,'SERIES_ADAPTIVE_MANDATORY_TOO_LARGE')
    _,minimum=capsule(source,episode_id,required_episodes=required_episodes,
                      optional_budget_bytes=0,limit=series_limit)
    remaining=series_limit-minimum['body_bytes']
    reserve=min(remaining,reference_cap,skill_reserve_bytes)
    allowance=min(series_optional_bytes,remaining-reserve)
    series,series_receipt=capsule(source,episode_id,required_episodes=required_episodes,
                                  optional_budget_bytes=allowance,limit=series_limit)
    combined=dict(deepcopy(context),series_context=series)
    body,skill=build(home,pid,task,combined,instruction,provider=provider,mode=mode,
                     enabled_providers=enabled_providers,envelope_limit=envelope_limit,
                     reference_cap=reference_cap)
    require(size(body)<=envelope_limit,'SERIES_ADAPTIVE_FINAL_BUDGET')
    receipt={'schema':SCHEMA,'project_id':pid,'source_sha256':source['sha256'],
             'episode_id':episode_id,'series_receipt':series_receipt,'skill_receipt':skill,
             'body_sha256':digest(body),'body_bytes':size(body),'envelope_limit_bytes':envelope_limit,
             'reserved_skill_bytes':reserve,'evidence_episode_ids':scope,'dispatch_authorized':False}
    return body,dict(receipt,sha256=digest(receipt))

def assert_candidate_current(db_path,pid,body,receipt,*,evidence_home=None):
    """Reject stale or inconsistent local candidates; not an authorization gate.
    Caller must still apply existing policy, provider and send-boundary guards.
    """
    require_id(pid)
    def intact(r):
        return isinstance(r,dict) and r.get('sha256')==digest({k:v for k,v in r.items() if k!='sha256'})
    require(intact(receipt) and receipt.get('schema')==SCHEMA
            and receipt.get('project_id')==pid and receipt.get('dispatch_authorized') is False,
            'SERIES_ADAPTIVE_RECEIPT')
    require(isinstance(body,dict) and digest(body)==receipt['body_sha256']
            and size(body)==receipt['body_bytes']<=receipt['envelope_limit_bytes'],
            'SERIES_ADAPTIVE_BODY')
    sr=receipt['series_receipt'];sk=receipt['skill_receipt']
    require(intact(sr) and intact(sk) and sr.get('dispatch_authorized') is False
            and sk.get('dispatch_authorized') is False and sk.get('project_id')==pid
            and sk.get('body_sha256')==receipt['body_sha256']
            and sk.get('body_bytes')==receipt['body_bytes'],
            'SERIES_ADAPTIVE_NESTED_RECEIPT')
    scope=receipt.get('evidence_episode_ids',[])
    require(not scope or evidence_home is not None,'SERIES_EVIDENCE_HOME_REQUIRED')
    current=snapshot(db_path,pid,evidence_home=evidence_home,evidence_episode_ids=scope)
    require(current['sha256']==receipt['source_sha256']==sr['source_sha256'],
            'SERIES_MEMORY_SOURCE_CHANGED')
    series=body['context'][KEY]
    expected,expected_receipt=capsule(current,receipt['episode_id'],
             required_episodes=sr['required_episode_ids'],
             optional_budget_bytes=sr['optional_bytes'],limit=sr['limit_bytes'])
    # Reconstruct exact selected records against fresh source. Budget replay
    # uses actual optional size; deterministic selection cannot add a larger record.
    require(series==expected and digest(series)==sr['body_sha256']
            and size(series)==sr['body_bytes'] and sr['project_id']==pid
            and sr['episode_id']==receipt['episode_id'],
            'SERIES_ADAPTIVE_SOURCE_BINDING')
    return True
