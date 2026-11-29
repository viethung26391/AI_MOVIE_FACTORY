"""Headless gateway management; OAuth remains inside the existing Accounts engine."""
from __future__ import annotations
import base64, json, re, threading, hmac, secrets, uuid
from pathlib import Path
from managed_common import PROTOCOL,atomic

class ControlError(Exception):pass

def need(ok,code):
    if not ok:raise ControlError(code)

class Control:
    def __init__(self,engine,root,workflows,max_zip=16*1024*1024):
        self.e=engine;self.root=Path(root);self.admin_key=secrets.token_urlsafe(32);self.instance=uuid.uuid4().hex
        self.workflow_names=dict(workflows);self.max_zip=max_zip;self.lock=threading.RLock();self.auth_cancel=threading.Event();self.auth_busy=False;self.auth_status='SIGN_IN_REQUIRED';self.shutdown=threading.Event();self.policy=self.root/'managed_policy.json';self.enabled=False
        try:self.enabled=json.loads(self.policy.read_text())=={'allow_automatic_jobs':True}
        except (OSError,ValueError):pass
        # Never silently replay a previous unfinished job after service restart.
        pending=any(j['state'] in ('QUEUED','RUNNING','UNKNOWN') for j in self.e.store.list())
        if self.enabled and not pending:self.e.api_allowed=True;self.e.resume()
        elif pending:self.e.halt('RESTART_QUEUE_REVIEW')
    def persist(self,enabled):
        atomic(self.policy,json.dumps({'allow_automatic_jobs':enabled}).encode());self.enabled=enabled
    def observe_halt(self):
        with self.lock:
            if self.enabled and self.e.pause.is_set() and self.e.reason in ('USAGE_LIMIT_REVIEW','ACCOUNT_REVIEW_REQUIRED'):
                # Require fresh approval after a quota/auth hold, including after restart.
                self.persist(False);self.e.api_allowed=False
    def authorized(self,header,origin):return not origin and hmac.compare_digest(header.encode(),('Bearer '+self.admin_key).encode())
    def snapshot(self):
        self.observe_halt()
        with self.lock:
            jobs=self.e.store.list()
            from gateway_core import VERSION
            return {'version':VERSION,'protocol':PROTOCOL,'instance':self.instance,'gateway_id':self.e.store.identity,'paused':self.e.pause.is_set(),'reason':self.e.reason,'api_submissions':self.e.api_allowed,'enabled':self.enabled,'auth_busy':self.auth_busy,'auth_status':self.auth_status,'current':self.e.current,'accounts':self.e.accounts.profiles(),'workflows':[{'hash':k,'name':self.workflow_names.get(k,'Workflow tùy chọn')} for k in self.e.workflows()],'jobs':jobs[:100]+[j for j in jobs[100:] if j['state'] in ('RUNNING','QUEUED')],'queued':sum(j['state']=='QUEUED' for j in jobs),'shutting_down':self.shutdown.is_set()}
    def perform(self,d):
        need(isinstance(d,dict) and d.get('instance')==self.instance,'INSTANCE_MISMATCH');name=d.get('action')
        allowed={'enable':set(),'pause':set(),'signin':{'label','account'},'cancel_signin':set(),'logout':{'account'},'import_workflow':{'zip_b64'},'cancel_job':{'job_id'},'diagnostics':set(),'monitor':{'job_id'},'repair':{'job_id','feedback'},'shutdown':set()}
        need(isinstance(name,str) and name in allowed and set(d)<=allowed[name]|{'action','instance'},'UNKNOWN_CONTROL_ACTION')
        with self.lock:
            need(not self.shutdown.is_set(),'SERVICE_STOPPING')
            if name=='enable':
                self.persist(True)
                with self.e.guard:self.e.api_allowed=True;self.e.resume()
            elif name=='pause':
                self.persist(False)
                with self.e.guard:self.e.api_allowed=False;self.e.halt('USER_PAUSED')
            elif name=='signin':
                need(not self.auth_busy,'AUTH_ALREADY_RUNNING');label=d.get('label');account=d.get('account')
                need(isinstance(label,str) and 0<len(label.strip())<=80,'INVALID_LABEL')
                need(account is None or isinstance(account,str) and re.fullmatch('[a-f0-9]{32}',account),'INVALID_ACCOUNT')
                if account:need(any(p['id']==account for p in self.e.accounts.profiles()),'ACCOUNT_NOT_FOUND')
                self.auth_busy=True;self.auth_cancel.clear();self.auth_status='WAIT_BROWSER_AUTHORIZATION'
                def run():
                    result='SIGN_IN_FAILED'
                    try:
                        self.e.accounts.signin(label,account,self.auth_cancel,lambda *args:None);result='SIGN_IN_OK'
                    except Exception as ex:
                        code=getattr(ex,'code','SIGN_IN_FAILED');result=code if isinstance(code,str) and re.fullmatch('[A-Za-z0-9_]{1,100}',code) else 'SIGN_IN_FAILED'
                    finally:
                        with self.lock:self.auth_status=result;self.auth_busy=False
                threading.Thread(target=run,daemon=True).start()
            elif name=='cancel_signin':self.auth_cancel.set()
            elif name=='logout':
                account=d.get('account');need(isinstance(account,str) and any(p['id']==account for p in self.e.accounts.profiles()),'ACCOUNT_NOT_FOUND');self.e.accounts.logout(account)
            elif name=='import_workflow':
                b=d.get('zip_b64');need(isinstance(b,str) and len(b)<=((self.max_zip+2)//3)*4,'ZIP_SIZE_LIMIT')
                try:raw=base64.b64decode(b,validate=True)
                except ValueError:raise ControlError('BAD_BASE64') from None
                need(len(raw)<=self.max_zip,'ZIP_SIZE_LIMIT');return {'workflow':self.e.install_workflow(raw)}
            elif name=='cancel_job':
                jid=d.get('job_id');need(isinstance(jid,str) and re.fullmatch('[a-f0-9]{32}',jid),'INVALID_JOB_ID');return {'cancel_requested':self.e.cancel_job(jid)}
            elif name in ('monitor','repair'):
                jid=d.get('job_id');need(isinstance(jid,str) and re.fullmatch('[a-f0-9]{32}',jid),'INVALID_JOB_ID')
                if name=='monitor':return self.e.monitor(jid)
                with self.e.guard:
                    need(self.e.api_allowed and not self.e.pause.is_set(),'GATEWAY_PAUSED_OR_API_DISABLED')
                    return {'job_id':self.e.repair(jid,d.get('feedback'))}
            elif name=='diagnostics':return self.e.diagnostics()
            elif name=='shutdown':
                # Stop only while idle; queued jobs remain durable. No process killing.
                with self.e.guard:
                    need(not self.e.current and not self.auth_busy,'SERVICE_BUSY');self.e.api_allowed=False;self.e.halt('SHUTDOWN');self.shutdown.set()
            return {'ok':True}
