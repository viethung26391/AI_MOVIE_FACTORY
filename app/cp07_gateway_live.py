"""Read-only authenticated gateway snapshots for monitoring, not scheduling.

Pool health is actual local gateway evidence, not a new remote account probe.
Known TEXT/ANALYSIS/MUSIC jobs are looked up by exact ID and attachment/prompt
hash. This is a bounded sample, not the gateway's entire task inventory.
Image/video generation continues to use the existing Studio job monitor.
"""
from pathlib import Path
import os,json,re,time
from .hf16_pool_view import pool_snapshot
from .cp07_live_snapshot import safe_id,safe_model,TASKS

HEX=re.compile(r'[a-f0-9]{64}\Z')
PENDING={'SUBMIT_PENDING','QUEUED','RUNNING','UNKNOWN'}
STATES=PENDING|{'COMPLETED','FAILED'}
STAGES=re.compile(r'[A-Za-z0-9_]{1,100}\Z')


def known_jobs(home,project_ids,*,scan_limit=3000,limit=8):
    """Bound filesystem work and prefer recently updated unresolved receipts."""
    home=Path(home).resolve();candidates={};scanned=0;truncated=False;invalid=0
    for pid in sorted(set(project_ids)):
        if safe_id(pid)!=pid:continue
        for root in (home/'hf16'/pid,home/'hf15'/pid,home/'fix01j'/pid,home/'gpt2api_link'/pid):
            if not root.is_dir() or root.is_symlink():continue
            stack=[root]
            while stack:
                folder=stack.pop()
                try:
                    with os.scandir(folder) as entries:
                        for ent in entries:
                            if scanned>=scan_limit:truncated=True;break
                            scanned+=1
                            if ent.is_dir(follow_symlinks=False):
                                if ent.name not in ('unified_text_v1','revision_intents','research_acquisition'):stack.append(Path(ent.path))
                                continue
                            if (ent.name=='request.json' and folder.parent==home/'hf16'/pid/'native_text_v1'
                                and ent.is_file(follow_symlinks=False)):
                                try:
                                    from .cp07_native_monitor import one,load
                                    status=folder/'status.json'
                                    if status.exists() and load(status,64_000).get('state') not in PENDING:continue
                                    r=one(folder,home/'hf16'/pid/'unified_text_v1')
                                    if r['state'] not in PENDING or r.get('semantic_state') in ('RECEIPT_CONFLICT','CONVERSATION_RECEIPT_CONFLICT'):continue
                                    if not HEX.fullmatch(r['id']) or not HEX.fullmatch(r['prompt_sha256']):raise ValueError('NATIVE_LOOKUP_ID')
                                    key=('TEXT',r['id'])
                                    row={'id':r['id'],'kind':'TEXT','task':r['task'],'project_id':pid,'sha256':r['prompt_sha256'],'mtime':r['updated_at']}
                                    if key in candidates and (candidates[key]['sha256']!=row['sha256'] or candidates[key]['project_id']!=pid):
                                        candidates[key]['conflict']=True
                                    elif key not in candidates or (not candidates[key].get('conflict') and row['mtime']>candidates[key]['mtime']):candidates[key]=row
                                except (OSError,ValueError,TypeError,KeyError,AttributeError):invalid+=1
                                continue
                            if not ent.name.endswith('.json') or not HEX.fullmatch(ent.name[:-5]) or not ent.is_file(follow_symlinks=False):continue
                            try:
                                st=ent.stat(follow_symlinks=False)
                                if not 0<st.st_size<=4_000_000:continue
                                with open(ent.path,'rb') as f:raw=f.read(4_000_001)
                                if len(raw)>4_000_000:continue
                                r=json.loads(raw)
                                if not isinstance(r,dict) or r.get('id')!=ent.name[:-5]:continue
                                if r.get('state') not in PENDING:continue
                                if r.get('provider')=='MUSE' and r.get('task') in TASKS and isinstance(r.get('prompt_sha256'),str) and HEX.fullmatch(r['prompt_sha256']):
                                    kind='TEXT';sha=r['prompt_sha256'];task=r['task']
                                elif r.get('mode') in ('ANALYSIS','MUSIC') and isinstance(r.get('input_sha256'),str) and HEX.fullmatch(r['input_sha256']):
                                    kind='MEDIA';sha=r['input_sha256'];task=r['mode']
                                else:continue
                                key=(kind,r['id'])
                                row={'id':r['id'],'kind':kind,'task':task,'project_id':pid,'sha256':sha,'mtime':st.st_mtime}
                                if key in candidates and (candidates[key]['sha256']!=sha or candidates[key]['project_id']!=pid):
                                    candidates[key]['conflict']=True
                                elif key not in candidates or (not candidates[key].get('conflict') and st.st_mtime>candidates[key]['mtime']):candidates[key]=row
                            except (OSError,ValueError,TypeError,KeyError):invalid+=1
                except OSError:invalid+=1
                if truncated:break
            if truncated:break
        if truncated:break
    rows=sorted((x for x in candidates.values() if not x.get('conflict')),key=lambda x:-x['mtime'])
    return rows[:limit],truncated or len(rows)>limit,invalid+sum(bool(x.get('conflict')) for x in candidates.values())


