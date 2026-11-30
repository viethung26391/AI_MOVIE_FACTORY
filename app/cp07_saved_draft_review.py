"""Read-only review of a verified screenplay draft when final packaging refused.

No AI dispatch, no package compilation, no proposal, no approval, no writes.
This is not a replacement for verified_draft or the production import gate.
"""
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,require_id,RouteError
from .cp07_native_monitor import load,read
from .cp07_studio_candidate import verified_checkpoint,owner_path,current_path
from .hf16_collaboration import validate_draft

def preview(home,pid,revision):
    pid=require_id(pid);home=Path(home).resolve()
    # Reject links before using the ordinary checkpoint verifier.
    owner_file=load(owner_path(home,pid))
    checkpoint_file=load(current_path(home,pid))
    owner,rec=verified_checkpoint(home,pid)
    if owner!=owner_file or rec!=checkpoint_file:
        raise RouteError('DRAFT_PREVIEW_CHECKPOINT_CHANGED')
    if rec.get('state')!='REVIEW_REQUIRED' or rec.get('base_revision')!=revision:
        raise RouteError('DRAFT_PREVIEW_REQUIRES_CURRENT_REVIEW')
    terminal=rec.get('terminal_refusal',{})
    rid=require_id(rec['request_id'])
    request=home/'hf16'/pid/'prepared_screenplay_pilot'/rid/'REQUEST.zip'
    if Path(rec['request_path']).resolve()!=request:
        raise RouteError('DRAFT_PREVIEW_REQUEST_SCOPE')
    raw=read(request,4*1024*1024)
    m=link.inspect(raw,'REQUEST')
    if link.sha(raw)!=rec['request_sha256'] or any(m[k]!=rec[k] for k in ('project_id','request_id','base_revision')):
        raise RouteError('DRAFT_PREVIEW_REQUEST_CHANGED')
    base_id='PKG_'+digest({'request_id':rid,'project_id':pid,'request_sha256':rec['request_sha256']})
    root=home/'hf16'/pid/'unified_text_v1'
    final=load(root/(base_id+'.json'))
    policy=owner['policy']
    def check(r,tid,task,state):
        if (r.get('schema')!='CP07_UNIFIED_TEXT_V1' or r.get('task_id')!=tid
            or r.get('state')!=state or r.get('plan',{}).get('task')!=task
            or r.get('plan',{}).get('mode')!=policy['mode']
            or r.get('provider') not in policy['enabled_providers']):
            raise RouteError('DRAFT_PREVIEW_ROUTER_MISMATCH')
    check(final,base_id,'SCREENPLAY_PACKAGE','REFUSED')
    if (terminal.get('provider')!=final['provider'] or not terminal.get('job_id')
        or terminal['job_id']!=final.get('refusal_job_id') or not terminal.get('output_sha256')
        or terminal['output_sha256']!=final.get('refusal_output_sha256')):
        raise RouteError('DRAFT_PREVIEW_REFUSAL_MISMATCH')
    tid=base_id+'_DRAFT'
    route=load(root/(tid+'.json'))
    check(route,tid,'SCREENPLAY','COMPLETED')
    value=load(root/(tid+'.result.json'),4*1024*1024)
    if digest(value)!=route.get('result_sha256'):
        raise RouteError('DRAFT_PREVIEW_RESULT_HASH')
    draft=validate_draft(value)
    for k,v in (('project_id',pid),('request_id',rid),('base_revision',revision)):
        if k in draft and draft[k]!=v:raise RouteError('DRAFT_PREVIEW_RESULT_SCOPE')
    return {'project_id':pid,'request_id':rid,'task_id':tid,'provider':route['provider'],
            'result_sha256':route['result_sha256'],'draft':draft,
            'status':'DRAFT_READ_ONLY_NOT_APPROVED','production_approved':False}

def render(view):
    draft=view['draft']
    lines=['BẢN THẢO AI ĐÃ LƯU — CHƯA DUYỆT / CHƯA PHẢI GÓI SẢN XUẤT',
           'Nhà cung cấp: '+view['provider'],'Task: '+view['task_id'],
           'SHA-256: '+view['result_sha256'],
           'Gói sản xuất bị từ chối; chỉ đọc nội dung đã nhận. Không tự gửi lại.', '']
    for key,value in draft['overview'].items():
        if isinstance(value,str):lines.extend(['## '+key,value,''])
    for scene in draft['scenes']:
        lines.extend(['## '+scene['id'],'Kịch bản:',scene['script'],'Continuity:',scene['continuity'],''])
    return '\n'.join(lines)
