"""Shared V8.6 task taxonomy and evidence receipts. No external execution."""
import hashlib,json
from pathlib import Path
ALIASES={'SCRIPT_CRITIC':'SCRIPT_DOCTOR','FACT_REPAIR':'FACT_AUDIT','REVIEW_SHOT':'REVIEW_SHOTS','REPAIR_SHOT':'REVIEW_SHOTS','MEDIA_QC':'REVIEW_SHOTS','CONTINUITY':'SHOT_DIRECTION','PROMPT_COMPILE':'SHOT_DIRECTION','MASTER_CHARACTER':'MASTER_QC','MASTER_WORLD':'MASTER_QC','STORYBOARD':'SHOT_BREAKDOWN','EDIT':'EDIT_DECISION','AUDIO_MUSIC':'MUSIC_SPOTTING','SCREENPLAY_REVISION':'SCRIPT_DOCTOR'}
def task_name(task):return ALIASES.get(task,task)
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(obj):return sha(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())

def skill_receipt(capsule,prompt):
    rows=[]
    # Prompt contains JSON-escaped text; compare the exact serialized capsule, not substrings of unescaped text.
    serialized=json.dumps(capsule,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    present=serialized in prompt
    for ref in capsule.get('references',[]):
        rows.append({'reference_id':ref['id'],'sha256':ref['text_sha256'],'bytes':len(ref['text'].encode()),'source':ref.get('source'),'commit':ref.get('commit'),'license':ref.get('license'),'method':ref.get('method'),'local_id':ref.get('local_id'),'claimed_commit':ref.get('claimed_commit'),'status':'ORIGINAL_INJECTED' if present and ref.get('status')=='ORIGINAL_TEXT_SUPPLIED' else 'REFERENCE_INJECTED' if present else 'NOT_INJECTED'})
    return {'task':capsule['task'],'prompt_sha256':sha(prompt.encode()),'prompt_bytes':len(prompt.encode()),'estimated_tokens':(len(prompt.encode())+3)//4,'capsule_sha256':digest(capsule),'present_in_outbound_prompt':present,'references':rows,'limitations':'Local outbound body evidence, not independent proof GPT read, understood or applied a technique.'}

def audit_usage(result,receipt,capsule=None):
    ids={x['reference_id'] for x in receipt.get('references',[]) if x['status']!='NOT_INJECTED'}
    texts={x['id']:x['text'] for x in (capsule or {}).get('references',[])}
    usage=result.get('skill_usage',[]) if isinstance(result,dict) else []
    if not isinstance(usage,list):return [{'status':'INVALID_USAGE'}]
    out=[]
    for x in usage:
        if not isinstance(x,dict):continue
        key=x.get('reference_id');quote=x.get('source_excerpt');supported=key in ids and all(isinstance(x.get(k),str) and x[k].strip() for k in ('technique','applied_to'))
        status='REFERENCE_DELIVERED_APPLICATION_UNVERIFIED' if supported else 'UNSUPPORTED_REFERENCE_OR_INCOMPLETE'
        if supported and isinstance(quote,str) and quote.strip():status='REFERENCE_DELIVERED_QUOTE_MATCH_APPLICATION_UNVERIFIED' if quote in texts.get(key,'') else 'REFERENCE_DELIVERED_QUOTE_NOT_FOUND'
        out.append({'reference_id':key,'technique':x.get('technique'),'applied_to':x.get('applied_to'),'source_excerpt':quote,'status':status})
    return out

def request_skill_receipt(raw):
    import zipfile,io
    from . import gpt_gateway_link as link
    m=link.inspect(raw,'REQUEST')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name='context/hf16_skill_capsule.json'
        if name not in z.namelist():return {'status':'LEGACY_NO_CAPSULE','request_sha256':sha(raw)}
        capsule=json.loads(z.read(name));bundle=json.loads(z.read('context/hf16_rule_bundle.json'))
        if capsule['task']!=bundle['task']:raise ValueError('Skill routing mismatch')
        for x in capsule['references']:
            if sha(x['text'].encode())!=x['text_sha256']:raise ValueError('Skill hash mismatch')
        return {'status':'EXACT_REQUEST_ZIP_STORED_FOR_SUBMISSION_NOT_PROVIDER_READ','request_id':m['request_id'],'request_sha256':sha(raw),'capsule_sha256':digest(capsule),'capsule':capsule,'bundle':bundle}
