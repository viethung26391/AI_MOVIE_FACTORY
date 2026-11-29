"""HF02 additive control records. Never infer an account from email, ordering or capacity."""
import json, time, uuid, zipfile, re, os, tempfile
from pathlib import Path
from .contracts import utcnow, sha256, dump_json
from .progress import clean_progress_detail

def install(store):
    store.db.executescript('''CREATE TABLE IF NOT EXISTS r8_job_identity(job_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, profile_label TEXT NOT NULL, gateway_id TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS r8_control_events(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, run_id TEXT NOT NULL, ts TEXT NOT NULL, stage TEXT NOT NULL, target TEXT NOT NULL, job_id TEXT NOT NULL, profile_label TEXT NOT NULL, detail TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS r8_control_project ON r8_control_events(project_id,id);
    CREATE TABLE IF NOT EXISTS r8_identity_conflicts(job_id TEXT PRIMARY KEY,ts TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS r8_output_options(project_id TEXT PRIMARY KEY,burn INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS r8_import_history(id INTEGER PRIMARY KEY AUTOINCREMENT,project_id TEXT NOT NULL,request_id TEXT NOT NULL,report_path TEXT NOT NULL,source_sha256 TEXT NOT NULL,ts TEXT NOT NULL);''')

def bind_identity(store,jid,response):
    # Only an explicit job-level account_id/accountId, not account pool metadata or email.
    raw=response.get('gateway_raw',response)
    if not isinstance(raw,dict):return
    # New media jobs may rotate before send; only terminal account binding is immutable.
    if isinstance(raw.get('media_recovery'),dict) and raw['media_recovery'].get('protocol')=='HF16_MEDIA_RECOVERY_V1' and raw.get('status') not in ('completed','failed','success','done','succeeded'):return
    values={str(raw[k]) for k in ('account_id','accountId','account') if isinstance(raw.get(k),(str,int)) and not isinstance(raw[k],bool) and raw[k]}
    if len(values)>1:raise ValueError('Gateway báo nhiều Account ID cho một job')
    if len(values)!=1:return
    account=values.pop()
    old=store.one('SELECT * FROM r8_job_identity WHERE job_id=?',(jid,))
    if old:
        if old['gateway_id']!=account:raise ValueError('Gateway báo Account ID khác cho cùng job; cần xác minh')
        return
    profiles=[p for p in store.login_profiles() if p['gateway_account_id']==account]
    if len(profiles)!=1:return
    p=profiles[0]
    with store.transaction():store.db.execute('INSERT INTO r8_job_identity VALUES(?,?,?,?)',(jid,p['id'],p['label'],account))

def record_identity_conflict(store,jid):
    with store.transaction():store.db.execute('INSERT OR REPLACE INTO r8_identity_conflicts VALUES(?,?)',(jid,utcnow()))

def output_options(store,pid):
    row=store.one('SELECT burn FROM r8_output_options WHERE project_id=?',(pid,))
    return {'burn':bool(row and row['burn'])}

def set_output_options(store,pid,burn):
    with store.transaction():store.db.execute('INSERT OR REPLACE INTO r8_output_options VALUES(?,?)',(pid,int(bool(burn))))

def identity(store,jid):
    if store.one('SELECT job_id FROM r8_identity_conflicts WHERE job_id=?',(jid,)):
        return {'profile_id':'','profile_label':'MUSE ID MÂU THUẪN – CẦN ĐỐI SOÁT','current_label':''}
    row=store.one('SELECT * FROM r8_job_identity WHERE job_id=?',(jid,))
    if not row:
        job=store.one('SELECT status,response_json FROM muse_jobs WHERE id=?',(jid,))
        if job and job['status'].lower() in ('started','queued','pending','running','processing','in_progress'):
            try:
                response=json.loads(job['response_json']);raw=response.get('gateway_raw',response)
                recovery=raw.get('media_recovery') or {};history=recovery.get('history') or []
                if recovery.get('protocol')=='HF16_MEDIA_RECOVERY_V1' and history:
                    aid=history[-1].get('account_id')
                    profiles=[p for p in store.login_profiles() if aid and p['gateway_account_id']==aid]
                    if len(profiles)==1:return {'profile_id':profiles[0]['id'],'profile_label':profiles[0]['label']+' (gateway báo gần nhất)','current_label':profiles[0]['label']}
            except (ValueError,TypeError,KeyError,AttributeError):pass
        return {'profile_id':'','profile_label':'CHƯA XÁC ĐỊNH PROFILE','current_label':''}
    p=store.login_profile(row['profile_id'])
    return {'profile_id':row['profile_id'],'profile_label':row['profile_label'],'current_label':p['label'] if p else ''}