def lookup(client,job):
    text=job['kind']=='TEXT'
    path=('/v1/hf16/text/jobs/' if text else '/v1/hf15/tasks/')+job['id']
    r=client._request('GET',path,timeout=2)
    state=r.get('state')
    if r.get('id')!=job['id'] or r.get('prompt_sha256' if text else 'input_sha256')!=job['sha256'] or state not in STATES:
        raise ValueError('MUSE_JOB_IDENTITY')
    if not text and r.get('mode')!=job['task']:raise ValueError('MUSE_JOB_MODE')
    aid=safe_id(r.get('account_id'))
    stage=r.get('stage')
    if not isinstance(stage,str) or not STAGES.fullmatch(stage):stage='—'
    return {k:job[k] for k in ('id','kind','task','project_id')}|{'state':state,'account_id':aid,'stage':stage,
            'source':'GATEWAY_JOB_GET','observed_at':time.time()}


def gateway_snapshot(client,home,project_ids):
    pool=pool_snapshot(client);pool_at=time.time()
    candidates,truncated,invalid=known_jobs(home,project_ids)
    jobs=[];errors=0
    for j in candidates:
        try:jobs.append(lookup(client,j))
        except Exception:errors+=1
    return {'jobs':jobs,'accounts':pool['accounts'],'pool_at':pool_at,
            'persistence_error':pool['persistence_error'],'media_protocol':pool['media_protocol'],'truncated':truncated,
            'invalid_receipts':invalid,'lookup_errors':errors}


def profile_labels(profiles):
    """Do not infer profile from ordering, email or a duplicate mapping."""
    labels={}
    for p in profiles:
        aid=safe_id(p.get('gateway_account_id'));label=p.get('label')
        if aid=='—' or not isinstance(label,str) or not label.strip():continue
        labels.setdefault(aid,[]).append(label[:80])
    # A duplicate display name also cannot distinguish two accounts.
    from collections import Counter
    counts=Counter(v[0].strip().casefold() for v in labels.values() if len(v)==1)
    return {k:v[0] for k,v in labels.items() if len(v)==1 and counts[v[0].strip().casefold()]==1}


def account_rows(data,profiles,*,stale=False,now=None):
    now=time.time() if now is None else now
    stale=stale or now-data.get('pool_at',0)>15
    names=profile_labels(profiles);out=[]
    for a in data.get('accounts',[]):
        aid=a['account_id']
        matched=[j for j in data.get('jobs',[]) if j['account_id']==aid and j['state']=='RUNNING' and now-j['observed_at']<=15]
        # Busy lease and running job are different observations; only bind a
        # currently observed RUNNING job to an account that the pool says is busy.
        task=' · '.join(j['task']+' / '+j['id'][:10] for j in matched) if a['busy'] and matched and not stale else 'Chưa xác định' if a['busy'] else '—'
        out.append({'profile':names.get(aid,'Gateway ID '+aid),'account_id':aid,'state':a['state'],
                    'busy':a['busy'],'cooldown':a['cooldown_remaining_sec'],'proxy_errors':a['proxy_error_count'],
                    'image':a['image'],'video':a['video'],'task':task,'stale':stale})
    return out


def gpt_counts(data,stale):
    if stale or not data:return None
    jobs={j['id']:j.get('state') for j in data.get('jobs',[]) if isinstance(j,dict) and isinstance(j.get('id'),str)}
    return {'running':sum(s=='RUNNING' for s in jobs.values()),'queued':sum(s=='QUEUED' for s in jobs.values())}
