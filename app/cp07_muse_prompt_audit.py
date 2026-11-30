"""Read-only CP07 Muse prompt measurements. No HTTP, key access or resend.

Measurements are UTF-8 bytes, not token counts or proof of why Muse refused.
The original prompt and output never appear in the report.
"""
import argparse
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from . import gpt_gateway_link as link
from .hf15_auto import canonical,hash_obj,parse_json
from .hf16_ai_router import outcome
from .cp07_unified_router import require_id

HEX=re.compile(r'[a-f0-9]{64}\Z')
MARK='\nTASK DATA:\n'
CONTEXT_FIELDS=('title','mode','idea','user_note','operation','existing_scenes','project','task_contract','request_identity','facts','request_documents')
DOC_FIELDS={'context/project.json':'project','context/scenes.json':'existing_scenes'}
def size(v):return len(canonical(v).encode('utf-8'))

def measure_prompt(prompt):
    """Count actual encoded payload and exact logical duplicates, without raw data."""
    if not isinstance(prompt,str):raise ValueError('PROMPT_TYPE_INVALID')
    raw=prompt.encode('utf-8')
    report={'prompt_bytes':len(raw),'prompt_sha256':link.sha(raw),'format':'UNSTRUCTURED',
            'technical_ceiling_bytes':512000,'token_count':None,'refusal_cause':'NOT_INFERRED'}
    head,sep,tail=prompt.rpartition(MARK)
    if not sep:return report
    try:body=parse_json(tail)
    except ValueError:return report
    if body.get('contract')!='MUSE_TEXT_CONTRACT_FIX01D' or not isinstance(body.get('input'),dict) or not isinstance(body.get('rules'),list):
        return report
    ctx=body['input'];docs=ctx.get('request_documents')
    if not isinstance(docs,dict):docs={}
    fields={k:size(ctx[k]) for k in CONTEXT_FIELDS if k in ctx}
    fields['other_fields']=sum(size(v) for k,v in ctx.items() if k not in CONTEXT_FIELDS)
    doc_rows={k:len(v.encode('utf-8')) for k,v in docs.items()
              if isinstance(v,str) and (k in DOC_FIELDS or k in ('context/hf16_rule_bundle.json','context/hf16_skill_capsule.json'))}
    doc_rows={k:v for k,v in doc_rows.items() if isinstance(v,int)}
    duplicates=[]
    for name,field in DOC_FIELDS.items():
        if field not in ctx or not isinstance(docs.get(name),str):continue
        try:equal=canonical(json.loads(docs[name]))==canonical(ctx[field])
        except (ValueError,TypeError):equal=False
        if equal:duplicates.append({'document':name,'field':field,'encoded_string_bytes':size(docs[name])})
    rules_duplicate=False
    if isinstance(docs.get('context/hf16_rule_bundle.json'),str):
        try:rules_duplicate=canonical(json.loads(docs['context/hf16_rule_bundle.json']).get('rules'))==canonical(body['rules'])
        except (ValueError,TypeError,AttributeError):pass
    report.update(format='MUSE_TEXT_CONTRACT_FIX01D',instruction_and_header_bytes=len((head+sep).encode()),
                  task_data_bytes=len(tail.encode()),input_bytes=size(ctx),rules_bytes=size(body['rules']),
                  input_fields_bytes=fields,request_document_count=len(docs),
                  document_bytes=sum(len(v.encode()) for v in docs.values() if isinstance(v,str)),
                  selected_document_bytes=doc_rows,exact_document_duplicates=duplicates,
                  exact_rule_list_duplicate=rules_duplicate,
                  repeated_project_fields=[k for k in ('title','mode','idea') if isinstance(ctx.get('project'),dict)
                                           and k in ctx and k in ctx['project'] and ctx[k]==ctx['project'][k]])
    return report

