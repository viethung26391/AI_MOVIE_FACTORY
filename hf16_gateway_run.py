"""Managed loopback Uvicorn runner. Authenticated drain; never terminate by PID."""
import asyncio,hmac,json,os,threading
from pathlib import Path
from fastapi import HTTPException,Header,Depends
from starlette.responses import JSONResponse

class DrainGate:
    def __init__(self):self.lock=threading.RLock();self.active=0;self.draining=False
    def enter(self):
        with self.lock:
            if self.draining:return False
            self.active+=1;return True
    def leave(self):
        with self.lock:self.active-=1
    def drain(self,busy):
        with self.lock:
            if self.draining:return True
            if self.active or busy():return False
            self.draining=True;return True

gate=DrainGate()
PREFIX='/v1/hf16/lifecycle/'
class Admission:
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope.get('path') in (PREFIX+'status',PREFIX+'stop'):
            return await self.app(scope,receive,send)
        if not gate.enter():return await JSONResponse({'detail':'GATEWAY_DRAINING'},503)(scope,receive,send)
        try:await self.app(scope,receive,send)
        finally:gate.leave()

def pending_jobs(module):
    if module.GEN_LOCK.locked() or module.KEEPALIVE_STATE.get('running') or module.ACCOUNT_POOL.busy_accounts:return True
    if any(t.get('status') not in ('completed','failed','cancelled','canceled','success','succeeded','done','unknown') for t in list(module.store.tasks.values())):return True
    for folder in ('hf16_text_jobs','hf15_media_tasks'):
        for f in (Path(module.CFG.data_dir)/folder).glob('*/status.json'):
            try:state=json.loads(f.read_text(encoding='utf-8')).get('state')
            except (OSError,ValueError):return True
            if state not in ('COMPLETED','FAILED','UNKNOWN','REFUSED','CANCELLED'):return True
    return False

def install(module,server,token):
    if len(token)<32:raise RuntimeError('Missing managed instance token')
    def ownership(x_hf16_instance:str=Header(default=''),_=Depends(module.auth)):
        if not module.CFG.api_key or not hmac.compare_digest(x_hf16_instance,token):raise HTTPException(403,'Managed instance identity mismatch')
    @module.app.get(PREFIX+'status')
    def status(_=Depends(ownership)):
        return {'protocol':'HF16_GATEWAY_CONTROL_V1','pid':os.getpid(),'draining':gate.draining}
    @module.app.post(PREFIX+'stop')
    async def stop(_=Depends(ownership)):
        if not gate.drain(lambda:pending_jobs(module)):raise HTTPException(409,'Gateway has active requests/jobs; retry after completion')
        # Signal actual Uvicorn Server; shutdown hook runs normally.
        asyncio.get_running_loop().call_later(.25,setattr,server,'should_exit',True)
        return {'accepted':True}
    module.app.add_middleware(Admission)
    module.app.state.hf16_lifecycle_gate=gate

def main():
    import app as module,uvicorn
    token=os.environ.pop('HUNGPV_MUSE_INSTANCE','')
    server=uvicorn.Server(uvicorn.Config(module.app,host='127.0.0.1',port=18610,access_log=False))
    install(module,server,token);server.run()
if __name__=='__main__':main()
