"""Privacy-safe diagnostic ZIP. Never includes raw gateway logs, cookies, keys or paths."""
import sys,struct,platform,json,zipfile,re,importlib.metadata,datetime,csv,io
from collections import Counter
from pathlib import Path
from .contracts import sha256,dump_json,utcnow

def category(error):
    s=str(error or '').lower()
    if re.search(r'\b503\b',s):return 'HTTP_503_UNAVAILABLE_CAUSE_UNKNOWN'
    if re.search(r'\b429\b',s):return 'HTTP_429_RATE_LIMIT'
    if re.search(r'\b(401|403)\b',s):return 'AUTH_OR_ACCESS'
    if 'metadata_errors' in s:return 'PYAV_COMPATIBILITY'
    if 'timeout' in s or 'timed out' in s:return 'TIMEOUT_UNKNOWN'
    if 'proxy' in s:return 'PROXY_RELATED_UNVERIFIED'
    if 'episode_id' in s:return 'EPISODE_FORMAT'
    return 'OTHER' if s else ''

def export(store,pid,path,start='',end='',gateway_port=None,profile_id=''):
    # Project-local dates in Vietnam, converted from ISO UTC timestamps.
    tz=datetime.timezone(datetime.timedelta(hours=7))
    if start:datetime.date.fromisoformat(start)
    if end:datetime.date.fromisoformat(end)
    if start and end and start>end:raise ValueError('Khoảng ngày sai')
    def include(t):
        try:d=datetime.datetime.fromisoformat(t).astimezone(tz).date().isoformat()
        except (TypeError,ValueError):return not(start or end)
        return (not start or d>=start) and (not end or d<=end)
    events=[{'time':x['time'],'kind':x['kind'],'category':category(x['detail'])} for x in store.events(pid,10000) if include(x['time'])]
    from .production_control import identity
    jobs=[identity(store,j['id'])|{k:j[k] for k in ('id','shot_id','kind','status','created_at','updated_at')}|{'category':category(j['error'])} for j in store.jobs(pid) if include(j['updated_at']) or include(j['created_at'])]
    if profile_id:jobs=[j for j in jobs if j['profile_id']==profile_id]
    versions={}
    for n in ('PySide6','requests','faster-whisper','av','onnxruntime','ctranslate2','playwright'):
        try:versions[n]=importlib.metadata.version(n)
        except importlib.metadata.PackageNotFoundError:versions[n]='NOT_INSTALLED'
    data={'created_at':utcnow(),'python':platform.python_version(),'bits':struct.calcsize('P')*8,'versions':versions,'gateway_port_listening':gateway_port,'start_VN':start,'end_VN':end,'profile_filter':profile_id,'job_status_counts':dict(Counter(j['status'] for j in jobs)),'limitation':'Raw logs and free text excluded for privacy; 503 cause not established; events capped at 10000.'}
    files={'environment.json':dump_json(data),'jobs.json':dump_json(jobs),'events.json':dump_json(events)}
    timeline=[{k:r[k] for k in ('run_id','ts','stage','target','job_id','profile_label')} for r in store.many('SELECT * FROM r8_control_events WHERE project_id=? ORDER BY id',(pid,)) if include(r['ts'])]
    if profile_id:
        timeline=[r for r in timeline if r['job_id'] and identity(store,r['job_id'])['profile_id']==profile_id]
        files['events.json']=dump_json([])  # Generic system events cannot be attributed to a profile.
    files['production_timeline.json']=dump_json(timeline)
    # Include dated event counts separately from job snapshot status counts.
    summary={}
    for j in jobs:
        key=j['profile_id'] or j['profile_label'];v=summary.setdefault(key,{'profile_id':j['profile_id'],'current_label':j['current_label'] or j['profile_label'],'job_snapshot_counts':{},'kinds':{}})
        v['job_snapshot_counts'][j['status']]=v['job_snapshot_counts'].get(j['status'],0)+1
        v['kinds'][j['kind']]=v['kinds'].get(j['kind'],0)+1
    files['muse_profile_summary.json']=dump_json(list(summary.values()))
    buf=io.StringIO();cols=['profile_id','profile_label','current_label','id','shot_id','kind','status','created_at','updated_at','category'];writer=csv.DictWriter(buf,fieldnames=cols);writer.writeheader()
    # Excel formula injection protection for user-assigned names and other text.
    for j in jobs:writer.writerow({k:("'"+str(j[k]) if str(j[k]).lstrip().startswith(('=','+','-','@','\t','\r')) else j[k]) for k in cols})
    files['muse_jobs.csv']=buf.getvalue().encode('utf-8-sig')
    if not profile_id:
        records=[]
        for ep in dict.fromkeys(s['episode_id'] for s in store.scenes(pid)):
            from .r8_engine import film_record
            r=film_record(store.path.parent,pid,ep)
            if r:records.append({'episode':ep,'sha256':r.get('sha256'),'approved':r.get('approved'),'output_metadata':r.get('output_metadata'),'warnings_categories':[category(x) for x in r.get('warnings',[])],'subtitles':{k:v.get('sha256') for k,v in r.get('subtitles',{}).items()},'editing_tracks':{k:v.get('sha256') for k,v in r.get('editing_tracks',{}).items()}})
        files['film_output_summary.json']=dump_json(records)
    # Only structured, non-secret Canvas lifecycle entries, never raw crash traces.
    try:
        trace=(store.path.parent/'diagnostics'/'canvas_events.jsonl').read_bytes()[-128000:]
        records=[]
        for line in trace.splitlines():
            try:r=json.loads(line)
            except (ValueError,UnicodeError):continue
            if isinstance(r,dict):records.append({k:r[k] for k in ('ts','stage','error_type','count','nodes','force','code') if k in r})
        files['canvas_events.json']=dump_json(records[-1000:])
    except OSError:pass
    # R8 checkpoint: include only structured state/counters, no raw error text or paths.
    try:
        state=json.loads((store.path.parent/'r8'/pid/'run.json').read_text(encoding='utf-8'))
        files['r8_run.json']=dump_json({k:state.get(k) for k in ('mode','status','episode','paid_submits','budget','updated_at','last_qc')}|{'error_categories':[category(x) for x in state.get('errors',[])]})
    except (OSError,ValueError,TypeError):pass
    if not profile_id:
        qc=[]
        for row in store.many('SELECT shot_id,media_hash,prompt_hash,report FROM r7_audio WHERE project_id=?',(pid,)):
            try:r=json.loads(row['report'])
            except (ValueError,TypeError):continue
            qc.append({k:row[k] for k in ('shot_id','media_hash','prompt_hash')}|{k:r.get(k) for k in ('flags','status','asr_uncertain','text_similarity','speech_span_seconds','target_seconds','duration_seconds','language_detected','asr_passes')})
        files['audio_qc_summary.json']=dump_json(qc)
    if not profile_id:
        root=store.path.parent/'hf14'/pid/'job_evidence';evidence=[];versions=[]
        for j in jobs:
            fp=root/(j['id']+'.json')
            try:
                rec=json.loads(fp.read_text(encoding='utf-8'))
                if rec.get('job_id')==j['id']:evidence.append({k:rec.get(k) for k in ('job_id','target','kind','prompt_sha256','references','size','duration')})
            except (OSError,ValueError,TypeError):pass
            a=store.one('SELECT n.slot_id,l.asset_id,l.sha256,l.role,l.approved FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.job_id=? AND n.project_id=?',(j['id'],pid))
            if a:versions.append({'job_id':j['id'],**a})
        files['hf14_job_evidence.json']=dump_json(evidence)
        files['hf14_asset_versions.json']=dump_json(versions)
    files['manifest.json']=dump_json({'files':[{'path':k,'sha256':sha256(v),'bytes':len(v)} for k,v in files.items()]})
    path=Path(path)
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in files.items():z.writestr(k,v)
    return path