def event(store,pid,run,stage,target='',jid='',detail=''):
    # No gateway raw, tokens or free-form errors in the exportable timeline.
    name=identity(store,jid)['profile_label'] if jid else ''
    with store.transaction():store.db.execute('INSERT INTO r8_control_events(project_id,run_id,ts,stage,target,job_id,profile_label,detail) VALUES(?,?,?,?,?,?,?,?)',(pid,run,utcnow(),stage,target,jid,name,clean_progress_detail(detail)))

def audit_plan(store,pid,manifest,plan,read_json):
    """Independent bounded checks after ZIP integrity verification. Not a replacement for strict validators."""
    rows=[]
    def add(code,ok,detail):rows.append({'code':code,'status':'NOT_VERIFIED' if ok is None else 'PASS' if ok else 'FAIL','detail':detail})
    add('A01',True,'ZIP SHA-256 / manifest verified')
    add('A02',True,'Manifest matches verified archive members')
    add('A03',manifest.get('schema_version')=='3.0','Schema 3.0')
    add('A04',plan.get('workflow_version')=='7.0','Runtime 7.0')
    add('A05',plan.get('project_id')==pid,'Project ID')
    req=store.one('SELECT * FROM package_requests WHERE request_id=?',(str(plan.get('request_id','')),))
    add('A06',bool(req and req['project_id']==pid),'Request belongs to project')
    proj=store.project(pid)
    add('A07',bool(req and proj and req['base_revision']==plan.get('base_revision')==proj['revision']),'Revision')
    add('A11',plan.get('assets')==[],'No external media in native result')
    add('A08',not bool(store.one('SELECT id FROM proposals WHERE request_id=?',(str(plan.get('request_id','')),))),'Request not already staged/applied')
    lists={k:plan.get(k) for k in ('characters','environments','scenes','shots','asset_slots')}
    for k,v in lists.items():add('STRUCT_'+k,isinstance(v,list) and all(isinstance(x,dict) for x in v),k)
    if isinstance(lists['scenes'],list) and isinstance(lists['shots'],list):
        scenes=[s for s in lists['scenes'] if isinstance(s,dict)];shots=[s for s in lists['shots'] if isinstance(s,dict)]
        for i,s in enumerate(scenes):
            key=str(s.get('key',''))[:120]; ep=str(s.get('episode_id',''))
            add('F01',None if ep=='EP01' else bool(re.fullmatch(r'S\d{2}E\d{2}',ep)),f'Scene #{i+1} {key}: episode_id')
            durations=[x.get('estimated_seconds') for x in shots if x.get('scene_key')==s.get('key')]
            add('F05',bool(durations and all(type(x) in (int,float) for x in durations) and sum(durations)==s.get('estimated_seconds')),f'Scene #{i+1} {key}: sum Shot durations')
        for i,s in enumerate(shots):
            add('F04',s.get('estimated_seconds') in (5,6,8,10),f'Shot #{i+1}: 5/6/8/10 seconds')
            for f in ('camera','action','lighting','audio','continuity_in','continuity_out'):
                add('F_'+f,bool(s.get(f)),f'Shot #{i+1}: {f}')
            add('E10',isinstance(s.get('reference_asset_keys'),list) and 1<=len(s['reference_asset_keys'])<=10,f'Shot #{i+1}: references')
    # Run independent checks on structurally safe subsets; semantic evidence remains unverified.
    if all(isinstance(v,list) and all(isinstance(x,dict) for x in v) for v in lists.values()):
        from .production import REQUIRED_DOCS
        from .native import DOCS
        names={x.get('path') for x in manifest.get('files',[]) if isinstance(x,dict)}
        add('A09',set(REQUIRED_DOCS+tuple(DOCS))<=names,'Required documents present (not artistic quality)')
        add('A10',True,'Archive entry allowlist, size and special-file checks passed')
        add('F03',bool(lists['shots']) and all(any(sh.get('scene_key')==sc.get('key') for sh in lists['shots']) for sc in lists['scenes']),'Each scene has at least one planned shot')
        slots={s.get('asset_key'):s for s in lists['asset_slots'] if isinstance(s.get('asset_key'),str)}
        for typ,k,code in [('character','characters','E01'),('environment','environments','E02')]:
            for owner in lists[k]:
                a=slots.get(owner.get('master_asset_key'),{}) if isinstance(owner.get('master_asset_key'),str) else {}
                add(code,a.get('owner_type')==typ and a.get('owner_key')==owner.get('key') and a.get('role')=='master',str(owner.get('key'))[:100]+': Master slot owner')
        for sh in lists['shots']:
            refs=sh.get('reference_asset_keys');first=sh.get('first_keyframe_asset_key')
            if isinstance(refs,list) and all(isinstance(x,str) for x in refs):
                add('E07',bool(refs) and all(x in slots for x in refs),'Shot '+str(sh.get('key'))[:100]+': ref slots exist')
                add('E11',bool(refs) and refs[0]==first and slots.get(first,{}).get('owner_key')==sh.get('key'),'Opening keyframe')
            add('F19',isinstance(sh.get('prompt'),str) and 0<len(sh['prompt'].strip())<=5000,'Prompt length only; Muse feasibility not verified')
            # Length alone is not evidence of full Muse prompt compatibility.
            rows[-1]['code']='PROMPT_LENGTH'
        add('E16',all(isinstance(s.get('role'),str) and not s['role'].startswith('pro_') for s in lists['asset_slots']),'No runtime-only pro_* roles in GPT result')
        try:
            jd=read_json('production/image_jobs.json');jobs=jd['jobs'];keys=set(slots)
            if not isinstance(jobs,list) or not all(isinstance(j,dict) for j in jobs):raise ValueError('image jobs')
            add('E12',all(isinstance(j.get('prompt'),str) and 0<len(j['prompt'].strip())<=5000 and isinstance(j.get('negative_prompt',''),str) and len(j.get('negative_prompt',''))<=1000 for j in jobs),'Image/negative prompt bounds')
            graph={j['output_asset_key']:j.get('depends_on_asset_keys') for j in jobs}
            refs_ok=all(isinstance(v,list) and all(isinstance(x,str) and x in keys and x!=k for x in v) for k,v in graph.items())
            add('E13',refs_ok,'Dependency slot existence (additional strict validator checks reference/lock requirements)')
            if refs_ok:
                done=keys-set(graph)
                while True:
                    ready={k for k,v in graph.items() if set(v)<=done}-done
                    if not ready:break
                    done|=ready
                add('E14',set(graph)<=done,'Dependency DAG')
            add('G10',plan.get('assets')==[] and all(j.get('generation_engine')=='MUSE' for j in jobs),'Muse-only declared media jobs')
        except (KeyError,TypeError,ValueError):add('IMAGE_JOB_STRUCTURE',False,'Image job document invalid')
    if req and req['project_id']==pid:
        try:
            with zipfile.ZipFile(req['path']) as z:
                task_data=z.read('task.json'); m=json.loads(z.read('manifest.json')); entry=next(x for x in m['files'] if x['path']=='task.json')
                if entry['sha256']!=sha256(task_data) or entry['bytes']!=len(task_data):raise ValueError('request hash')
                task=json.loads(task_data)
            from .dialogue_r7 import validate_plan
            from .cinema_policy import validate_sheets,POLICY
            try:validate_sheets(plan,required=task.get('professional_master_policy')==POLICY);add('HF05_GPT_MASTER_PROMPTS',True,'Negotiated GPT Master prompts')
            except (ValueError,KeyError,TypeError) as ex:add('HF05_GPT_MASTER_PROMPTS',False,clean_progress_detail(ex))
            pol=task['dialogue_policy'];add('B07',plan.get('dialogue_policy',{}).get('language')==pol.get('language'),'Dialogue language from REQUEST')
            add('B08',plan.get('dialogue_policy',{}).get('mode')==pol.get('mode'),'Dialogue mode from REQUEST')
            add('B09',plan.get('dialogue_policy',{}).get('subtitles')==pol.get('subtitles'),'Subtitle settings from REQUEST')
            validate_plan(plan,pol);add('D_POLICY',True,'Dialogue Lock / coverage policy validator')
            from .hf16_adaptive import issues
            for estimate in issues(plan,pol):
                if estimate['overflow_ms']>0:
                    rows.append({'code':'D_ESTIMATE','status':estimate['status'],'detail':json.dumps(estimate,ensure_ascii=False)})
            for code,label in [('D01','language'),('D04','planned speech coverage; not measured audio'),('D05','text estimate'),('D06','fits planned duration'),('D07','no planned overlap'),('D08','dialogue IDs'),('D10','verbatim prompt'),('D11','voice profile fields'),('D12','delivery instruction'),('D20','no fabricated verified timing')]:add(code,True,'Strict V7 validator: '+label)
        except Exception as ex:add('D_POLICY',False,clean_progress_detail(ex))
    for code,label in [('C_ART','Script / hook / emotion'),('D_ART','Natural dialogue / acting'),('G_SKILL','Actual skill use'),('E_VISUAL','Visual identity / continuity')]:add(code,None,label+' — requires semantic/media review')
    return rows

