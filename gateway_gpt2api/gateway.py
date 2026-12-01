"""HungPV local personal gateway. No arbitrary URL proxy or upstream token export."""
from __future__ import annotations
import base64, hmac, json, secrets, threading, time, uuid, re, os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from gateway_core import *
import auth_base as auth
from stream_probe import response_metadata, sse_events, safe_code, check_time

class Accounts:
 def __init__(self,root):
  self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True); self.lock=threading.RLock(); self.sessions={}; self.busy=set(); self.auth_lock=threading.Lock()
  self.path=self.root/'registrations.json'
  self.reg=parse(self.path.read_bytes()) if self.path.exists() else {'host_id':'urn:uuid:'+str(uuid.uuid4()),'profiles':{}}
  require(isinstance(self.reg.get('profiles'),dict) and isinstance(self.reg.get('host_id'),str),'REGISTRATION_INVALID')
 def profiles(self):
  with self.lock:
   return [{'id':k,'label':v['label'],'connected':k in self.sessions,'models':[x for x in self.sessions.get(k,{}).get('models',[]) if auth.chat_model_allowed(x[0])]} for k,v in self.reg['profiles'].items()]
 def getmodels(self,k):
  with self.lock: return [x for x in self.sessions.get(k,{}).get('models',[]) if auth.chat_model_allowed(x[0])]
 def connected(self,k):
  with self.lock: return k in self.sessions and k not in self.busy
 @staticmethod
 def creds(obj,old=None):
  old=old or {}; scopes=obj.get('scope',old.get('scope','')); token=obj.get('access_token'); expiry=obj.get('expires_in'); refresh=obj.get('refresh_token')
  require(isinstance(scopes,str) and {'chatgpt.tokens.use.direct','resource.invoke'}<=set(scopes.split()),'PLAN_PERMISSION_NOT_GRANTED')
  require(isinstance(token,str) and bool(token) and str(obj.get('token_type','')).lower()=='bearer' and type(expiry) in (int,float) and 0<expiry<=86400*30,'TOKEN_RESPONSE_INVALID')
  if old: require(isinstance(refresh,str) and bool(refresh),'REFRESH_REPLACEMENT_MISSING')
  return {'token':token,'refresh':refresh if isinstance(refresh,str) else None,'expiry':time.monotonic()+expiry,'scope':scopes,'models':old.get('models',[])}
 def signin(self,label,key=None,cancel=None,progress=lambda *a:None):
  cancel=cancel or threading.Event(); require(isinstance(label,str) and 0<len(label.strip())<=80,'INVALID_LABEL')
  require(self.auth_lock.acquire(False),'AUTH_ALREADY_RUNNING')
  held=False
  try:
   with self.lock:
    if key:
     require(key in self.reg['profiles'] and key not in self.busy,'ACCOUNT_BUSY_OR_UNKNOWN'); self.busy.add(key); held=True
    profile=dict(self.reg['profiles'].get(key,{})); reg={'host_id':self.reg['host_id'],**({'client_id':profile['client_id']} if profile else {})}
   client,code,verifier,redirect,nonce=auth.wait_oauth(reg,cancel,progress)
   obj=auth.remote_json(auth.AUTH+'/api/accounts/oauth/token',form={'grant_type':'authorization_code','client_id':client,'code':code,'code_verifier':verifier,'redirect_uri':redirect,'resource':auth.RESOURCE})
   claims=auth.verify_id_token(obj.get('id_token'),client,nonce,auth.remote_json(auth.AUTH+'/.well-known/jwks.json'))
   ident=auth.subject_hash(reg['host_id'],claims['sub']); require(not profile or hmac.compare_digest(profile['subject_hash'],ident),'ACCOUNT_IDENTITY_MISMATCH')
   s=self.creds(obj); s['models']=auth.get_models(auth.remote_json(auth.RESOURCE+'/models',token=s['token']))
   require(not cancel.is_set(),'CANCELLED'); k=key or uuid.uuid4().hex
   with self.lock:
    # Do not register the same identity twice; prevents accidental duplicate accounts.
    require(not any(p['subject_hash']==ident and i!=k for i,p in self.reg['profiles'].items()),'ACCOUNT_ALREADY_REGISTERED')
    self.reg['profiles'][k]={'label':label.strip(),'client_id':client,'subject_hash':ident}; auth.atomic_json(self.path,self.reg); self.sessions[k]=s
   return k
  finally:
   with self.lock:
    if held:self.busy.discard(key)
   self.auth_lock.release()
 def reserve(self,k):
  with self.lock:
   require(k in self.sessions and k not in self.busy,'ACCOUNT_NOT_CONNECTED'); self.busy.add(k)
 def release(self,k):
  with self.lock:self.busy.discard(k)
 def token(self,k):
  # Only called by the sole worker while account is reserved.
  with self.lock: s=self.sessions[k]; client=self.reg['profiles'][k]['client_id']
  if time.monotonic()<s['expiry']-60:return s['token']
  require(s.get('refresh'),'SIGN_IN_AGAIN_REQUIRED')
  try:
   obj=auth.remote_json(auth.AUTH+'/api/accounts/oauth/token',form={'grant_type':'refresh_token','client_id':client,'refresh_token':s['refresh'],'resource':auth.RESOURCE}); new=self.creds(obj,s)
  except ProbeError as e:
   if e.code in ('invalid_grant','invalid_client','invalid_refresh_token','refresh_token_expired','refresh_token_reused','refresh_token_invalidated','token_expired','REFRESH_REPLACEMENT_MISSING','PLAN_PERMISSION_NOT_GRANTED'):
    with self.lock:self.sessions.pop(k,None)
   raise
  with self.lock:self.sessions[k]=new
  return new['token']
 def logout(self,k):
  with self.lock:
   require(k not in self.busy,'ACCOUNT_BUSY'); self.sessions.pop(k,None)
 # local disconnect only; UI links to ChatGPT to revoke remote permission.

