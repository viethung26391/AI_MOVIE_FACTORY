"""FIX01C: durable text receipts. Never replay a possibly submitted prompt."""
import hashlib,json,re,threading,time,os,uuid,traceback
from pathlib import Path
import hf16_native_artifacts as native
import hf16_conversation as convo
MAX_PROMPT=512000
MAX_RESULT=1500000
ID=re.compile(r'[a-f0-9]{64}\Z')
LOCK=threading.RLock()
def sha(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def transient(ex):return isinstance(ex,PermissionError) and getattr(ex,'winerror',None) in (None,5,32,33)
def retry_io(fn):
    for attempt in range(7):
        try:return fn()
        except PermissionError as ex:
            if not transient(ex) or attempt==6:raise
            time.sleep(min(.8,.04*2**attempt))
def read(p):
    with LOCK:return retry_io(lambda:json.loads(Path(p).read_text(encoding='utf-8')))
def save(p,r):
    p=Path(p);raw=json.dumps(r,ensure_ascii=False,allow_nan=False).encode();tmp=p.with_name(p.name+'.'+uuid.uuid4().hex+'.tmp')
    with LOCK:
        try:
            def write():
                with tmp.open('wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
            retry_io(write);retry_io(lambda:os.replace(tmp,p))
        finally:
            try:retry_io(lambda:tmp.unlink(missing_ok=True))
            except OSError:pass

def safe_file(ex):
    if not isinstance(ex,OSError):return None
    name=Path(str(getattr(ex,'filename','') or '')).name
    return name if re.fullmatch(r'(?:status\.json|result_checkpoint\.json|accounts\.json|chromium\.log)(?:\.[a-f0-9]{32}\.tmp)?',name) else None

def detail(ex,stage):
    # No raw exception message, source line, arbitrary path or credentials.
    frames=traceback.extract_tb(ex.__traceback__)[-8:]
    return {'type':type(ex).__name__,'stage':stage,'winerror':getattr(ex,'winerror',None),'errno':getattr(ex,'errno',None),'file':safe_file(ex),'frames':[{'module':Path(x.filename).name,'function':x.name,'line':x.lineno} for x in frames]}
def validate(req):
    if not isinstance(req,dict) or set(req) not in ({'id','prompt','prompt_sha256','account_id'},{'id','prompt','prompt_sha256','account_id','output_contract'},{'id','prompt','prompt_sha256','account_id','output_contract','conversation_policy'}):raise ValueError('FIELDS')
    if not isinstance(req['id'],str) or not ID.fullmatch(req['id']):raise ValueError('ID')
    p=req['prompt'];a=req['account_id']
    if not isinstance(p,str) or not 0<len(p.encode())<=MAX_PROMPT or sha(p)!=req['prompt_sha256']:raise ValueError('PROMPT')
    if a is not None and (not isinstance(a,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',a)):raise ValueError('ACCOUNT')
    if 'output_contract' in req:native.validate_contract(req['output_contract'],p)
    if 'conversation_policy' in req:convo.validate(req['conversation_policy'])
    return req

def retryable(r):
    if r.get('state')!='FAILED' or r.get('attempt',1)>=3:return False
    if r.get('send_boundary') is False:
        if r.get('error')=='MuseProxyError':return r.get('stage')=='SESSION_RENEW' and r.get('requested_account_id') is None and bool(r.get('account_id'))
        return r.get('error') in ('PermissionError','RESTART_BEFORE_SEND')
    # FIX01B marked FAILED only before send_started=True. Restrict migration to the observed error.
    return 'send_boundary' not in r and r.get('stage')=='ERROR' and r.get('error')=='PermissionError'

def recovered(f,r):
    if r.get('state')=='COMPLETED':
        if not native.verify_receipt(r):raise ValueError('NATIVE_RECEIPT_INTEGRITY')
        return r
    cp=f.parent/'result_checkpoint.json'
    if cp.is_file():
        x=read(cp)
        if x.get('state')=='COMPLETED' and all(x.get(k)==r.get(k) for k in ('id','fingerprint','prompt_sha256')) and isinstance(x.get('text'),str) and sha(x['text'])==x.get('output_sha256') and x.get('output_contract')==r.get('output_contract') and x.get('conversation_policy_sha256')==r.get('conversation_policy_sha256') and native.verify_receipt(x):
            save(f,x);return x
    return r

def install(app,auth,cfg,engine,pool,slots,bind,clear,renew,sync):
    # FastAPI is required only when installing the actual Gateway routes.
    from fastapi import Body,Depends,HTTPException
    root=Path(cfg.data_dir)/'hf16_text_jobs';root.mkdir(parents=True,exist_ok=True);guard=LOCK;active=set()
    for f in root.glob('*/status.json'):
        try:
            r=recovered(f,read(f))
            if r['state'] in ('QUEUED','RUNNING'):
                safe=r.get('send_boundary') is False
                save(f,r|{'state':'FAILED' if safe else 'UNKNOWN','error':'RESTART_BEFORE_SEND' if safe else 'RESTART_DURING_JOB','updated_at':time.time()})
        except (OSError,ValueError,KeyError):continue
    def locate(jid):
        if not ID.fullmatch(jid):raise HTTPException(400,'INVALID_ID')
        return root/jid/'status.json'
    @app.get('/v1/hf16/text/capabilities')
    def caps(_=Depends(auth)):
        return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':MAX_PROMPT,'max_result_bytes':MAX_RESULT,'account_pin':True,'live_verified':False,'safe_retry_v1':True,'max_attempts':3,'receipt_version':'FIX01E','pool_health_v1':True,'pre_send_proxy_retry':True,'native_artifact_protocol':native.VERSION,'native_artifact_formats':list(native.FORMATS),'native_artifact_max_bytes':native.LIMIT,'native_artifact_live_verified':False,'conversation_protocol':convo.VERSION,'conversation_max_turns':convo.MAX_TURNS,'conversation_live_verified':False,'inline_json_receipt_v1':True,'conversation_exact_questions_v2':True,'conversation_review_receipt_v1':True,'conversation_late_observation_seconds':120}
    @app.get('/v1/hf16/text/jobs/{jid}')
    def status(jid:str,_=Depends(auth)):
        f=locate(jid)
        with guard:
            if not f.is_file():raise HTTPException(404,'JOB_NOT_FOUND')
            r=read(f)
            if jid not in active:r=recovered(f,r)
            return r|{'safe_retry':retryable(r) and jid not in active,'cleanup_pending':jid in active and r.get('state')=='FAILED'}
    @app.post('/v1/hf16/text/jobs')
    def submit(req:dict=Body(...),_=Depends(auth)):
        return enqueue(req,False)
    @app.post('/v1/hf16/text/jobs/{jid}/retry')
    def retry(jid:str,req:dict=Body(...),_=Depends(auth)):
        if jid!=req.get('id'):raise HTTPException(400,'ID_MISMATCH')
        return enqueue(req,True)
    def enqueue(req,again):
        try:req=validate(req)
        except (ValueError,TypeError,UnicodeError):raise HTTPException(400,'INVALID_TEXT_JOB') from None
        jid=req['id'];f=locate(jid);fingerprint=sha(json.dumps(req,sort_keys=True,ensure_ascii=False))
        with guard:
            old=None
            if f.exists():
                old=read(f)
                if old['fingerprint']!=fingerprint:raise HTTPException(409,'IDEMPOTENCY_CONFLICT')
                if jid not in active:old=recovered(f,old)
                if not again or jid in active or not retryable(old):return old|{'safe_retry':False}
                # The validated fingerprint includes the requested account. Legacy receipts did not store it.
                if old.get('error')=='MuseProxyError' and req['account_id'] is not None:return old|{'safe_retry':False}

            elif again:raise HTTPException(404,'JOB_NOT_FOUND')
            if sum(read(x)['state'] in ('QUEUED','RUNNING') for x in root.glob('*/status.json'))>=40:raise HTTPException(429,'QUEUE_FULL')
            f.parent.mkdir(parents=True,exist_ok=True)
            history=list((old or {}).get('history',[]))
            if old:history.append({k:old.get(k) for k in ('attempt','state','stage','error','error_detail','account_id','updated_at')})
            r={'id':jid,'fingerprint':fingerprint,'prompt_sha256':req['prompt_sha256'],'state':'QUEUED','account_id':None,'updated_at':time.time(),'stage':'QUEUED','send_boundary':False,'attempt':(old.get('attempt',1)+1 if old else 1),'history':history[-3:],'requested_account_id':req['account_id']};
            if 'output_contract' in req:r['output_contract']=req['output_contract']
            if 'conversation_policy' in req:r['conversation_policy_sha256']=convo.digest(req['conversation_policy'])
            save(f,r);active.add(jid)
        def worker():
            slot=False;aid=None;send_started=False;bound=False;stage='SLOT_ACQUIRE'
            def update(**kw):
                nonlocal r
                with guard:
                    new=r|kw|{'updated_at':time.time()};save(f,new);r=new
            try:
                update(stage=stage);slot=slots.acquire(timeout=600)
                if not slot:raise RuntimeError('SLOT_TIMEOUT')
                stage='ACCOUNT_ACQUIRE';update(stage=stage)
                excluded={x['account_id'] for x in history if x.get('stage')=='SESSION_RENEW' and x.get('error')=='MuseProxyError' and x.get('account_id')}
                if old and old.get('error')=='MuseProxyError' and hasattr(pool,'seed_proxy_failure'):
                    pool.seed_proxy_failure(old.get('account_id'),old.get('updated_at'))
                options={'account_id':req['account_id'],'timeout':600}
                if excluded and req['account_id'] is None:options['exclude_ids']=excluded
                acc=pool.acquire(**options);aid=acc['id'];bind(acc);bound=True
                stage='SESSION_RENEW';update(stage=stage,account_id=aid);acc=renew(aid,wake_vm=True) or acc
                stage='CHROME_START';update(stage=stage);engine.start()
                stage='PREPARING';update(state='RUNNING',stage=stage)
                # Durable marker MUST precede send. No replay if the marker was committed.
                stage='SEND_BOUNDARY';update(stage=stage,send_boundary=True);send_started=True
                stage='RESPONSE_RECEIVE';artifact_meta={}
                if 'output_contract' in req:
                    stage='NATIVE_ARTIFACT_RECEIVE'
                    opts={'conversation':req['conversation_policy']} if 'conversation_policy' in req else {}
                    text,artifact_meta=native.collect(engine,acc['cookies'],acc.get('cookies_exp'),aid,req['prompt'],req['output_contract'],progress=update,**opts)
                else:
                    text=engine.chat(acc['cookies'],req['prompt'],acc.get('cookies_exp'),timeout=1200,account_id=aid)
                    _,final_text,has_stop=engine._poll_chat()
                    if has_stop or not final_text:raise ValueError('RESPONSE_NOT_FINAL')
                    text=final_text
                if not isinstance(text,str) or not 0<len(text.encode())<=MAX_RESULT:raise ValueError('INVALID_RESULT_SIZE')
                stage='RESULT_CHECKPOINT';out=r|{'state':'COMPLETED','stage':'RECEIVED','text':text,'output_sha256':sha(text),'updated_at':time.time()}|artifact_meta
                if not native.verify_receipt(out):raise ValueError('NATIVE_RECEIPT_INTEGRITY')
                save(f.parent/'result_checkpoint.json',out);update(**out)
                try:sync(aid)
                except Exception:pass
            except Exception as ex:
                # Only pre-send session ProxyError qualifies. Use real pool quarantine before release.
                if not send_started and stage=='SESSION_RENEW' and type(ex).__name__=='MuseProxyError' and aid and hasattr(pool,'quarantine_proxy'):
                    pool.quarantine_proxy(aid)
                # Preserve an already committed completion; durable boundary takes precedence.
                try:
                    saved=recovered(f,read(f));uncertain=send_started or saved.get('send_boundary') is True
                    if saved.get('state')!='COMPLETED':
                        diagnostic={}
                        if 'output_contract' in req and re.fullmatch(r'ARTIFACT_[A-Z_]{2,80}',str(ex)):
                            diagnostic['native_error']=str(ex)
                        update(state='UNKNOWN' if uncertain else 'FAILED',stage=stage,error=type(ex).__name__,error_detail=detail(ex,stage),send_boundary=uncertain,**diagnostic)
                except Exception as log_ex:
                    # Durable prior state remains. Never make a new submission on write failure.
                    print('HF16 text status persistence error',jid[:12],detail(log_ex,stage),flush=True)
            finally:
                try:
                    if bound:engine.close_current_page()
                finally:
                    try:
                        if bound:clear()
                    finally:
                        try:
                            if aid:pool.release(aid)
                        finally:
                            try:
                                if slot:slots.release()
                            finally:
                                with guard:active.discard(jid)
        try:threading.Thread(target=worker,daemon=True,name='hf16-text-'+jid[:8]).start()
        except Exception:
            with guard:active.discard(jid)
            raise
        return r.copy()
    return app
