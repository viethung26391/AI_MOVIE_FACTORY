"""Unified monitor presentation. Read-only; evidence layers are not job counts."""
from .hf16_live import job_rows
from .cp07_muse_monitor_rows import text_monitor_rows
from .cp07_live_snapshot import snapshot,safe_id
from .cp07_gateway_live import profile_labels

def local_snapshot(home,projects,profiles):
    rows=[]
    for pid in projects:
        text,_=text_monitor_rows(home,pid,profiles)
        for x in text:
            rows.append({'project':pid,'kind':'MUSE TEXT · '+x['shot_id'],
                'profile':x['profile'],'status':x['status'],'id':x['id'],'provider':'MUSE'})
    data=snapshot(home,projects)
    # Router and exchange rows can refer to the same task. Keep layers explicit.
    for x in data['jobs']:
        rows.append({'project':x['project_id'],'kind':x['provider']+' · '+x['layer']+' · '+x['task'],
            'profile':' / '.join([x['connection'],x['model']]),
            'status':x['state']+(' · Receipt cũ' if x['stale_claim'] else ''),
            'id':x['id'],'provider':x['provider']})
    return {'jobs':rows,'truncated':data['truncated'],'invalid_receipts':data['invalid_receipts']}

def account_label(profiles,aid):
    aid=safe_id(aid)
    return profile_labels(profiles).get(aid,'Gateway ID '+aid) if aid!='—' else 'Chưa xác minh'

def table_rows(projects,pid,all_projects,provider,gpt,gpt_stale,local,local_stale,other):
    names={p['id']:p['title'] for p in projects}
    scope=set(names) if all_projects else {pid} if pid in names else set()
    rows=[]
    def add(project,kind,profile,status,jid,ai,source):
        if (project not in scope and not (all_projects and source=='GPT_GATEWAY' and project not in names)) or (provider!='ALL' and provider!=ai):return
        title=names.get(project,project or '—')
        rows.append((project,ai,source,(title,kind,profile,status,jid)))
    # Filter using project ID, never a title that may be shared by two projects.
    seen=set()
    for j in gpt.get('jobs',[]):
        jid=j.get('id')
        if not jid or jid in seen:continue
        seen.add(jid)
        r=job_rows(dict(gpt,jobs=[j]),projects)
        if r:
            x=r[0];add(j.get('project'),x[1],x[2],('[CŨ] ' if gpt_stale else '')+x[3],x[4],'GPT','GPT_GATEWAY')
    for x in local.get('jobs',[]):
        add(x['project'],x['kind'],x['profile'],('[CŨ] ' if local_stale else '')+x['status'],x['id'],x['provider'],'LOCAL_RECEIPT')
    for x in other:
        add(x['project'],x['kind'],x['profile'],x['status'],x['id'],x['provider'],'LOCAL_MEDIA')
    def order(item):
        project,ai,source,r=item
        state=str(r[3]).removeprefix('[CŨ] ').split(' · ',1)[0].upper()
        if state in ('RUNNING','QUEUED','SUBMIT_PENDING','SEND_CLAIMED','WAITING_PROVIDER','SENT_CONFIRMED','PROCESSING','DOWNLOADING'):rank=0
        elif state in ('FAILED','UNKNOWN','REFUSED') or 'REFUSED' in str(r[3]):rank=1
        else:rank=2
        return (project!=pid,rank)
    # Stable order; no fabricated times, no cross-layer deduplication.
    rows.sort(key=order)
    return [r for _,_,_,r in rows]