def read_receipt(path,pid):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>4000000:
        raise ValueError('RECEIPT_PATH_INVALID')
    r=link.load(path);prompt=r.get('outbound_prompt');task=r.get('task')
    if r.get('provider')!='MUSE' or not isinstance(task,str) or not re.fullmatch(r'[A-Z0-9_]{1,80}',task) or not isinstance(prompt,str):
        raise ValueError('RECEIPT_SCHEMA_INVALID')
    sha=link.sha(prompt.encode())
    jid=hash_obj({'project':pid,'task':task,'prompt_sha256':sha,'account':None,'protocol':'HF16_TEXT_V1'})
    if r.get('id')!=jid or path.stem!=jid or r.get('prompt_sha256')!=sha:
        raise ValueError('PROMPT_IDENTITY_INVALID')
    report=measure_prompt(prompt)
    stored=r.get('prompt_measurement')
    if stored is not None and stored!=report:raise ValueError('PROMPT_MEASUREMENT_CHANGED')
    t=r.get('text')
    out_ok=isinstance(t,str) and link.sha(t.encode())==r.get('output_sha256')
    state=r.get('state')
    if state not in ('SUBMIT_PENDING','QUEUED','RUNNING','COMPLETED','FAILED','UNKNOWN'):state='UNRECOGNIZED'
    semantic=outcome(r) if state=='COMPLETED' else state
    return {'job_id':jid,'task':task,'state':state,'semantic_state':semantic,
            'output_hash_ok':out_ok if state=='COMPLETED' else None,
            'response_bytes':len(t.encode()) if isinstance(t,str) else None,
            'effective_max_prompt_bytes':r.get('effective_max_prompt_bytes') if type(r.get('effective_max_prompt_bytes')) is int else None,
            'measurement':report}

def inspect_project(home,pid):
    from .cp07_studio_candidate import verified_checkpoint
    home=Path(home).resolve();pid=require_id(pid)
    owner,rec=verified_checkpoint(home,pid)
    rid=require_id(rec['request_id'])
    req=home/'hf16'/pid/'prepared_screenplay_pilot'/rid/'REQUEST.zip'
    if req.resolve()!=Path(rec['request_path']).resolve() or req.is_symlink() or not req.is_file():
        raise ValueError('REQUEST_SCOPE_INVALID')
    raw=req.read_bytes();m=link.inspect(raw,'REQUEST')
    if link.sha(raw)!=rec['request_sha256'] or any(m[k]!=rec[k] for k in ('project_id','request_id','base_revision')):
        raise ValueError('REQUEST_HASH_INVALID')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        request_bytes=sum(i.file_size for i in z.infolist())
        context_bytes=sum(i.file_size for i in z.infolist() if i.filename.startswith('context/'))
    folder=home/'hf16'/pid/'runtime_studio'/'muse'
    if folder.is_symlink() or (folder.exists() and folder.resolve()!=folder):raise ValueError('MUSE_FOLDER_SCOPE_INVALID')
    jobs=[];invalid=0
    for path in sorted(folder.glob('*.json')):
        if not HEX.fullmatch(path.stem):continue
        try:jobs.append(read_receipt(path,pid))
        except (ValueError,TypeError,KeyError,OSError):invalid+=1
    terminal=rec.get('terminal_refusal')
    terminal_verified=None
    if isinstance(terminal,dict):
        terminal_verified=any(j['job_id']==terminal.get('job_id') and j['semantic_state']=='REFUSED' and j['output_hash_ok'] for j in jobs)
        if terminal_verified:
            d=link.load(folder/(terminal['job_id']+'.json'))
            terminal_verified=d.get('output_sha256')==terminal.get('output_sha256')
    return {'schema':'CP07_MUSE_PROMPT_AUDIT_V1','project_id':pid,'request_id':rid,
            'request_sha256':link.sha(raw),'base_revision':m['base_revision'],
            'checkpoint_state':rec.get('state') if rec.get('state') in ('CP07_PENDING','REVIEW_REQUIRED','DRAFT_READY','IMPORT_PENDING','IMPORTED') else 'UNRECOGNIZED',
            'request_zip_bytes':len(raw),'request_uncompressed_bytes':request_bytes,'request_context_bytes':context_bytes,
            'terminal_refusal_verified':terminal_verified,'invalid_receipt_count':invalid,'jobs':jobs,
            'network_requests':0,'paid_jobs_submitted':0,'refusal_cause':'UNKNOWN'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-home',type=Path,required=True)
    p.add_argument('--project',required=True)
    a=p.parse_args(argv)
    try:r=inspect_project(a.data_home,a.project)
    except Exception:
        print('MUSE_PROMPT_AUDIT_FAILED',file=sys.stderr);return 2
    print(json.dumps(r,ensure_ascii=True,indent=2,allow_nan=False))
    return 1 if r['invalid_receipt_count'] or not r['jobs'] or r['terminal_refusal_verified'] is False else 0

if __name__=='__main__':raise SystemExit(main())