def _verified_original(path,expected,limit=64*1024*1024):
    """Bounded exact original. Never embed unsafe/corrupt archives or execute content."""
    from .production import _check_member, MAX_FILES, MAX_DOCUMENT, MAX_MEDIA, MAX_RATIO, MEDIA_TYPES
    path=Path(path)
    if not path.is_file() or path.stat().st_size>limit:raise ValueError('Original missing or exceeds 64 MiB report limit')
    data=path.read_bytes()
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist();names=[i.filename for i in infos]
        if not infos or len(infos)>MAX_FILES or len({n.casefold() for n in names})!=len(names) or sum(i.file_size for i in infos)>limit:raise ValueError('Original size/entries invalid')
        verified={}
        for i in infos:
            n=i.filename;_check_member(n);ext=Path(n).suffix.lower();media=n.startswith('assets/')
            if i.is_dir() or i.flag_bits&1 or (i.external_attr>>16)&0o170000 not in (0,0o100000):raise ValueError('Unsafe original entry')
            if ext not in (MEDIA_TYPES if media else {'.json','.md','.txt','.srt','.vtt','.csv'}):raise ValueError('Original contains unsupported entry')
            if i.file_size>(MAX_MEDIA if media else MAX_DOCUMENT) or i.file_size>max(1,i.compress_size)*MAX_RATIO:raise ValueError('Original entry limit')
            b=z.read(i);verified[n]=(len(b),sha256(b))
        m=json.loads(z.read('manifest.json'))
        if m.get('contract')!='HUNGPV_MOVIE_ZIP' or m.get('package_type')!=expected or m.get('schema_version')!='3.0':raise ValueError('Original contract mismatch')
        entries=m.get('files',[]);listed={x['path']:(x['bytes'],x['sha256']) for x in entries}
        if len(listed)!=len(entries) or listed!={k:v for k,v in verified.items() if k!='manifest.json'}:raise ValueError('Original manifest/hash mismatch')
        payload=json.loads(z.read('task.json' if expected=='REQUEST' else 'result.json'))
        if any(m.get(k)!=payload.get(k) for k in ('project_id','request_id','base_revision','task_type')):raise ValueError('Original identity mismatch')
    return data,m,payload