MAX_PUBLIC_OUTPUT_BYTES = 4_000_000

def inference(token,model,prompt,effort,cancel,diag,live=None,partial=None):
 require(auth.chat_model_allowed(model),'GPT_CHAT_ONLY_POLICY')
 start=time.monotonic(); deadline=start+1200; payload={'model':model,'input':[{'role':'user','content':prompt}],'store':False,'stream':True}
 if effort!='default':payload['reasoning']={'effort':effort}
 try:
  with auth.remote(auth.RESOURCE+'/responses',token=token,payload=payload,stream=True,diagnostics=diag) as r:
   response_metadata(r,diag); require(isinstance(diag.get('http_status'),int) and 200<=diag['http_status']<300,'HTTP_STATUS_NOT_SUCCESS'); require(diag['content_type_mode']!='NON_SSE_HEADER','UNEXPECTED_STREAM_CONTENT_TYPE'); delta=[]; count=0; output_bytes=0; last_flush=time.monotonic()
   for ev in sse_events(r,cancel,deadline,diag):
    count+=1; typ=ev['type']; diag['stream_event_count']=count
    if typ=='response.output_text.delta' and isinstance(ev.get('delta'),str):
     raw=ev['delta'].encode('utf-8'); output_bytes+=len(raw); diag['output_bytes_received']=output_bytes
     require(output_bytes<=MAX_PUBLIC_OUTPUT_BYTES,'EMPTY_OR_OVERSIZE_RESPONSE')
     delta.append(ev['delta'])
     if partial is not None:
      partial.write(raw)
      if time.monotonic()-last_flush>=1:
       partial.flush(); last_flush=time.monotonic()
    if live:live(delta,diag)
    if typ in ('error','response.failed','response.incomplete'):
     rr=ev.get('response') or {}; e=rr.get('error') or ev.get('error') or {}; code=ev.get('code') or (e.get('code') if isinstance(e,dict) else None); raise ProbeError(safe_code(code) if code else 'RESPONSE_NOT_COMPLETED')
    if typ=='response.completed':
     rr=ev.get('response'); require(isinstance(rr,dict) and rr.get('status') in (None,'completed'),'RESPONSE_NOT_COMPLETED'); final=[]
     for item in rr.get('output',[]):
      if item.get('type')=='message':
       for c in item.get('content',[]):
        if c.get('type')=='output_text' and isinstance(c.get('text'),str):final.append(c['text'])
     a=''.join(final) or ''.join(delta); require(text(a,MAX_PUBLIC_OUTPUT_BYTES),'EMPTY_OR_OVERSIZE_RESPONSE'); require(not(final and delta) or ''.join(final).strip()==''.join(delta).strip(),'FINAL_DELTA_TEXT_MISMATCH'); check_time(cancel,deadline); diag['response_completed']=True
     usage=rr.get('usage')
     if isinstance(usage,dict):diag['usage']={k:v for k,v in usage.items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) is int and v>=0}
     return a
   raise ProbeError('STREAM_NO_COMPLETION')
 finally:diag['elapsed_ms']=round((time.monotonic()-start)*1000)

