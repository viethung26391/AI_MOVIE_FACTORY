"""Bounded, read-only local Multi-AI receipts; not live provider health.

Only allowlisted metadata leaves the reader. Local file timestamps indicate
receipt updates, never a provider heartbeat. Router tasks and adapter
exchanges remain separate evidence layers; do not sum them as paid calls.
"""
import math,re,os,time,json
from pathlib import Path
from .hf16_ai_router import TASK_CAPABILITIES

PROVIDERS=('GPT','CLAUDE','GEMINI','MUSE')
ROUTE_STATES={'WAITING_PROVIDER','SEND_CLAIMED','COMPLETED','REFUSED','UNKNOWN'}
EXCHANGE_STATES={'SUBMIT_PENDING','SENT_CONFIRMED','RECEIVED','FAILED','UNKNOWN','REFUSED'}
TASKS=set(TASK_CAPABILITIES)|{'SCRIPT','TEXT','REVIEW','SCRIPT_REPAIR','REVIEW_SHOTS','EDIT_DECISION','REPAIR_SHOT','ANALYSIS','MUSIC'}
ID=re.compile(r'[A-Za-z0-9_-]{1,120}\Z')
MODEL=re.compile(r'[A-Za-z0-9_.:/-]{1,160}\Z')
EX_ID=re.compile(r'EX_[0-9a-f]{40}\Z')
ACTIVE={'WAITING_PROVIDER','SEND_CLAIMED','SUBMIT_PENDING','SENT_CONFIRMED','UNKNOWN'}
LABELS={'WAITING_PROVIDER':'Chờ AI khả dụng','SEND_CLAIMED':'Đã khóa gửi; chưa xác nhận máy chủ',
        'SUBMIT_PENDING':'Chuẩn bị gửi','SENT_CONFIRMED':'Đã khóa gửi theo ledger; chưa xác nhận máy chủ',
        'UNKNOWN':'Chưa rõ kết quả / cần đối soát','COMPLETED':'Đã lưu kết quả cục bộ',
        'RECEIVED':'Đã nhận phản hồi','REFUSED':'AI từ chối','FAILED':'Lỗi đã ghi nhận'}


def safe_model(value):
    if not isinstance(value,str) or not MODEL.fullmatch(value):return '—'
    if value.startswith(('sk-','AIza','eyJ')) or '://' in value:return '—'
    return value


def safe_id(value):
    return value if isinstance(value,str) and ID.fullmatch(value) and not value.startswith(('sk-','AIza','eyJ')) else '—'


def read_row(path,pid,layer,now):
    stat=path.stat()
    if not 0<stat.st_size<=2_000_000:raise ValueError('RECEIPT_SIZE')
    with path.open('rb') as f:raw=f.read(2_000_001)
    if len(raw)>2_000_000:raise ValueError('RECEIPT_SIZE')
    rec=json.loads(raw)
    if not isinstance(rec,dict):raise ValueError('RECEIPT_OBJECT')
    state=rec.get('state');provider=rec.get('provider')
    if layer=='ROUTER':
        plan=rec.get('plan')
        if rec.get('schema')!='CP07_UNIFIED_TEXT_V1' or rec.get('task_id')!=path.stem or state not in ROUTE_STATES or not isinstance(plan,dict):
            raise ValueError('ROUTE_RECEIPT')
        task=plan.get('task')
        if provider is None and state=='WAITING_PROVIDER':provider='UNASSIGNED'
        elif provider not in PROVIDERS:raise ValueError('ROUTE_PROVIDER')
        if provider!='UNASSIGNED' and (not isinstance(plan.get('order'),list) or provider not in plan['order']):
            raise ValueError('ROUTE_PROVIDER')
        connection=safe_id(rec.get('connection_id'));model=safe_model(rec.get('model_id'))
    else:
        if rec.get('schema')!='AI_EXCHANGE_V1' or rec.get('exchange_id')!=path.stem or rec.get('project_id')!=pid or state not in EXCHANGE_STATES or provider not in PROVIDERS:
            raise ValueError('EXCHANGE_RECEIPT')
        task=rec.get('task');connection='—';model=safe_model(rec.get('model'))
    age=max(0,int(now-stat.st_mtime))
    return {'project_id':pid,'id':path.stem,'layer':layer,'provider':provider,
            'task':task if isinstance(task,str) and task in TASKS else 'OTHER',
            'state':state,'state_label':LABELS[state],'connection':connection,'model':model,
            'receipt_age_sec':age,'updated_at':stat.st_mtime,
            'server_running':'NOT_VERIFIED','stale_claim':state in ACTIVE and age>120}


def snapshot(home,project_ids,*,limit=200,scan_limit=4000,now=None):
    if type(limit) is not int or not 1<=limit<=1000 or type(scan_limit) is not int or not limit<=scan_limit<=20000:
        raise ValueError('MONITOR_LIMIT')
    now=time.time() if now is None else now
    if not isinstance(now,(float,int)) or not math.isfinite(now):raise ValueError('MONITOR_TIME')
    home=Path(home);rows=[];bad=0;scanned=0;truncated=False
    ids=sorted(set(project_ids))
    for pid in ids:
        if not isinstance(pid,str) or not ID.fullmatch(pid):raise ValueError('MONITOR_PROJECT_ID')
        for layer,root in (('ROUTER',home/'hf16'/pid/'unified_text_v1'),('EXCHANGE',home/'ai_exchanges'/pid)):
            if not root.is_dir():continue
            try:
                with os.scandir(root) as entries:
                    for entry in entries:
                        if scanned>=scan_limit:truncated=True;break
                        scanned+=1
                        name=entry.name
                        if not name.endswith('.json') or name.endswith('.result.json'):continue
                        stem=name[:-5]
                        if (layer=='ROUTER' and not ID.fullmatch(stem)) or (layer=='EXCHANGE' and not EX_ID.fullmatch(stem)):continue
                        try:
                            if not entry.is_file(follow_symlinks=False):continue
                            rows.append(read_row(Path(entry.path),pid,layer,now))
                        except (OSError,ValueError,TypeError,KeyError,OverflowError):bad+=1
            except OSError:bad+=1
            if truncated:break
        if truncated:break
    rows.sort(key=lambda r:(r['state'] not in ACTIVE,-r['updated_at'],r['project_id'],r['id']))
    # Counts refer to visible rows, not an assertion about all live AI jobs.
    visible=rows[:limit]
    summary={p:{'router':0,'exchange':0,'unresolved':0} for p in PROVIDERS}
    for row in visible:
        if row['provider'] in summary:
            item=summary[row['provider']]
            item[row['layer'].lower()]+=1
            item['unresolved']+=row['state'] in ACTIVE
    return {'jobs':visible,'summary':summary,'unassigned':sum(r['provider']=='UNASSIGNED' for r in visible),
            'invalid_receipts':bad,'truncated':truncated or len(rows)>limit,
            'scanned_entries':scanned,'source':'LOCAL_RECEIPTS_NOT_PROVIDER_HEARTBEAT'}
