"""Local authenticated media-chat jobs. Shares the existing generation slots and account leases.
No server-side user paths, external download URL, or automatic replay of uncertain sends.
"""
from __future__ import annotations
import base64, hashlib, json, os, re, shutil, threading, time, uuid
from pathlib import Path
from fastapi import Body, Depends, HTTPException
import hf15_response as collector
from engine import MuseProxyError
from hf16_text_jobs import save, read

MIMES={'video/mp4','image/png','image/jpeg','audio/wav','audio/mpeg'}
MAX_BYTES=40*1024*1024

def digest(b): return hashlib.sha256(b).hexdigest()
def write(p, data):
    p=Path(p); tmp=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,p)
    finally: tmp.unlink(missing_ok=True)

def parse_request(req):
    if not isinstance(req,dict) or set(req)!={'id','mode','prompt','mime','sha256','data_b64'}: raise ValueError('INVALID_FIELDS')
    if not isinstance(req['id'],str) or not re.fullmatch('[a-f0-9]{64}',req['id']): raise ValueError('INVALID_ID')
    if req['mode'] not in ('ANALYSIS','MUSIC') or req['mime'] not in MIMES or (req['mode']=='MUSIC' and req['mime']!='video/mp4'): raise ValueError('INVALID_MEDIA_MODE')
    if not isinstance(req['prompt'],str) or not 0<len(req['prompt'])<=160000: raise ValueError('INVALID_PROMPT')
    if not isinstance(req['data_b64'],str) or len(req['data_b64'])>MAX_BYTES*4//3+8: raise ValueError('MEDIA_LIMIT')
    raw=base64.b64decode(req['data_b64'],validate=True)
    if not 0<len(raw)<=MAX_BYTES or digest(raw)!=req['sha256']: raise ValueError('MEDIA_HASH_MISMATCH')
    # Existing engine also validates media duration and upload size.
    meta={k:v for k,v in req.items() if k!='data_b64'}
    return meta,raw

def thread_url(value):
    if isinstance(value,str) and re.fullmatch(r'https://muse\.ai/thread/[A-Za-z0-9-]{10,100}',value):return value
    return ''

def media_chat(engine,cookies,expires,account_id,prompt,ref,mode,progress=lambda **kw:None):
    engine.ensure_page(cookies,expires,account_id=account_id)
    engine.reset_thread(for_chat=False)
    # A fresh thread and marker bind the response to this send, not history.
    before=collector.snapshot(engine);user_before=before.get('users',0)
    marker='HF15_FIX02_'+uuid.uuid4().hex
    progress(stage='UPLOADING')
    upload=engine._attach_images([ref])
    try:
        if not upload:raise RuntimeError('UPLOAD_NOT_CONFIRMED')
        progress(stage='UPLOAD_CONFIRMED')
        engine._send(collector.instructions(prompt,mode,marker))
        send_deadline=time.monotonic()+30
        while time.monotonic()<send_deadline:
            try:
                snap=collector.snapshot(engine)
                if snap.get('users',0)>user_before and marker in snap.get('lastUser','') and not engine._composer_unsent():break
            except Exception:pass
            time.sleep(.5)
        else:raise RuntimeError('SEND_NOT_CONFIRMED')
        progress(stage='SENT_CONFIRMED',thread_url=thread_url(snap.get('thread')),request_marker=marker,user_before=user_before)
        def capture(**data):
            # The URL can change from /thread/new after the send is acknowledged.
            try:
                url=thread_url(engine.page.js('location.href',timeout=5))
                if url:data['thread_url']=url
            except Exception:pass
            progress(**data)
        return collector.collect(engine,prompt,mode,marker,user_before,capture,timeout=1100 if prompt.startswith('FIX01K_CONTEXT_V1') else 600)
    finally:
        if upload:shutil.rmtree(upload['dir'],ignore_errors=True)