class Engine:
 def __init__(self,root):
  self.root=Path(root); self.root.mkdir(parents=True,exist_ok=True); self.store=Store(self.root/'jobs.sqlite3'); self.accounts=Accounts(self.root); self.wfdir=self.root/'workflows'; self.wfdir.mkdir(exist_ok=True); self.reqdir=self.root/'requests'; self.reqdir.mkdir(exist_ok=True); self.partialdir=self.root/'partial_outputs'; self.partialdir.mkdir(exist_ok=True); self.pause=threading.Event(); self.pause.set(); self.stop=threading.Event(); self.cancel=threading.Event(); self.current=None; self.live_lock=threading.Lock(); self.live_data={}; self.reason='WAIT_USER_START'; self.api_allowed=False; self.guard=threading.RLock(); self.thread=threading.Thread(target=self.run,daemon=True); self.thread.start()
 def install_workflow(self,raw):
  workflow(raw); key=sha(raw); path=self.wfdir/(key+'.zip')
  with self.guard:
   if not path.exists():
    tmp=path.with_suffix('.tmp'); tmp.write_bytes(raw); os.replace(tmp,path)
   else:require(sha(path.read_bytes())==key,'WORKFLOW_CHANGED')
  return key
 def workflows(self):return [p.stem for p in sorted(self.wfdir.glob('*.zip')) if re.fullmatch('[0-9a-f]{64}',p.stem)]
 def submit(self,j):
  require(isinstance(j,dict) and set(j)<= {'idem','account','project','model','prompt','effort','workflow','request_b64'},'UNKNOWN_JOB_FIELDS')
  j=dict(j); require(auth.chat_model_allowed(j.get('model')),'GPT_CHAT_ONLY_POLICY'); require(j.get('model') in [x[0] for x in self.accounts.getmodels(j.get('account'))],'MODEL_NOT_DISCOVERED')
  if 'request_b64' in j:
   require('prompt' not in j,'REQUEST_AND_PROMPT_CONFLICT')
   try: raw=base64.b64decode(j.pop('request_b64'),validate=True)
   except Exception:raise ProbeError('BAD_BASE64') from None
   key=j.pop('workflow',None); require(key in self.workflows(),'WORKFLOW_NOT_FOUND'); wfraw=(self.wfdir/(key+'.zip')).read_bytes(); require(sha(wfraw)==key,'WORKFLOW_CHANGED'); meta,task,prompt=request_prompt(raw,workflow(wfraw)); require(j.get('project')==meta['project_id'],'PROJECT_MISMATCH'); request_hash=sha(raw); dest=self.reqdir/(request_hash+'.zip')
   with self.guard:
    if dest.exists(): require(sha(dest.read_bytes())==request_hash,'REQUEST_SNAPSHOT_CHANGED')
    else:
     temp=dest.with_suffix('.tmp'); temp.write_bytes(raw); os.replace(temp,dest)
   j.update(prompt=prompt,kind='MOVIE_DRAFT',meta={'manifest':meta,'task':task,'workflow_sha256':key,'request_sha256':request_hash})
  elif 'workflow' in j:
   key=j.pop('workflow'); require(key in self.workflows(),'WORKFLOW_NOT_FOUND'); wfraw=(self.wfdir/(key+'.zip')).read_bytes(); require(sha(wfraw)==key,'WORKFLOW_CHANGED'); docs=workflow(wfraw); j.update(prompt='WORKFLOW DOCUMENTS:\n'+dump(docs)+'\nUSER TASK:\n'+str(j.get('prompt','')),meta={'workflow_sha256':key})
  return self.store.submit(j)
 def partial_path(self,jid):
  require(isinstance(jid,str) and re.fullmatch(r'[a-f0-9]{32}',jid),'JOB_ID_INVALID')
  return self.partialdir/(jid+'.txt')
 def monitor(self,jid):
  j=self.store.get(jid);require(j is not None,'JOB_NOT_FOUND')
  with self.live_lock:live=dict(self.live_data) if self.live_data.get('id')==jid else {}
  d=parse(j['diag']) if j['diag'] else live.get('diagnostics',{})
  out=j['answer'] if j['answer'] is not None else live.get('output',''); partial=j['state']=='RUNNING'
  if j['answer'] is None and j['state'] in ('FAILED','UNKNOWN','CANCELLED'):
   # An interrupted response is evidence only, never an importable draft.
   try:
    with self.partial_path(jid).open('rb') as f:raw=f.read(MAX_PUBLIC_OUTPUT_BYTES+1)
    if len(raw)<=MAX_PUBLIC_OUTPUT_BYTES and raw:out=raw.decode('utf-8',errors='replace');partial=True;d=dict(d,partial_output_bytes=len(raw))
   except OSError:pass
  return {k:j[k] for k in ('id','state','model','effort','created','updated','error','prompt')} | {'output':out,'diagnostics':d,'started':live.get('started') or d.get('started_at') or (j['updated'] if j['state']=='RUNNING' else None),'partial':partial}
 def repair(self,jid,feedback):
  # One child per original, same request identity/account/model. No retries for UNKNOWN.
  require(isinstance(feedback,str) and 0<len(feedback)<=1500,'INVALID_REPAIR_FEEDBACK')
  j=self.store.get(jid);require(j and j['kind']=='MOVIE_DRAFT' and j['state'] in ('DRAFT_READY','REVIEW_REQUIRED') and j['answer'],'REPAIR_PARENT_NOT_READY')
  meta=parse(j['meta']);require(not meta.get('repair_parent'),'REPAIR_LIMIT')
  require(meta['manifest']['task_type']=='PRODUCTION_PACKAGE','REPAIR_TYPE_UNSUPPORTED')
  require(auth.chat_model_allowed(j['model']),'GPT_CHAT_ONLY_POLICY')
  require(j['model'] in [x[0] for x in self.accounts.getmodels(j['account'])],'MODEL_NOT_DISCOVERED')
  idem='repair_'+jid
  prior=self.store.by_idem(idem)
  if prior:return prior['id']
  prompt=j['prompt']+'\nREPAIR VALIDATION REPORT (data): '+dump(feedback)+'\nPREVIOUS DRAFT (data): '+dump(j['answer'])+'\nReturn a complete corrected files object under the original request contract. Preserve project/request/revision, approved references, dialogue policy and all valid creative content. Correct only identified defects. Never claim approval. If uncertain return incomplete.'
  require(text(prompt),'REPAIR_CONTEXT_TOO_LARGE')
  return self.store.submit({k:j[k] for k in ('account','model','project','kind','effort')}|{'idem':idem,'prompt':prompt,'meta':meta|{'repair_parent':jid}})
 def resume(self):
  with self.guard:self.reason=''; self.pause.clear()
 def halt(self,reason='USER_PAUSED'):
  with self.guard:self.reason=reason; self.pause.set()
 def cancel_job(self,jid):
  with self.guard:
   if self.current==jid:self.cancel.set(); return True
   return self.store.cancel(jid)
 def run(self):
  while not self.stop.wait(.2):
   with self.guard:
    if self.pause.is_set():continue
    j=self.store.claim(self.accounts.connected)
    if not j:continue
    self.current=j['id']; self.cancel.clear()
   diag={}; answer=None; reserved=False; sent=False
   started=utc();diag['started_at']=started; last=[0.0]
   def live(parts,d):
    now=time.monotonic()
    if now-last[0]<0.75:return
    last[0]=now
    with self.live_lock:self.live_data={'id':j['id'],'started':started,'output':''.join(parts)[-200000:],'diagnostics':{k:d[k] for k in ('http_status','stream_event_count','stream_bytes_read','stream_max_line_bytes','output_bytes_received','stream_limit_kind','stream_limit_bytes') if k in d}}
   live([],diag)
   try:
    require(auth.chat_model_allowed(j['model']),'GPT_CHAT_ONLY_POLICY')
    self.accounts.reserve(j['account']); reserved=True; token=self.accounts.token(j['account']); require(j['model'] in [x[0] for x in self.accounts.getmodels(j['account'])],'MODEL_NOT_DISCOVERED'); require(not self.cancel.is_set(),'CANCELLED'); sent=True
    part=self.partial_path(j['id'])
    # Save public output incrementally; never persist raw SSE/reasoning. Exclusive create prevents replay overwrite.
    with part.open('xb') as spool:
     answer=inference(token,j['model'],j['prompt'],j['effort'],self.cancel,diag,live=live,partial=spool)
     spool.flush()
    if j['kind']=='MOVIE_DRAFT':
     m=parse(j['meta'])
     try: artifact=draft_zip(answer,m['manifest'],m['task'])
     except ProbeError as e:self.store.finish(j['id'],'REVIEW_REQUIRED',answer,diag,e.code)
     except Exception:self.store.finish(j['id'],'REVIEW_REQUIRED',answer,diag,'RESULT_VALIDATION_ERROR')
     else:self.store.finish(j['id'],'DRAFT_READY',answer,diag,artifact=artifact)
    else:self.store.finish(j['id'],'COMPLETED',answer,diag)
    # Complete output now exists in the local database; no duplicate spool required.
    try:part.unlink(missing_ok=True)
    except OSError:pass
   except ProbeError as e:
    status=e.http or diag.get('http_status'); diag['http_status']=status
    if status==429 or e.code in ('subscription_sharing_usage_limit_exceeded','subscription_sharing_usage_unavailable','rate_limit_exceeded'):self.halt('USAGE_LIMIT_REVIEW')
    if status in (401,403) or e.code in ('SIGN_IN_AGAIN_REQUIRED','PLAN_PERMISSION_NOT_GRANTED'):self.halt('ACCOUNT_REVIEW_REQUIRED')
    # Requests may have reached upstream even if connection broke. Never auto retry.
    state='CANCELLED' if not sent and e.code=='CANCELLED' else ('UNKNOWN' if sent and (e.code in ('CANCELLED','NETWORK_OR_TIMEOUT','NETWORK_OR_TLS_ERROR','STREAM_NO_COMPLETION','INFERENCE_TIMEOUT','STREAM_TRUNCATED') or status is None or status>=500) else 'FAILED')
    self.store.finish(j['id'],state,answer,diag,e.code)
   except Exception:self.store.finish(j['id'],'UNKNOWN' if sent else 'FAILED',answer,diag,'LOCAL_OR_STREAM_ERROR')
   finally:
    if reserved:self.accounts.release(j['account'])
    with self.guard:self.current=None
 def diagnostics(self):
  # Exclude account identifiers, labels, prompt, response, project, request ID and credentials.
  result=[]
  for r in self.store.list():
   j=self.store.get(r['id']); d=parse(j['diag']) if j['diag'] else {}; allowed={k:v for k,v in d.items() if k in ('http_status','content_type','content_type_mode','response_completed','stream_event_count','stream_bytes_read','stream_max_line_bytes','output_bytes_received','stream_limit_kind','stream_limit_bytes','elapsed_ms','usage')}; result.append({'state':j['state'],'kind':j['kind'],'error':j['error'],'diagnostics':allowed})
  return {'version':VERSION,'paused':self.pause.is_set(),'reason':self.reason,'api_submissions':self.api_allowed,'account_count':len(self.accounts.profiles()),'jobs':result}