def _changes(a,b,path='$',out=None):
    if out is None:out=[]
    if len(out)>=1000:return out
    if type(a)!=type(b):out.append(path);return out
    if isinstance(a,dict):
        for k in sorted(set(a)|set(b)):
            if len(out)>=1000:break
            if k not in a or k not in b:out.append(path+'.'+k)
            else:_changes(a[k],b[k],path+'.'+k,out)
    elif isinstance(a,list):
        for i in range(max(len(a),len(b))):
            if len(out)>=1000:break
            if i>=len(a) or i>=len(b):out.append(f'{path}[{i}]')
            else:_changes(a[i],b[i],f'{path}[{i}]',out)
    elif a!=b:out.append(path)
    return out

def report_zip(store,pid,rows,outcome,source_hash='',error='',source_path=None):
    root=store.path.parent/'diagnostics'/'gpt_import';root.mkdir(parents=True,exist_ok=True)
    dest=root/(uuid.uuid4().hex+'_IMPORT_REPORT.zip');files={};rid='';notes=[];comparison={}
    from .checklist_registry import summarize
    if source_path:
        try:
            data,m,plan=_verified_original(source_path,'PRODUCTION_PACKAGE')
            if m['project_id']!=pid or (source_hash and sha256(data)!=source_hash):raise ValueError('Result project/hash mismatch')
            rid=m['request_id'];files['ORIGINAL_RESULT.zip']=data
            req=store.one('SELECT * FROM package_requests WHERE request_id=? AND project_id=?',(rid,pid))
            if req:
                try:
                    data,rm,task=_verified_original(req['path'],'REQUEST')
                    if rm['project_id']!=pid or rm['request_id']!=rid:raise ValueError('Request identity mismatch')
                    files['ORIGINAL_REQUEST.zip']=data
                except Exception:notes.append('REQUEST không thể xác minh hoặc vượt giới hạn; cần gửi riêng.')
            else:notes.append('Không tìm thấy REQUEST tương ứng.')
            prev=store.one('SELECT * FROM r8_import_history WHERE project_id=? AND request_id=? ORDER BY id DESC LIMIT 1',(pid,rid))
            if prev:
                try:
                    import io
                    with zipfile.ZipFile(prev['report_path']) as z:
                        old_data=z.read('ORIGINAL_RESULT.zip');old_report=json.loads(z.read('IMPORT_REPORT.json'))
                    with zipfile.ZipFile(io.BytesIO(old_data)) as z:old=json.loads(z.read('result.json'))
                    oldfail={x['code'] for x in old_report['checks'] if x['status']=='FAIL'};newfail={x['code'] for x in rows if x['status']=='FAIL'}
                    comparison={'previous_sha256':prev['source_sha256'],'changed_json_paths':_changes(old,plan),'no_longer_reported_failed':sorted(oldfail-newfail),'still_failed':sorted(oldfail&newfail),'new_failed':sorted(newfail-oldfail),'note':'Code-level comparison, not proof of repair or artistic equivalence; paths capped at 1000.'}
                except Exception:notes.append('Không đọc được lần kiểm định trước.')
        except Exception:notes.append('RESULT không an toàn, không khớp hash hoặc vượt giới hạn; không đính kèm tự động.')
    data={'project_id':pid,'request_id':rid,'created_at':utcnow(),'source_sha256':source_hash,'outcome':outcome,'checklist':summarize(rows,outcome),'checks':rows,'strict_error':clean_progress_detail(error),'originals_included':list(files),'notes':notes,'revision_comparison':comparison,'limitation':'109-item catalog; only evidence-backed checks are PASS. Semantic and media checks remain NOT_VERIFIED.'}
    files['IMPORT_REPORT.json']=dump_json(data)
    files['READ_ME_GPT.md']=('# Kiểm định IMPORT\nZIP có thể chứa yêu cầu và kịch bản gốc do người dùng cung cấp. Chỉ gửi vào GPT Project phù hợp. Đọc IMPORT_REPORT.json, ORIGINAL_REQUEST.zip và ORIGINAL_RESULT.zip nếu có. Không chạy mã; sửa FAIL/strict_error, bảo toàn ID/revision và phần hợp lệ. Kiểm tra changed_json_paths. NOT_VERIFIED không phải PASS. Nếu thiếu gói gốc, yêu cầu đúng file. Trả ZIP đúng V7 runtime 7.0 schema 3.0.\n').encode()
    files['SHA256_MANIFEST.json']=dump_json({'files':[{'path':k,'sha256':sha256(v),'bytes':len(v)} for k,v in files.items()]})
    tmp=dest.with_suffix('.tmp')
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            for k,v in files.items():z.writestr(k,v)
        os.replace(tmp,dest)
    finally:tmp.unlink(missing_ok=True)
    if rid:
        with store.transaction():store.db.execute('INSERT INTO r8_import_history(project_id,request_id,report_path,source_sha256,ts) VALUES(?,?,?,?,?)',(pid,rid,str(dest),source_hash,utcnow()))
    return dest
