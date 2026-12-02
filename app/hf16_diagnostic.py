"""Project-scoped opt-in diagnostic export. No arbitrary file traversal or raw DB.
The content is sensitive creative material; explicit UI confirmation required.
"""
import hashlib, json, re, sqlite3, zipfile, tempfile, os
from pathlib import Path
from contextlib import closing

ID=re.compile(r'[A-Za-z0-9_-]{1,120}\Z')
HASH=re.compile(r'[0-9a-f]{64}\Z')
LIMIT=48*1024*1024

def export(store,home,pid,target):
    if not ID.fullmatch(pid) or not store.project(pid):raise ValueError('Invalid project')
    home=Path(home).resolve();target=Path(target);entries={};missing=[];total=0
    def add(name,raw):
        nonlocal total
        b=raw if isinstance(raw,bytes) else json.dumps(raw,ensure_ascii=False,indent=2,allow_nan=False).encode()
        if len(b)>4*1024*1024 or total+len(b)>LIMIT:missing.append(name+' — size limit');return
        if name in entries:raise ValueError('Duplicate diagnostic entry')
        entries[name]=b;total+=len(b)
    def read(root,p,name):
        if not p.is_file() or p.is_symlink() or root.resolve() not in p.resolve().parents:return
        if p.stat().st_size>4*1024*1024:missing.append(name+' — size limit');return
        add(name,p.read_bytes())
    project=store.project(pid)
    add('project.json',{k:project.get(k) for k in ('id','title','idea','mode','style','language','revision','aspect','target_sec','subtitles','episodes')})
    journal=home/'hf16'/'direction.sqlite3';rows=[]
    if journal.is_file():
        with closing(sqlite3.connect(journal.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            db.row_factory=sqlite3.Row;rows=[dict(x) for x in db.execute('SELECT input_sha,attempt,project,shot,state,response,findings,created FROM attempts WHERE project=? ORDER BY shot,input_sha,attempt',(pid,))]
    add('direction/attempts.json',rows)
    from .skill_downloader import cache_data, state
    add('skills/library_inventory.json',cache_data(home/'github_skills',include_text=False)['context/github_sources.json'])
    add('skills/download_queue.json',state(home/'github_skills'))
    from .skill_intelligence import feedback_rows
    add('skills/project_feedback.json',[x for x in feedback_rows(home/'github_skills') if x.get('project_id')==pid])
    base=home/'hf16'/pid
    run_path=home/'r8'/pid/'run.json'
    read(home,run_path,'production/run.json')
    # CP07 status is a redacted, actionable summary; it never exports prompt/media paths.
    from .hf16_cp07_recovery import checkpoint_status
    run_state={}
    if run_path.is_file() and not run_path.is_symlink():
        try:run_state=json.loads(run_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):missing.append('production/run.json — invalid JSON')
    try:
        cp07=checkpoint_status(run_state,store.shots(pid),lambda sid:sid in run_state.get('recovered_post_ids',[]))
    except (KeyError,TypeError,ValueError):
        cp07={'action':'STATUS_UNAVAILABLE','pending_post_ids':[],'ready_prefix':[],'blocking_errors':[],'resume_compatible':False}
    sync_rows=[];sync_root=home/'fix01j'/pid/'p1_sync'
    for tx in sorted(sync_root.glob('*/transaction.json')):
        try:
            obj=json.loads(tx.read_text(encoding='utf-8'))
            sync_rows.append({k:obj.get(k) for k in ('transaction_id','state','project_id','episode','revision','base_inventory_sha256','film_sha256','recovered')})
        except (OSError,ValueError):missing.append('Invalid sync transaction '+tx.parent.name)
    add('production/cp07_recovery_status.json',{'checkpoint':cp07,'sync_transactions':sync_rows})
    media_rows=[]
    for j in store.jobs(pid):
        try:
            raw=json.loads(j.get('response_json') or '{}').get('gateway_raw',{})
            rec=raw.get('media_recovery') or {}
            hist=[]
            for item in rec.get('history',[]):
                hist.append({k:v for k,v in item.items() if k in ('account_id','attempt','stage','send_boundary','at','error_code') and (type(v) in (int,float,bool) or isinstance(v,str) and ID.fullmatch(v))})
            # Legacy free-form gateway errors may contain secrets: omit rather than export raw text.
            legacy_code='LEGACY_RESULT_TIMEOUT' if raw.get('error')=='等待生成超时，未出现新的生成结果' else None
            code=raw.get('error');code=code if isinstance(code,str) and ID.fullmatch(code) and rec.get('protocol')=='HF16_MEDIA_RECOVERY_V1' else legacy_code
            media_rows.append({'job_id':j['id'],'target':j['shot_id'],'kind':j['kind'],'status':j['status'],'provider_jobid':j['provider_jobid'],'error_code':code,'receipt_protocol':rec.get('protocol') if rec.get('protocol')=='HF16_MEDIA_RECOVERY_V1' else None,'history':hist,'elapsed':raw.get('elapsed') if type(raw.get('elapsed')) in (int,float) else None})
        except (ValueError,TypeError,AttributeError,KeyError):continue
    add('production/media_recovery.json',media_rows)
    # Exact project audio transcripts; user already opted into creative diagnostic.
    for row in store.many('SELECT shot_id,media_hash,prompt_hash,report FROM r7_audio WHERE project_id=?',(pid,)):
        if ID.fullmatch(row['shot_id']) and HASH.fullmatch(row['media_hash']) and HASH.fullmatch(row['prompt_hash']):
            try:add('audio/'+row['shot_id']+'/'+row['media_hash']+'_'+row['prompt_hash'][:16]+'.json',json.loads(row['report']))
            except (TypeError,ValueError):missing.append('Invalid audio report '+row['shot_id'])
    jr=home/'fix01j'/pid
    from .hf15_auto import receipt_rows
    add('fix01j/media_receipts.json',receipt_rows(jr))
    master_root=base/'ufs_master_review'
    add('master_qc/media_receipts.json',receipt_rows(master_root))
    for pattern in ('*/*/review.json','*/*/prompt_binding.json'):
        for p in sorted(master_root.glob(pattern)):
            if ID.fullmatch(p.parent.name) and ID.fullmatch(p.parent.parent.name):read(master_root,p,'master_qc/'+p.relative_to(master_root).as_posix())
    for p in sorted(jr.glob('qc/*/*/review.json')):read(jr,p,'fix01j/qc/'+p.parent.parent.name+'/'+p.parent.name+'/review.json')
    for pattern in ('qc/*/*/p1/audio.json','qc/*/*/p1/audio_dispute.json','qc/*/*/p1/video.json','qc/*/*/p1/decision.json','qc/*/*/p1/pitch.json','qc/*/*/p1/fix01l_contract.json','p1_retake/*/*/receipt.json','p1_sync/*/active.json','p1_sync/*/transaction.json'):
        for p in sorted(jr.glob(pattern)):read(jr,p,'fix01j/'+p.relative_to(jr).as_posix())
    for name in ('audio.json','video.json','decision.json','pitch.json','fix01l_contract.json'):
        for p in sorted(jr.glob('qc/*/*/scoped_v2/'+name)):read(jr,p,'fix01j/'+p.relative_to(jr).as_posix())
    for pattern in ('qc/*/*/smart_post_v1/evidence.json','qc/*/*/smart_post_v1/decision.json','qc/*/*/smart_post_v1/pitch.json','qc/*/*/smart_post_v1/user_content.json','qc/*/*/smart_post_v1/*_editor.json','qc/*/*/smart_post_v1/*_round_*.json','qc/*/*/smart_post_v1/*_measurements_*.json','qc/*/*/smart_post_v1/editor_review_latest.json','qc/*/*/smart_post_v1/editor_reviews/*/review.json'):
        for p in sorted(jr.glob(pattern)):read(jr,p,'fix01j/'+p.relative_to(jr).as_posix())
    for p in sorted(jr.glob('edit/*/*/*_timeline.json')):read(jr,p,'fix01j/edit/'+p.parent.parent.name+'/'+p.parent.name+'/'+p.name)
    for p in sorted(jr.glob('edit/*/*/final_review.json')):read(jr,p,'fix01j/edit/'+p.parent.parent.name+'/'+p.parent.name+'/'+p.name)
    for p in sorted((home/'hf16'/pid/'legacy_media_review').glob('*.json')):read(home,p,'production/legacy_media_review/'+p.name)
    for p in sorted((home/'hf14'/pid/'job_evidence').glob('*.json')):read(home,p,'production/job_evidence/'+p.name)
    for p in sorted((base/'script_doctor').glob('SCRIPT_DOCTOR_*.json')):read(base,p,'script_doctor/'+p.name)
    for p in sorted((base/'revisions').glob('*/candidate.json')):read(base,p,'revisions/'+p.parent.name+'/candidate.json')
    for p in sorted((base/'revisions').glob('*/FACT_PATCH_P326.json')):read(base,p,'revisions/'+p.parent.name+'/'+p.name)
    for p in sorted((base/'collaboration').glob('*.json')):read(base,p,'collaboration/'+p.name)
    for sub in ('capability_probes','context_probes','creative_notes'):
        for p in sorted((base/sub).glob('*.json')):read(base,p,sub+'/'+p.name)
    from .hf16_dynamic import budget
    for row in store.proposals(pid):
        if row['status'] not in ('APPLIED','STAGED'):continue
        try:
            plan=json.loads(store.one('SELECT data FROM proposals WHERE id=?',(row['id'],))['data']);add('timeline/'+row['id']+'.json',budget(plan,project['target_sec']*1000))
        except (ValueError,KeyError,TypeError):missing.append('timeline/'+row['id']+' — invalid/legacy plan')
    drafts=home/'hf12'/pid/'drafts'
    for p in sorted(drafts.glob('*/*/seams/seams.json')):read(drafts,p,'timeline/actual/'+p.parent.parent.parent.name+'/'+p.parent.parent.name+'/seams.json')
    for p in sorted((base/'shot_previews').glob('*/*.json')):read(base,p,'shot_previews/'+p.relative_to(base/'shot_previews').as_posix())
    props={}
    for row in rows:
        sha=row['input_sha'];sid=row['shot']
        if not ID.fullmatch(sid) or not HASH.fullmatch(sha):continue
        if row['state']=='PASS' and row['response']:
            obj=json.loads(row['response'])
            for p in obj.get('props',[]):
                props.setdefault(p['id'],[]).append({'shot':sid,'input_sha':sha,'description':p['description']})
    add('direction/prop_index_history.json',{'status':'PLANNED_HISTORY_NOT_GLOBAL_ID_APPROVAL','props':props})
    for sid,sha in sorted({(r['shot'],r['input_sha']) for r in rows if ID.fullmatch(r['shot']) and HASH.fullmatch(r['input_sha'])}):
        root=base/sid/sha
        for n in ('input.json','validated.json','compiled_prompt.json',*(f'attempt_{i}.json' for i in range(6))):read(base,root/n,f'direction/{sid}/{sha}/{n}')
    # Receipt allowlist deliberately excludes account binding, idempotency key,
    # gateway identifiers, local paths, and arbitrary diagnostics fields.
    for p in sorted((base/'gpt').glob('hf15_*.json')):
        if not p.is_file() or p.is_symlink() or base.resolve() not in p.resolve().parents or p.stat().st_size>4*1024*1024:continue
        try:r=json.loads(p.read_text(encoding='utf-8'));res=r.get('result',{});bundle=r.get('rule_bundle',{})
        except (ValueError,OSError):continue
        if res.get('project')!=pid:continue
        add('gpt/'+p.name,{'result':{k:res.get(k) for k in ('id','state','model','project','kind','error','created','updated','answer')},'rule_bundle':bundle,'skill_capsule':r.get('skill_capsule',{}),'delivery_status':r.get('delivery_status'),'skill_delivery':r.get('skill_delivery',{}),'skill_audit':r.get('skill_audit',[]),'outbound_prompt':r.get('outbound_prompt',''),'reasoning_route':r.get('reasoning_route',{})})
    for p in sorted((base/'cinema_qc').glob('*/*/report.json')):read(base,p,'cinema_qc/'+p.parent.parent.name+'/'+p.parent.name+'/report.json')
    for p in sorted((base/'muse_prompt_receipts').glob('*.json')):read(base,p,'muse_prompts/'+p.name)
    # Only staged source docs from this exact project's approved/imported proposals.
    allowed=home/'packages'/'incoming'/pid
    for row in store.proposals(pid):
        if row['status']!='APPLIED' or not ID.fullmatch(row['id']):continue
        data=store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(pid,row['id']))
        if not data:continue
        src=json.loads(data['data']).get('_production_source',{});root=Path(src.get('staging_dir','')).resolve()
        if allowed.resolve() not in root.parents:continue
        for n in ('result.json','script/screenplay.md','script/story_bible.md','script/continuity.md','script/audio_plan.md','skills/skill_report.json','qc/checklist.json','production/image_jobs.json','production/storyboard_plan.json'):
            read(allowed,root/n,'screenplay/'+row['id']+'/'+n)
    links=home/'gpt2api_link'/pid
    # Project-only immutable Job folders, including failed/incomplete and research receipts.
    for folder in sorted(links.iterdir()) if links.is_dir() else []:
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(r'[a-f0-9]{32}',folder.name):continue
        prefix='screenplay_jobs/'+folder.name+'/'
        for n in ('REQUEST.zip','REQUEST_RESEARCH.zip','research_plan.json','research_sources.json','research_pack.json','research_round1.json','research_round2.json','research_extra_plan.json','research_status.json','research_seed.json','research_review1.json','research_review2.json','research_revalidation.json','SKILL_DELIVERY_V86.json'):
            read(links,folder/n,prefix+n)
        for pattern in ('GPT_RESULT_*.zip','SCREENPLAY_JOB_*.json','FACT_AUDIT_*.json','FACT_PATCH_*.json','PREFLIGHT_*.json','CONTEXT_PREFLIGHT_FIX01.json','DRAFT_RECOVERY_*.json','SCRIPT_DOCTOR_*.json'):
            for p in sorted(folder.glob(pattern)):read(links,p,prefix+p.name)
        for p in sorted((folder/'research_gpt').glob('hf15_*.json')):
            if p.is_symlink() or not p.is_file() or links.resolve() not in p.resolve().parents or p.stat().st_size>4*1024*1024:continue
            try:r=json.loads(p.read_text(encoding='utf-8'));res=r.get('result',{})
            except (ValueError,OSError):continue
            if res.get('project')!=pid:continue
            add(prefix+'research_gpt/'+p.name,{'result':{k:res.get(k) for k in ('id','state','model','project','kind','error','created','updated','answer')},'rule_bundle':r.get('rule_bundle',{}),'skill_capsule':r.get('skill_capsule',{}),'skill_delivery':r.get('skill_delivery',{}),'skill_audit':r.get('skill_audit',[]),'outbound_prompt':r.get('outbound_prompt',''),'reasoning_route':r.get('reasoning_route',{})})
    from .hf16_ai_router import text_receipt_rows,text_receipts,receipt_detail
    add('muse_text/receipts.json',text_receipt_rows(home,pid))
    seen=set()
    for r in text_receipts(home,pid):
        jid=r['id']
        if not HASH.fullmatch(jid) or jid in seen:continue
        seen.add(jid);add('muse_text/jobs/'+jid+'.json',receipt_detail(r))
    from .cp07_diagnostic_evidence import collect as collect_cp07
    collect_cp07(home,pid,add,missing)
    cp=links/'current.json'
    # Provider-neutral exchange aggregate only; raw payloads remain local and are not exported.
    exchange_root=home/'ai_exchanges'/pid;summary={};exchange_total=0
    for ep in sorted(exchange_root.glob('EX_*.json')) if exchange_root.is_dir() else []:
        try:
            xr=json.loads(ep.read_text(encoding='utf-8'));key=(str(xr.get('provider','UNKNOWN')),str(xr.get('state','UNKNOWN')));row=summary.setdefault(key,{'provider':key[0],'state':key[1],'count':0,'request_bytes':0,'response_bytes':0,'usage':{}});row['count']+=1;row['request_bytes']+=int(xr.get('request_bytes') or 0);row['response_bytes']+=int(xr.get('response_bytes') or 0);usage=xr.get('usage') if isinstance(xr.get('usage'),dict) else {}
            for uk,uv in usage.items():
                if isinstance(uv,int) and uv>=0:row['usage'][uk]=row['usage'].get(uk,0)+uv
            exchange_total+=1
        except (OSError,ValueError,TypeError):missing.append('Invalid AI exchange receipt '+ep.name)
    add('ai/exchange_summary.json',{'total':exchange_total,'rows':sorted(summary.values(),key=lambda x:(x['provider'],x['state']))})
    cp=links/'current.json'
    if cp.is_file() and not cp.is_symlink() and links.resolve() in cp.resolve().parents:
        r=json.loads(cp.read_text(encoding='utf-8'))
        if r.get('project_id')==pid:add('screenplay_jobs/current_status.json',{k:r.get(k) for k in ('project_id','request_id','base_revision','state','validation_error','job_id','model','effort','workflow','research_version','evidence_sha256','fact_audit')})
    add('README.json',{'project_id':pid,'version':'HF16_FIX02_P3_2_6_GENRE01_FIX01L UNIFIED CINEMA CP07 MEGA06 FIX02C','omissions':missing,'note':'Explicit project diagnostic; review before sharing. Planned state is not actual QC. Muse prompt receipt records preparation, not provider confirmation. Includes exact creative text requests and responses if hash-verified; review before sharing. No raw SQLite, auth, cookies, profiles or media.'})
    manifest={'files':[{'path':n,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()} for n,b in sorted(entries.items())]}
    target.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=target.parent,suffix='.zip');os.close(fd)
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            for n,b in entries.items():z.writestr(n,b)
            z.writestr('manifest.json',json.dumps(manifest,indent=2))
        with zipfile.ZipFile(tmp) as z:
            for e in manifest['files']:
                b=z.read(e['path']);assert len(b)==e['bytes'] and hashlib.sha256(b).hexdigest()==e['sha256']
        os.replace(tmp,target)
    finally:Path(tmp).unlink(missing_ok=True)
    return target
