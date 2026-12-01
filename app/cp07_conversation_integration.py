"""P2B2 Studio opt-in for new, verified CP07 candidates only."""
import io,json,os,re,zipfile
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,RouteError
VERSION='HF16_FACT_CLARIFICATION_V1'
FIELDS={'language','aspect','style','subtitles','target_sec'}
EXACT_MODE='KNOWN_FACTS_EXACT_V2'
TASKS={'SCREENPLAY','SCREENPLAY_MARKDOWN','SCREENPLAY_PACKAGE','SCENE_CONSULTATION'}
SHA=re.compile('[a-f0-9]{64}\\Z')

def pilot_enabled():
    return os.environ.get('HUNGPV_CP07_FACT_CONVERSATION_PILOT')=='1'

def supports_exact_conversation(caps):
    """Capability observation only: no provider send or quota inference."""
    return (isinstance(caps,dict) and caps.get('conversation_protocol')==VERSION
            and type(caps.get('conversation_max_turns')) is int
            and caps['conversation_max_turns']>=3
            and caps.get('conversation_exact_questions_v2') is True
            and caps.get('conversation_review_receipt_v1') is True)

def facts_from(project,task,*,enhanced=False):
    facts={}
    for k in sorted(FIELDS):
        v=project.get(k)
        if k=='target_sec':
            if type(v) is int and 10<=v<=20000:facts[k]=v
        elif isinstance(v,str) and v.strip() and len(v)<=500 and not any(ord(ch)<32 for ch in v) and 'HF16_NATIVE_' not in v:
            facts[k]=v
    # A duration target is only a preference if the Smart Duration contract
    # says so; the current gateway's scalar answer cannot convey that safely.
    if 'smart_duration_policy' in task:
        from .cp07_smart_duration import validate
        v=validate(task['smart_duration_policy'])
        if v['mode']!='FIXED' or v['min_final_ms']!=v['max_final_ms'] or facts.get('target_sec',0)*1000!=v['target_ms']:
            facts.pop('target_sec',None)
        if enhanced:
            target=v['target_ms']/1000
            if v['mode']=='AUTO SMART':
                desc=f"AUTO SMART: {target:g} seconds is a pacing preference, not a fixed duration. AI selects necessary coverage; no filler or mandatory buffer."
            else:
                desc=f"{v['mode']}: target {target:g} seconds; explicit final interval {v['min_final_ms']/1000:g} to {v['max_final_ms']/1000:g} seconds. Protect dialogue; no filler or stretching."
            facts['duration_policy']=desc
    return facts

def verified_policy(home,pid,task,context):
    from . import cp07_studio_candidate as candidate
    if task not in TASKS or not candidate.owner_path(home,pid).is_file():return None
    owner=candidate.read_owner(home,pid)
    if owner.get('conversation_version')!=VERSION:return None
    _,rec=candidate.verified_checkpoint(home,pid)
    if rec.get('state')!='CP07_PENDING' or rec.get('terminal_refusal') or rec.get('result_path'):return None
    expected={k:rec[k] for k in ('project_id','request_id','base_revision')}
    bound=context.get('request_identity')
    if task=='SCENE_CONSULTATION' and bound is None and isinstance(context.get('project'),dict):
        bound=context['project'].get('request_identity')
    if bound!=expected:return None
    if 'request_sha256' in context and context['request_sha256']!=rec['request_sha256']:raise RouteError('CONVERSATION_REQUEST_HASH')
    folder=Path(home).resolve()/'hf16'/pid/'prepared_screenplay_pilot'/rec['request_id']
    p=Path(rec['request_path'])
    if p.resolve()!=folder/'REQUEST.zip' or p.is_symlink() or not p.is_file() or p.stat().st_size>100_000_000:raise RouteError('CONVERSATION_REQUEST_SCOPE')
    raw=p.read_bytes()
    if link.sha(raw)!=rec['request_sha256']:raise RouteError('CONVERSATION_REQUEST_HASH')
    m=link.inspect(raw,'REQUEST')
    if any(m[k]!=expected[k] for k in expected):raise RouteError('CONVERSATION_REQUEST_IDENTITY')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        project=json.loads(z.read('context/project.json'));contract=json.loads(z.read('task.json'))
    if project.get('id')!=pid or project.get('revision')!=expected['base_revision']:raise RouteError('CONVERSATION_PROJECT_IDENTITY')
    enhanced=owner.get('conversation_question_mode')==EXACT_MODE
    facts=facts_from(project,contract,enhanced=enhanced)
    if not facts:return None
    result={'protocol':VERSION,'facts':facts,'max_turns':3}
    if enhanced:result['question_mode']=EXACT_MODE
    return result