def install(app,auth,cfg,engine,pool,slots,bind,clear,renew,sync):
    root=Path(cfg.data_dir)/'hf15_media_tasks';root.mkdir(parents=True,exist_ok=True)
    guard=threading.RLock()
    # Interrupted submissions are never replayed automatically.
    for f in root.glob('*/status.json'):
        try:
            r=read(f)
            if r['state'] in ('QUEUED','RUNNING','UNKNOWN'):
                cp=f.parent/'result_checkpoint.json'
                if cp.is_file():
                    result=read(cp)
                    if result.get('state')=='COMPLETED' and all(result.get(k)==r.get(k) for k in ('id','input_sha256','fingerprint','mode')) and result.get('artifacts') and all(re.fullmatch(r'(?:report\.json|music_cue_sheet\.json|audio_\d+\.(?:wav|mp3))',a['name']) and (f.parent/a['name']).is_file() and digest((f.parent/a['name']).read_bytes())==a['sha256'] for a in result['artifacts']):
                        save(f,result);continue
                if r['state'] in ('QUEUED','RUNNING'):save(f,r|{'state':'UNKNOWN','stage':'ERROR','error':'GATEWAY_RESTART_DURING_TASK'})
        except Exception: continue
    def folder(jid):
        if not re.fullmatch('[a-f0-9]{64}',jid): raise HTTPException(400,'INVALID_ID')
        return root/jid
    @app.get('/v1/hf15/capabilities')
    def caps(_=Depends(auth)):
        return {'protocol':'HF15_MEDIA_V1','collector':'FIX02','json_artifacts':True,'modes':['ANALYSIS','MUSIC'],'max_bytes':MAX_BYTES,'one_attachment':True,'live_verified':False,'context_inline':True,'p1_qc_schema':True,'read_only_recovery':True}
    @app.get('/v1/hf15/tasks/{jid}')
    def status(jid:str,_=Depends(auth)):
        p=folder(jid)/'status.json'
        if not p.is_file():raise HTTPException(404,'TASK_NOT_FOUND')
        return read(p)
    @app.get('/v1/hf15/tasks/{jid}/artifacts/{index}')
    def artifact(jid:str,index:int,_=Depends(auth)):
        from fastapi.responses import FileResponse
        p=folder(jid);r=status(jid,_)
        if r['state']!='COMPLETED' or not 0<=index<len(r['artifacts']):raise HTTPException(404,'ARTIFACT_NOT_FOUND')
        a=r['artifacts'][index];f=p/a['name']
        if not f.is_file() or digest(f.read_bytes())!=a['sha256']:raise HTTPException(409,'ARTIFACT_CHANGED')
        return FileResponse(f,media_type=a['mime'],filename=a['name'])
    def finish(p,f,rec,meta,aid,text,media):
        arts=[];seen=set()
        for data,mime in media:
            h=digest(data)
            if h==meta['sha256'] or h in seen:continue
            seen.add(h)
            if mime=='application/json':name='report.json' if meta['mode']=='ANALYSIS' else 'music_cue_sheet.json'
            elif mime in ('audio/wav','audio/x-wav','audio/mpeg','audio/mp3'):name=f'audio_{len(arts)}.'+('wav' if 'wav' in mime else 'mp3')
            else:continue
            write(p/name,data);arts.append({'name':name,'sha256':h,'bytes':len(data),'mime':mime})
        if not any(a['mime']=='application/json' for a in arts):raise RuntimeError('NO_JSON_ARTIFACT')
        if meta['mode']=='MUSIC' and not any(a['mime'].startswith('audio/') for a in arts):raise RuntimeError('NO_AUDIO_ARTIFACT')
        result=rec|{'state':'COMPLETED','stage':'COMPLETED','account_id':aid,'text':text,'artifacts':arts,'updated_at':time.time()}
        # Durable validated result before session housekeeping; recover after interrupted status write.
        save(p/'result_checkpoint.json',result);save(f,result)
    @app.post('/v1/hf15/tasks')
    def submit(req:dict=Body(...),_=Depends(auth)):
        try: meta,raw=parse_request(req)
        except Exception: raise HTTPException(400,'INVALID_MEDIA_REQUEST') from None
        p=folder(meta['id']);f=p/'status.json';fingerprint=digest(json.dumps(meta,sort_keys=True,ensure_ascii=False).encode())
        with guard:
            if f.exists():
                old=read(f)
                if old['fingerprint']!=fingerprint:raise HTTPException(409,'IDEMPOTENCY_CONFLICT')
                return old
            active=0
            for sf in root.glob('*/status.json'):
                try:active+=read(sf)['state'] in ('QUEUED','RUNNING')
                except Exception:continue
            if active>=40:raise HTTPException(429,'MEDIA_QUEUE_FULL')
            p.mkdir(parents=True,exist_ok=True)
            rec={'id':meta['id'],'fingerprint':fingerprint,'input_sha256':meta['sha256'],'mode':meta['mode'],'state':'QUEUED','stage':'QUEUED','artifacts':[],'updated_at':time.time(),'attempt':0,'history':[],'send_boundary':False}
            save(p/'request.json',meta);save(f,rec)
        def worker():
            aid=None;slot=False;boundary=False;stage='SLOT_ACQUIRE';excluded=set();bound=False
            try:
                slot=slots.acquire(timeout=600)
                if not slot:raise RuntimeError('SLOT_TIMEOUT')
                for attempt in range(1,4):
                    stage='ACCOUNT_ACQUIRE';rec.update(stage=stage,attempt=attempt,account_id=None,updated_at=time.time());save(f,rec)
                    options={'timeout':600}
                    if excluded:options['exclude_ids']=excluded
                    account=pool.acquire(**options);aid=account['id'];bound=True;bind(account)
                    stage='SESSION_RENEW';rec.update(stage=stage,account_id=aid,updated_at=time.time());save(f,rec)
                    try:refreshed=renew(aid,wake_vm=True)
                    except MuseProxyError:
                        if hasattr(pool,'quarantine_proxy'):pool.quarantine_proxy(aid)
                        rec['history'].append({'attempt':attempt,'account_id':aid,'stage':stage,'error':'MuseProxyError','send_boundary':False});save(f,rec)
                        if attempt>=3 or not hasattr(pool,'quarantine_proxy'):raise
                        # Release the exact lease and proxy snapshot BEFORE choosing another.
                        # No upload or model send has happened at this point.
                        try:engine.close_current_page()
                        finally:
                            try:clear()
                            finally:pool.release(aid);excluded.add(aid);aid=None;bound=False
                        continue
                    if refreshed:account=refreshed
                    break
                stage='CHROME_START';engine.start()
                stage='MEDIA_BOUNDARY';rec.update(state='RUNNING',account_id=aid,stage=stage,send_boundary=True,updated_at=time.time());save(f,rec);boundary=True
                stage='MEDIA_PROCESSING'
                def progress(**data):
                    rec.update(data,updated_at=time.time());save(f,rec)
                text,media=media_chat(engine,account['cookies'],account.get('cookies_exp'),aid,meta['prompt'],'data:'+meta['mime']+';base64,'+base64.b64encode(raw).decode(),meta['mode'],progress=progress)
                finish(p,f,rec,meta,aid,text,media)
                try:sync(aid)
                except Exception:pass
            except Exception as exc:
                # After media boundary, no automatic replay (including any partial upload).
                saved=read(f)
                if saved.get('state')!='COMPLETED':
                    uncertain=boundary or saved.get('send_boundary') is True
                    save(f,rec|{'state':'UNKNOWN' if uncertain else 'FAILED','stage':stage,'send_boundary':uncertain,'error':str(exc) if re.fullmatch(r'[A-Z][A-Z0-9_]{2,80}',str(exc)) else type(exc).__name__,'account_id':aid,'updated_at':time.time()})
            finally:
                try:
                    if bound:engine.close_current_page()
                finally:
                    try:
                        if bound:clear()
                    finally:
                        if aid:pool.release(aid)
                        if slot:slots.release()
        threading.Thread(target=worker,daemon=True,name='hf15-media-'+meta['id'][:8]).start()
        return rec
    @app.post('/v1/hf15/tasks/{jid}/recover')
    def recover(jid:str,_=Depends(auth)):
        p=folder(jid);f=p/'status.json'
        with guard:
            rec=status(jid,_)
            if rec['state']!='UNKNOWN':return rec
            if rec.get('recovery_attempts',0)>=1:raise HTTPException(409,'RECOVERY_ALREADY_ATTEMPTED')
            url=thread_url(rec.get('thread_url'));aid=rec.get('account_id');marker=rec.get('request_marker')
            if not url or not aid or not isinstance(marker,str) or not re.fullmatch(r'HF15_FIX02_[a-f0-9]{32}',marker) or not (p/'request.json').is_file():raise HTTPException(409,'NO_VERIFIED_THREAD_RECEIPT')
            meta=read(p/'request.json')
            if meta.get('id')!=jid or meta.get('sha256')!=rec.get('input_sha256') or digest(json.dumps(meta,sort_keys=True,ensure_ascii=False).encode())!=rec.get('fingerprint'):raise HTTPException(409,'RECOVERY_IDENTITY_MISMATCH')
            rec.update(state='QUEUED',stage='RECOVERY_QUEUED',recovery_attempts=1,updated_at=time.time());save(f,rec)
        def worker():
            slot=False;leased=False;bound=False
            try:
                slot=slots.acquire(timeout=60)
                if not slot:raise RuntimeError('RECOVERY_SLOT_TIMEOUT')
                account=pool.acquire(account_id=aid,timeout=60,record_use=False);leased=True;bind(account);bound=True
                refreshed=renew(aid,wake_vm=True)
                if refreshed:account=refreshed
                engine.start();engine.ensure_page(account['cookies'],account.get('cookies_exp'),account_id=aid)
                engine.page.send('Page.navigate',{'url':url})
                rec.update(state='RUNNING',stage='RECOVERY_READ_ONLY',updated_at=time.time());save(f,rec)
                def progress(**data):
                    rec.update(data,updated_at=time.time());save(f,rec)
                text,media=collector.collect(engine,meta['prompt'],meta['mode'],marker,rec.get('user_before',0),progress,timeout=180,allow_correction=False)
                finish(p,f,rec,meta,aid,text,media)
            except Exception as exc:
                if read(f).get('state')!='COMPLETED':save(f,rec|{'state':'UNKNOWN','stage':'RECOVERY_INCOMPLETE','error':str(exc) if re.fullmatch(r'[A-Z][A-Z0-9_]{2,80}',str(exc)) else type(exc).__name__,'updated_at':time.time()})
            finally:
                try:
                    if bound:engine.close_current_page()
                finally:
                    try:
                        if bound:clear()
                    finally:
                        if leased:pool.release(aid)
                        if slot:slots.release()
        threading.Thread(target=worker,daemon=True,name='hf15-recover-'+jid[:8]).start()
        return rec
    return app
