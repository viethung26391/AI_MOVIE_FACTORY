"""Response observation and safe clarification proposals. No send or approval API."""
import re
from copy import deepcopy
from .cp07_unified_router import digest
VERSION='CP07_CONVERSATION_V1'
MAX_TURNS=3
FIELDS={'language','aspect','style','subtitles','target_sec','duration_policy'}
KINDS={'CLARIFICATION','OPTIONS','CONFIRMATION'}

def observe(text,*,attachments=(),prior_refused=False):
    from .hf16_collaboration import refusal
    from .cp07_native_output import strict_object
    if not isinstance(text,str) or len(text.encode())>2400000:raise ValueError('CONVERSATION_TEXT')
    if not isinstance(attachments,(tuple,list)) or len(attachments)>50:raise ValueError('CONVERSATION_ATTACHMENTS')
    artifacts=[]
    for a in attachments:
        if not isinstance(a,dict) or set(a)!={'name','sha256','bytes'} or not isinstance(a['name'],str) or not isinstance(a['sha256'],str) or not re.fullmatch(r'[a-f0-9]{64}',a['sha256']) or type(a['bytes']) is not int or not 0<a['bytes']<=512*1024*1024:raise ValueError('CONVERSATION_ARTIFACT_METADATA')
        artifacts.append(deepcopy(a))
    blocked=prior_refused or refusal(text)
    out={'schema':VERSION,'response_sha256':__import__('hashlib').sha256(text.encode()).hexdigest(),
         'refusal_latched':blocked,'artifacts':artifacts,'send_authorized':False,'approval_authorized':False}
    if blocked:
        out['kind']='REFUSED_WITH_SUPPLEMENT_REVIEW' if artifacts or (prior_refused and text.strip() and not refusal(text)) else 'REFUSED'
        return out
    # Do not extract a JSON fragment from arbitrary prose or accept duplicate keys.
    # Noncanonical responses remain evidence for review, never a send authority.
    try:_,value=strict_object(text.encode('utf-8'))
    except (ValueError,UnicodeError):value=None
    if isinstance(value,dict) and value.get('schema')=='CP07_CONVERSATION_QUESTION_V1':
        if set(value)=={'schema','kind','question_id','fields','question'} and value.get('kind') in KINDS and isinstance(value.get('question_id'),str) and re.fullmatch(r'[A-Za-z0-9_-]{1,120}',value['question_id']) and isinstance(value.get('question'),str) and value['question'].strip() and isinstance(value.get('fields'),list) and all(isinstance(x,str) for x in value['fields']) and len(value['fields'])==len(set(value['fields'])):
            out.update(kind=value['kind'],question=deepcopy(value))
        else:out['kind']='UNVERIFIED_RESPONSE'
    elif isinstance(value,dict):out['kind']='JSON_RECEIVED'
    elif artifacts:out['kind']='ARTIFACT_REVIEW'
    elif '?' in text or '？' in text:out['kind']='POSSIBLE_QUESTION_REVIEW'
    elif not text.strip():out['kind']='NO_CONTENT'
    else:out['kind']='UNVERIFIED_RESPONSE'
    return out

def propose(observation,project,*,turns,seen_questions=(),delegated_creative=False):
    if type(turns) is not int or turns<1:raise ValueError('CONVERSATION_TURN_COUNT')
    if observation.get('schema')!=VERSION:raise ValueError('CONVERSATION_SCHEMA')
    out={'action':'REVIEW','send_authorized':False,'reason':'UNVERIFIED_OR_UNSUPPORTED'}
    if observation.get('refusal_latched'):return dict(out,action='STOP',reason='PROVIDER_REFUSAL_NO_RESEND')
    if turns>=MAX_TURNS:return dict(out,action='STOP',reason='TURN_LIMIT')
    q=observation.get('question')
    if not isinstance(q,dict):return out
    if q['question_id'] in seen_questions:return dict(out,action='STOP',reason='DUPLICATE_QUESTION')
    if q['kind']=='CLARIFICATION' and q['fields'] and set(q['fields'])<=FIELDS and all(k in project and project[k] is not None for k in q['fields']):
        facts={k:deepcopy(project[k]) for k in q['fields']}
        return dict(out,action='PROPOSE_PROJECT_FACTS',reason='KNOWN_PROJECT_FIELDS',question_id=q['question_id'],facts=facts,facts_sha256=digest(facts))
    if q['kind']=='OPTIONS' and delegated_creative:return dict(out,action='REFER_TO_SELECTED_CREATIVE_AI',reason='CREATIVE_CHOICE_NOT_TOOL_DECISION',question_id=q['question_id'])
    return out

def receipt_projection(receipt):
    from . import gpt_gateway_link as link
    t=receipt.get('text')
    if receipt.get('state')!='COMPLETED' or not isinstance(t,str) or link.sha(t.encode())!=receipt.get('output_sha256'):
        return {'schema':VERSION,'kind':'UNVERIFIED_RECEIPT','send_authorized':False,'approval_authorized':False}
    return observe(t,prior_refused=receipt.get('semantic_state')=='REFUSED')
