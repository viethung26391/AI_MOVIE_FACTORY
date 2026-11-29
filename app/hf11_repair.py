"""Shared safe, local repair before actual import. No network/approval/creative edits."""
from pathlib import Path
from . import hf10_repair as repair, gpt_gateway_link as link
from .progress import clean_progress_detail

def prepare_import(store,pid,path,source,report):
    original=Path(path);raw=original.read_bytes()
    try:
        m=link.inspect(raw,'PRODUCTION_PACKAGE')
    except link.LinkError:
        # The actual original validator remains authoritative for unsupported layouts.
        return str(original)
    link.require(m['project_id']==pid,'PROJECT_MISMATCH')
    link.require(store.project(pid)['revision']==m['base_revision'],'PROJECT_REVISION_CHANGED')
    req=store.one('SELECT * FROM package_requests WHERE request_id=?',(m['request_id'],))
    link.require(req and req['project_id']==pid and req['base_revision']==m['base_revision'] and req['task_type']=='PRODUCTION_PACKAGE','REQUEST_MISMATCH')
    if store.one('SELECT id FROM proposals WHERE project_id=? AND request_id=?',(pid,m['request_id'])):
        return str(original) # Existing proposal is handled by the original import guard.
    from .hf16_fix01 import normalized_file
    normalized,notes=normalized_file(original)
    if notes:
        report('LOCAL REPAIR • chuẩn hóa revision_notes, giữ nguyên nội dung')
        raw=normalized.read_bytes()
    try:fixed,changes=repair.repair_master_locks(raw)
    except (ValueError,KeyError,TypeError,IndexError):return str(normalized)
    if not changes:return str(normalized)
    folder=store.path.parent/'diagnostics'/'hf11_repair'/pid/m['request_id']/link.sha(raw)
    corrected=folder/'LOCAL_REPAIR.zip';link.atomic(folder/'ORIGINAL_RESULT.zip',raw);link.atomic(corrected,fixed)
    report('AUTO REPAIR • kiểm tra bản sửa Master')
    check=repair.preflight(store,pid,corrected)
    log={'project_id':pid,'request_id':m['request_id'],'original_sha256':link.sha(raw),'corrected_sha256':link.sha(fixed),'changes':changes,'preflight':check}
    link.save(folder/'REPAIR_REPORT.json',log)
    with store.transaction():store._event(pid,'HF11_LOCAL_REPAIR',f"{len(changes)} image jobs; preflight={check['ok']}; {clean_progress_detail(check.get('error',''))}")
    if not check['ok']:return str(normalized) # Original validator generates its own rejection report.
    report('AUTO REPAIR • bản sửa đạt preflight, nhập qua Validator thật')
    return str(corrected)
