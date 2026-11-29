"""Cooperative multi-project production, one SQLite writer, global gateway job cap.
Projects have independent checkpoints. No account pinning claim; gateway owns account selection.
"""
import time,shutil
from . import r8_engine as eng
from .asr_worker import ASRWorker
from .progress import clean_progress_detail
from .canvas_direct import Plan
from . import asset_reuse,pro_master

def job_budget(store,pid,attempts=10):
    _,shots,slots=Plan(store,pid).scope('')
    base=[s for s in slots if not pro_master.is_sheet(s)]
    owners={(s['owner_type'],s['owner_id']) for s in base if asset_reuse.is_master(s)}
    return max(1,attempts*(len(base)+2*len(owners)+len(shots)))

def run_batch(store,home,projects,client,model,cap,stop,notify,allow_refs,direction_clients=None,autonomous=False):
    # Reject conflicting unresolved jobs outside batch rather than speculate about ownership.
    ids={pid for pid,mode in projects}
    if len(ids)!=len(projects) or not ids:raise ValueError('Danh sách dự án sai hoặc trùng')
    jobs=store.many('SELECT project_id,status FROM muse_jobs')
    if any(j['project_id'] not in ids and j['status'].lower() in eng.ACTIVE for j in jobs):raise ValueError('Còn Job của dự án khác; cần đối soát trước khi chạy lô')
    if shutil.disk_usage(home).free<1024**3:raise ValueError('Ổ dữ liệu thiếu chỗ trống')
    if not autonomous:client.health()
    engines={};results={};shared=ASRWorker()
    try:
        for pid,mode in projects:
            e=eng.Engine(store,home,pid,'',mode,client,model,cap,stop,lambda x:None,budget=job_budget(store,pid),allow_refs=allow_refs,professional=True,parallel=True,auto_draft=True,max_attempts=10,factory_scope=True,direction_gpt=(direction_clients or {}).get(pid),autonomous=autonomous)
            e.asr_worker=shared;engines[pid]=e;e.say('Factory: bắt đầu '+mode)
        active=dict(engines);last=time.monotonic()
        while active and not stop.is_set():
            moved=False
            for pid,e in list(active.items()):
                if stop.is_set():break
                try:state,errors=e.step()
                except Exception as ex:state,errors='BLOCKED',[clean_progress_detail(ex)]
                if state=='WORK':moved=True;continue
                if autonomous and state in ('WAIT','BLOCKED'):
                    from .hf16_autonomous import waiting_state,MESSAGES
                    wait=waiting_state(e.pool_view,state=='WAIT',getattr(e,'recovery_waiting',False),e.resource_wait)
                    if wait:e.say(MESSAGES[wait],wait,errors);continue
                if state=='WAIT':e.say('Factory: chờ Muse / dependency','RUNNING',errors);continue
                terminal='COMPLETE' if state=='COMPLETE' else ('REVIEW_REQUIRED' if autonomous else 'BLOCKED')
                e.say('Factory: '+('chờ duyệt' if terminal=='COMPLETE' else 'cần xử lý'),terminal,errors);results[pid]={'mode':e.mode,'status':terminal};active.pop(pid);moved=True
            notify({'status':'RUNNING','project_id':'','factory_summary':dict(results),'message':'Factory: '+str(len(active))+' dự án đang chạy; '+str(len(results))+' dự án đã kết thúc lượt'})
            if moved:last=time.monotonic()
            if not autonomous and time.monotonic()-last>1800:
                for pid,e in active.items():e.say('Factory: hết thời gian không tiến triển, giữ Job','BLOCKED');results[pid]={'mode':e.mode,'status':'BLOCKED'}
                active.clear();break
            if active:stop.wait(.3 if moved else 2)
        for pid,e in active.items():e.say('Factory: dừng an toàn','PAUSED');results[pid]={'mode':e.mode,'status':'PAUSED'}
        return {'status':'COMPLETE' if all(x['status']=='COMPLETE' for x in results.values()) else 'BLOCKED','project_id':'','factory_summary':results,'message':'Factory đã kết thúc lượt; xem trạng thái từng dự án'}
    finally:
        for e in engines.values():
            if e.recovery_executor:e.recovery_executor.shutdown(wait=True,cancel_futures=True)
            if e.executor:e.executor.shutdown(wait=True);e.drain()
        shared.close()
