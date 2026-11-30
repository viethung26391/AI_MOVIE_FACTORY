"""Explicit review intake for independently obtained supplemental screenplay text.

This is NOT a native Gateway receipt, production package, or permission to
resume a refused job. It never contacts a provider or modifies a checkpoint.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import digest, require_id, RouteError
from .cp07_studio_candidate import verified_checkpoint
from .cp07_native_output import exact_file, LIMIT
from .cp07_creative_workflow import format_contract, AUTHOR

def review_metadata(pid, job, contract, raw):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= LIMIT:
        raise RouteError('SUPPLEMENT_SIZE')
    text = raw.decode('utf-8-sig')
    if any(ord(c) < 32 and c not in '\r\n\t' for c in text):
        raise RouteError('SUPPLEMENT_CONTROL_CHAR')
    if not re.fullmatch(r'[0-9a-f]{64}', job):
        raise RouteError('SUPPLEMENT_JOB_ID')
    marker = contract['marker']
    if not re.fullmatch(r'HF16_NATIVE_[a-f0-9]{32}', marker):
        raise RouteError('SUPPLEMENT_MARKER')
    if not re.search(r'^\s*-\s*Project:\s*`' + re.escape(pid) + r'`(?:[,\s]|$)', text, re.M):
        raise RouteError('SUPPLEMENT_PROJECT_MISMATCH')
    if not re.search(r'^\s*-\s*Request reference:\s*`' + re.escape(marker) + r'`\s*$', text, re.M):
        raise RouteError('SUPPLEMENT_MARKER_MISMATCH')
    if not re.search(r'^#\s+\S', text, re.M):
        raise RouteError('SUPPLEMENT_NOT_MARKDOWN')
    return {'schema':'CP07_SUPPLEMENTAL_DRAFT_REVIEW_V1',
            'project_id':pid,'job_id':job,'marker':marker,
            'artifact_sha256':hashlib.sha256(raw).hexdigest(),'artifact_bytes':len(raw),
            'source':'OPERATOR_SUPPLIED_DOCUMENT','provider_source_verified':False,
            'status':'REVIEW_ONLY_NOT_APPROVED','original_job_state':'REFUSED',
            'may_resume_original_job':False}

def stage(home, pid, document):
    pid = require_id(pid)
    home = Path(home).resolve()
    owner, checkpoint = verified_checkpoint(home, pid)
    terminal = checkpoint.get('terminal_refusal', {})
    job = terminal.get('job_id', '')
    if checkpoint.get('state') != 'REVIEW_REQUIRED' or terminal.get('provider') != 'MUSE':
        raise RouteError('SUPPLEMENT_NO_TERMINAL_REFUSAL')
    root = home/'hf16'/pid/'native_text_v1'
    if root.resolve() != root.absolute():
        raise RouteError('SUPPLEMENT_SCOPE')
    matches = []
    for path in root.glob('*/request.json'):
        if path.resolve() != path.absolute() or path.stat().st_size > 2_000_000:
            raise RouteError('SUPPLEMENT_CLAIM_PATH')
        claim = link.load(path)
        req = claim.get('request', {})
        if req.get('id') == job:
            matches.append((path, claim, req))
    if len(matches) != 1:
        raise RouteError('SUPPLEMENT_CLAIM_NOT_UNIQUE')
    path, claim, req = matches[0]
    body = {'identity':claim['identity'],'request':req}
    if claim != dict(body,sha256=digest(body)):
        raise RouteError('SUPPLEMENT_CLAIM_HASH')
    contract = req['output_contract']
    if contract != format_contract(AUTHOR, claim['identity']):
        raise RouteError('SUPPLEMENT_CONTRACT')
    if link.sha(req['prompt'].encode()) != req['prompt_sha256'] or req['prompt'].count(contract['marker']) != 1:
        raise RouteError('SUPPLEMENT_PROMPT_HASH')
    status = link.load(path.parent/'status.json')
    if (status.get('id') != job or status.get('prompt_sha256') != req['prompt_sha256']
        or status.get('state') != 'COMPLETED' or status.get('semantic_state') != 'REFUSED'
        or status.get('response_source') != 'CHAT_REFUSAL'
        or status.get('safe_retry') is not False or status.get('send_boundary') is not True
        or status.get('output_sha256') != terminal.get('output_sha256')):
        raise RouteError('SUPPLEMENT_STATUS_MISMATCH')
    document = Path(document).absolute()
    if document.resolve() != document or not document.is_file():
        raise RouteError('SUPPLEMENT_DOCUMENT_PATH')
    with document.open('rb') as f:
        raw = f.read(LIMIT+1)
    meta = review_metadata(pid, job, contract, raw)
    meta.update(owner_sha256=owner['sha256'], original_response_sha256=terminal['output_sha256'])
    target = home/'hf16'/pid/'supplemental_review'/job/meta['artifact_sha256']
    if target.resolve() != target.absolute():
        raise RouteError('SUPPLEMENT_TARGET_SCOPE')
    target.mkdir(parents=True, exist_ok=True)
    with FileLock(str(target/'review.lock'),timeout=0):
        exact_file(target/'draft.md',raw)
        exact_file(target/'manifest.json',json.dumps(dict(meta,sha256=digest(meta)),sort_keys=True,ensure_ascii=False,indent=2).encode())
    return {'review_folder':str(target), **meta}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',required=True)
    p.add_argument('--project',required=True)
    p.add_argument('--document',required=True)
    a=p.parse_args()
    print(json.dumps(stage(a.home,a.project,a.document),ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
