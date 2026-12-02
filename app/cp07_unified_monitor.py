"""Unified monitor presentation. Read-only; evidence layers are not job counts."""
from .hf16_live import job_rows
from .cp07_muse_monitor_rows import text_monitor_rows
from .cp07_live_snapshot import snapshot,safe_id
from .cp07_gateway_live import profile_labels

def merge_native_router(text_rows,route_rows):
    """Collapse only a unique, project-scoped, task-linked, consistent Native pair.
    Keep both evidence IDs in the row; ambiguous or inconsistent pairs stay visible.
    """
    by_key={}
    for x in route_rows:
        if x['layer']=='ROUTER' and x['provider']=='MUSE':
            by_key.setdefault((x['project_id'],x['id']),[]).append(x)
    candidates={}
    for t in text_rows:
        tid=t.get('router_task_id')
        if tid:candidates.setdefault((t['project'],tid),[]).append(t)
    suppressed=set()
    for key,items in candidates.items():
        rs=by_key.get(key,[])
        if len(items)!=1 or len(rs)!=1:continue
        t=items[0];r=rs[0];s=t.get('receipt_state');sem=t.get('semantic_state')
        if r['task']!=t['task'] or r['state']!=t.get('router_state'):continue
        if r['state']=='COMPLETED':ok=s=='COMPLETED' and sem==('MARKDOWN_RECEIVED' if t['task']=='SCREENPLAY_MARKDOWN' else 'JSON_RECEIVED')
        elif r['state']=='REFUSED':ok=s=='COMPLETED' and sem=='REFUSED'
        elif r['state']=='SEND_CLAIMED':ok=s in ('SUBMIT_PENDING','QUEUED','RUNNING')
        elif r['state']=='UNKNOWN':ok=s in ('FAILED','UNKNOWN') and sem not in ('RECEIPT_CONFLICT','INTEGRITY_ERROR')
        else:ok=False
        if not ok:continue
        t['status']+=' · Router '+r['state']
        if r['stale_claim']:t['status']+=' · Router receipt cũ'
        t['evidence_ids']=[t['id'],r['id']]
        suppressed.add(key)
    return suppressed

def local_snapshot(home,projects,profiles):
    rows=[]
    for pid in projects:
        text,_=text_monitor_rows(home,pid,profiles)
        for x in text:
            rows.append({'project':pid,'kind':'MUSE TEXT · '+x['shot_id'],'task':x['shot_id'],
                'profile':x['profile'],'status':x['status'],'id':x['id'],'provider':'MUSE',
                'router_task_id':x.get('router_task_id'),'router_state':x.get('router_state'),
                'receipt_state':x.get('receipt_state'),'semantic_state':x.get('semantic_state')})
    data=snapshot(home,projects)
    suppressed=merge_native_router(rows,data['jobs'])
    for x in data['jobs']:
        if x['layer']=='ROUTER' and x['provider']=='MUSE' and (x['project_id'],x['id']) in suppressed:continue
        rows.append({'project':x['project_id'],'kind':x['provider']+' · '+x['layer']+' · '+x['task'],
            'profile':' / '.join([x['connection'],x['model']]),
            'status':x['state']+(' · Receipt cũ' if x['stale_claim'] else ''),
            'id':x['id'],'provider':x['provider']})
    return {'jobs':rows,'truncated':data['truncated'],'invalid_receipts':data['invalid_receipts'],
            'merged_native_pairs':len(suppressed)}

def account_label(profiles,aid):
    aid=safe_id(aid)
    return profile_labels(profiles).get(aid,'Gateway ID '+aid) if aid!='—' else 'Chưa xác minh'

def table_rows(projects,pid,all_projects,provider,gpt,gpt_stale,local,local_stale,other):
    names={p['id']:p['title'] for p in projects}
    scope=set(names) if all_projects else {pid} if pid in names else set()
    rows=[]
    def add(project,kind,profile,status,jid,ai,source,meta=None):
        if (project not in scope and not (all_projects and source=='GPT_GATEWAY' and project not in names)) or (provider!='ALL' and provider!=ai):return
        title=names.get(project,project or '—')
        from .cp07_monitor_time import timing
        rows.append((project,ai,source,(title,kind,profile,status,jid),timing(meta or {})))
    # Filter using project ID, never a title that may be shared by two projects.
    seen=set()
    for j in gpt.get('jobs',[]):
        jid=j.get('id')
        if not jid or jid in seen:continue
        seen.add(jid)
        r=job_rows(dict(gpt,jobs=[j]),projects)
        if r:
            x=r[0];add(j.get('project'),x[1],x[2],('[CŨ] ' if gpt_stale else '')+x[3],x[4],'GPT','GPT_GATEWAY',j)
    for x in local.get('jobs',[]):
        add(x['project'],x['kind'],x['profile'],('[CŨ] ' if local_stale else '')+x['status'],x['id'],x['provider'],'LOCAL_RECEIPT',x)
    for x in other:
        add(x['project'],x['kind'],x['profile'],x['status'],x['id'],x['provider'],'LOCAL_MEDIA',x)
    def order(item):
        project,ai,source,r,times=item
        state=str(r[3]).removeprefix('[CŨ] ').split(' · ',1)[0].upper()
        if state in ('RUNNING','QUEUED','SUBMIT_PENDING','SEND_CLAIMED','WAITING_PROVIDER','SENT_CONFIRMED','PROCESSING','DOWNLOADING','STARTED','PENDING','IN_PROGRESS','SUBMITTING'):rank=0
        elif state in ('FAILED','UNKNOWN','REFUSED') or any(x in str(r[3]) for x in ('REFUSED','INTEGRITY_ERROR','RECEIPT_CONFLICT','INVALID_JSON','RESPONSE_REVIEW_REQUIRED')):rank=1
        else:rank=2
        return (project!=pid,rank)
    # Stable order; no fabricated times, no cross-layer deduplication.
    rows.sort(key=order)
    return [r for _,_,_,r,_ in rows]

def table_rows_with_times(*args):
    # Preserve the existing public five-field contract for other consumers.
    projects,pid,all_projects,provider,gpt,gpt_stale,local,local_stale,other=args
    from .cp07_monitor_time import timing,duration
    meta={}
    for row in gpt.get('jobs',[])+local.get('jobs',[])+other:
        key=row.get('id')
        if key:meta[key]=timing(row)+(duration(row),)
    return [r+meta.get(r[4],('—','—','—','—')) for r in table_rows(*args)]