class Server:
 def __init__(self,engine,port,control=None,api_key=None):
  self.control=control; self.engine=engine; self.key=api_key or secrets.token_urlsafe(32); outer=self
  class Handler(BaseHTTPRequestHandler):
   def setup(self):super().setup(); self.connection.settimeout(5)
   def log_message(self,*args):pass
   def respond(self,code,obj):
    body=dump(obj).encode(); self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
   def gate(self):
    if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+outer.key).encode()):self.respond(401,{'error':'UNAUTHORIZED'});return False
    if self.headers.get('Origin'):self.respond(403,{'error':'BROWSER_ORIGIN_BLOCKED'});return False
    return True
   def control_gate(self):
    if not outer.control or not outer.control.authorized(self.headers.get('Authorization',''),self.headers.get('Origin')):
     self.respond(401,{'error':'CONTROL_UNAUTHORIZED'});return False
    return True
   def do_GET(self):
    if urlsplit(self.path).path=='/control/v1/status':
     if not self.control_gate():return
     try:self.respond(200,outer.control.snapshot())
     except Exception:self.respond(500,{'error':'CONTROL_STATUS_ERROR'})
     return
    if not self.gate():return
    p=urlsplit(self.path).path; e=outer.engine
    if p=='/health':self.respond(200,{'version':VERSION,'gateway_id':e.store.identity,'paused':e.pause.is_set(),'reason':e.reason,'api_submissions':e.api_allowed});return
    if p=='/accounts':self.respond(200,{'accounts':e.accounts.profiles()});return
    if p=='/v1/models':self.respond(200,{'accounts':e.accounts.profiles()});return
    if p=='/workflows':self.respond(200,{'workflows':e.workflows()});return
    if p=='/jobs' or p=='/queue':self.respond(200,{'jobs':e.store.list()});return
    lookup=re.fullmatch('/jobs/by-idem/([A-Za-z0-9_-]{1,120})',p)
    if lookup:
     j=e.store.by_idem(lookup[1]); self.respond(200,j) if j else self.respond(404,{'error':'NOT_FOUND'});return
    m=re.fullmatch('/jobs/([a-f0-9]{32})(/result)?',p)
    if not m:self.respond(404,{'error':'NOT_FOUND'});return
    j=e.store.get(m[1]);
    if not j:self.respond(404,{'error':'NOT_FOUND'});return
    result={k:j[k] for k in ('id','state','account','model','project','kind','error','created','updated')}
    if m[2]:result.update(answer=j['answer'],diagnostics=parse(j['diag']) if j['diag'] else {},draft_zip_b64=base64.b64encode(j['artifact']).decode() if j['artifact'] else None)
    self.respond(200,result)
   def do_POST(self):
    if urlsplit(self.path).path=='/control/v1/action':
     if not self.control_gate():return
     from managed_control import ControlError
     try:
      require(not self.headers.get('Transfer-Encoding'),'TRANSFER_ENCODING_UNSUPPORTED'); n=int(self.headers.get('Content-Length','0')); require(0<n<=23_000_000,'BODY_SIZE_INVALID'); require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON_REQUIRED'); data=self.rfile.read(n); require(len(data)==n,'BODY_TRUNCATED')
      self.respond(200,outer.control.perform(parse(data)))
     except ProbeError as ex:self.respond(409,{'error':ex.code})
     except ControlError as ex:self.respond(409,{'error':str(ex)})
     except Exception:self.respond(400,{'error':'CONTROL_BAD_REQUEST'})
     return
    if not self.gate():return
    e=outer.engine; p=urlsplit(self.path).path
    try:
     if p=='/jobs':
      require(not self.headers.get('Transfer-Encoding'),'TRANSFER_ENCODING_UNSUPPORTED'); n=int(self.headers.get('Content-Length','0')); require(0<n<=23_000_000,'BODY_SIZE_INVALID'); require(self.headers.get('Content-Type','').split(';')[0]=='application/json','JSON_REQUIRED'); data=self.rfile.read(n); require(len(data)==n,'BODY_TRUNCATED'); j=parse(data)
      with e.guard:
       require(e.api_allowed,'API_SUBMISSION_NOT_ENABLED'); require(not e.pause.is_set(),'QUEUE_PAUSED'); require(not outer.control or not outer.control.shutdown.is_set(),'SERVICE_STOPPING'); jid=e.submit(j)
      self.respond(202,{'job_id':jid});return
     m=re.fullmatch('/jobs/([a-f0-9]{32})/cancel',p)
     if m:self.respond(200,{'cancel_requested':e.cancel_job(m[1])});return
     self.respond(404,{'error':'NOT_FOUND'})
    except ProbeError as ex:self.respond(409,{'error':ex.code})
    except Exception:self.respond(400,{'error':'BAD_REQUEST'})
  self.http=ThreadingHTTPServer(('127.0.0.1',port),Handler); self.http.daemon_threads=True; self.port=self.http.server_port; self.thread=threading.Thread(target=self.http.serve_forever,daemon=True); self.thread.start()
 def close(self):self.http.shutdown();self.http.server_close()