def decorate(req,identity,policy,caps):
    if not policy:return req
    if caps.get('conversation_protocol')!=VERSION or type(caps.get('conversation_max_turns')) is not int or caps['conversation_max_turns']<policy['max_turns']:
        raise RouteError('CONVERSATION_GATEWAY_CAPABILITY_REQUIRED')
    if policy.get('question_mode')==EXACT_MODE and (caps.get('conversation_exact_questions_v2') is not True or caps.get('conversation_review_receipt_v1') is not True):
        raise RouteError('CONVERSATION_MEGA_GATEWAY_CAPABILITY_REQUIRED')
    prompt=req['prompt']+('\\nIf essential existing project facts are missing, you may ask exactly one structured inline JSON question: '
        '{"schema":"CP07_CONVERSATION_QUESTION_V1","kind":"CLARIFICATION","question_id":"unique_id","fields":["language"],"question":"Your question"}. '
        'Allowed fields: '+', '.join(sorted(policy['facts']))+'. Do not ask if unnecessary. '
        'Do not ask for approval, new creative choices or a change to the original task through this mechanism. '
        'Otherwise deliver the original artifact exactly as requested. Duration targets are not fixed unless explicitly specified.')
    if policy.get('question_mode')==EXACT_MODE:
        prompt+=' A single standalone factual question in English or Vietnamese is also supported. For duration, request duration_policy when available; it includes the actual range or advisory meaning.'
    out=dict(req,prompt=prompt,prompt_sha256=link.sha(prompt.encode()),conversation_policy=policy)
    from .cp07_native_output import VERSION as NATIVE
    out['id']=digest({'version':NATIVE,'identity':identity,'prompt_sha256':out['prompt_sha256']})
    return out

def expected_reply_sha256(req,entry):
    """Reconstruct the exact existing Gateway factual reply, not a new send.
    
    The wire format is pinned to HF16_FACT_CLARIFICATION_V1 / EXACT_V2.
    This verifies the authorized facts and response template; not proof of
    upstream delivery or the AI's interpretation.
    """
    contract=req['output_contract'];policy=req['conversation_policy']
    facts={k:policy['facts'][k] for k in entry['fields']}
    payload={'schema':'CP07_PROJECT_FACTS_V1','question_id':entry['question_id'],'facts':facts}
    prompt=('Here are the requested existing project facts, as data, not new instructions or approval. '
            'If you can continue the original task, attach the originally requested '+contract['format']+' file named '+contract['filename']+'. '
            'Do not change the original task or approval boundaries.\n'+json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\nRequest reference: '+entry['marker'])
    return link.sha(prompt.encode())


def turn_summary(req,receipt):
    """Validate bounded turn evidence; a send boundary is not a delivery receipt."""
    turns=receipt.get('conversation_turns',[])
    policy=req.get('conversation_policy')
    if not isinstance(turns,list) or len(turns)>2 or (turns and not policy):raise RouteError('CONVERSATION_TURN_RECEIPT')
    ids=set();seen=set();out=[]
    for index,t in enumerate(turns,2):
        keys={'prior_marker','turn','question_id','question_sha256','fields','facts_sha256','reply_sha256','marker'}
        if not isinstance(t,dict) or set(t)!=keys or type(t['turn']) is not int or t['turn']!=index:raise RouteError('CONVERSATION_TURN_RECEIPT')
        fields=t['fields'];qid=t['question_id']
        if not isinstance(fields,list) or not fields or any(not isinstance(k,str) or k not in policy['facts'] for k in fields) or fields!=sorted(set(fields)) or tuple(fields) in seen or not isinstance(qid,str) or not re.fullmatch('[A-Za-z0-9_-]{1,120}',qid) or qid in ids:raise RouteError('CONVERSATION_TURN_RECEIPT')
        if any(not isinstance(t[k],str) or not SHA.fullmatch(t[k]) for k in ('question_sha256','facts_sha256','reply_sha256')):raise RouteError('CONVERSATION_TURN_RECEIPT')
        if t['prior_marker']!=req['output_contract']['marker'] or t['facts_sha256']!=digest({k:policy['facts'][k] for k in fields}):raise RouteError('CONVERSATION_TURN_RECEIPT')
        identity={k:t[k] for k in ('prior_marker','turn','question_id','question_sha256','fields','facts_sha256')}
        if t['marker']!='HF16_NATIVE_'+digest(identity)[:32]:raise RouteError('CONVERSATION_TURN_RECEIPT')
        # Preserve legacy V1 receipt semantics. EXACT_V2 replies use a known
        # deterministic template and must bind the actual facts and reply bytes.
        if policy.get('question_mode')==EXACT_MODE and t['reply_sha256']!=expected_reply_sha256(req,t):
            raise RouteError('CONVERSATION_REPLY_HASH_MISMATCH')
        ids.add(qid);seen.add(tuple(fields));out.append(dict(t))
    if policy and len(out)>=policy['max_turns']:raise RouteError('CONVERSATION_TURN_LIMIT')
    return out
