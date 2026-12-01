"""SR03 real process-exit acceptance using an already completed SR01 receipt.

Only an isolated reproduction of an interrupted local commit is modified.
Real existing local Gateway result is read with GET, never submitted again.
No production project, provider generation, Gateway restart, or DB migration.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter,RouteError,digest,commit_received,plan_route
from .cp07_native_output import NativeMuseJSON,verify_identity,verify_result
from .cp07_sr01_release import PROBE_PID,PROBE_TASK,PROBE_CONTEXT,PROBE_PROMPT,EXPECTED

SCHEMA='SR03_CHECKPOINT_ACCEPTANCE_V1'
JOB='470f4b9b4843cfa342870163eec2a7f7252be3c787926f41d03b18488f360660'
TASK='SCENE_CONSULTATION'
MODE='MUSE ONLY'
CASES={'BEFORE_RESULT':73,'AFTER_RESULT':74}

def need(ok,code):
    if not ok:raise RouteError(code)

def plain(path):
    path=Path(path)
    need(path.resolve()==path.absolute() and path.is_file() and not path.is_symlink(),
         'SR03_FILE_SCOPE')
    return path

def read(path):
    p=plain(path)
    need(0<p.stat().st_size<=5_000_000,'SR03_FILE_SIZE')
    return link.load(p)

def paths(home):
    root=Path(home)/'hf16'/PROBE_PID
    return root/'unified_text_v1'/(PROBE_TASK+'.json'),root/'unified_text_v1'/(PROBE_TASK+'.result.json'),root/'native_text_v1'/PROBE_TASK/'request.json'

def identity():
    return digest({'project':PROBE_PID,'task_id':PROBE_TASK,'task':TASK,
                   'context':PROBE_CONTEXT,'instruction':PROBE_PROMPT})

def checked_seed(home):
    receipt,result,claim=paths(home)
    r=read(receipt);value=read(result);saved=read(claim)
    need(r.get('schema')=='CP07_UNIFIED_TEXT_V1' and r.get('task_id')==PROBE_TASK
         and r.get('state')=='COMPLETED' and r.get('provider')=='MUSE'
         and r.get('identity')==identity() and r.get('plan')==plan_route(MODE,TASK)
         and r.get('result_sha256')==digest(value) and value==EXPECTED
         and 'pending_result_sha256' not in r and r.get('connection_id')=='SR01_LOCAL'
         and r.get('model_id')=='muse-spark','SR03_ORIGINAL_ROUTE_INVALID')
    from .cp07_native_output import VERSION
    ident=digest({'version':VERSION,'project':PROBE_PID,'task_id':PROBE_TASK,
                  'task':TASK,'context':PROBE_CONTEXT,'instruction':PROBE_PROMPT})
    q=saved['request']
    body={'identity':ident,'request':q}
    need(saved==dict(body,sha256=digest(body)) and q['id']==JOB
         and link.sha(q['prompt'].encode())==q['prompt_sha256']
         and q['id']==digest({'version':VERSION,'identity':ident,'prompt_sha256':q['prompt_sha256']})
         and q['account_id'] is None,'SR03_ORIGINAL_NATIVE_CLAIM_INVALID')
    return r,value,saved

class GetOnly:
    def __init__(self,client):
        self.client=client;self.calls=0
    def _request(self,method,path,**kw):
        need(method=='GET' and path=='/v1/hf16/text/jobs/'+JOB,'SR03_GET_ONLY_GUARD')
        self.calls+=1
        return self.client._request(method,path,**kw)

def crash_worker(case,point):
    """Internal isolated child. Simulate an abrupt process exit, not power loss."""
    case=Path(case).absolute()
    need(point in CASES and case.name==point and case.resolve()==case
         and case.parent.name.startswith('run_'),'SR03_CHILD_SCOPE')
    seed=read(case/'seed.json')
    need(seed.get('schema')==SCHEMA and seed.get('point')==point
         and seed.get('value')==EXPECTED,'SR03_CHILD_SEED')
    receipt,result,_=paths(case)
    rec=read(receipt)
    need(rec.get('state')=='SEND_CLAIMED' and rec.get('identity')==identity()
         and rec.get('task_id')==PROBE_TASK and rec.get('plan')==plan_route(MODE,TASK)
         and rec.get('provider')=='MUSE' and not result.exists()
         and 'pending_result_sha256' not in rec,'SR03_CHILD_ROUTE')
    save=link.save
    def exit_at_checkpoint(path,obj):
        if (point=='BEFORE_RESULT' and path==result) or (
            point=='AFTER_RESULT' and path==receipt and obj.get('state')=='COMPLETED'):
            os._exit(CASES[point])
        return save(path,obj)
    with FileLock(str(receipt)+'.lock',timeout=0):
        link.save=exit_at_checkpoint
        try:commit_received(receipt,result,rec,seed['value'])
        finally:link.save=save
    raise RouteError('SR03_CRASH_NOT_REACHED')

def exercise(client,source,report,*,child=None):
    source=Path(source).resolve();report=Path(report).absolute()
    need(report.resolve()==report and source!=report and not report.is_relative_to(source),
         'SR03_REPORT_SCOPE')
    report.mkdir(parents=True,exist_ok=True)
    original=paths(source)
    before={str(p):link.sha(plain(p).read_bytes()) for p in original}
    route,value,claim=checked_seed(source)
    q=claim['request']
    guard=GetOnly(client)
    remote=guard._request('GET','/v1/hf16/text/jobs/'+JOB,timeout=15)
    verify_identity(q,remote)
    need(remote.get('cleanup_pending') is False and remote.get('send_boundary') is True,
         'SR03_REMOTE_RECEIPT_INCOMPLETE')
    raw,obj=verify_result(q,remote)
    need(obj==value,'SR03_REMOTE_RESULT_MISMATCH')
    run=report/('run_'+uuid.uuid4().hex)
    run.mkdir()
    cases=[]
    for point,code in CASES.items():
        case=run/point;case.mkdir()
        receipt,result,native_claim=paths(case)
        rec=dict(route,state='SEND_CLAIMED')
        rec.pop('result_sha256');rec.pop('reconciled_from',None)
        link.save(receipt,rec)
        link.save(native_claim,claim)
        link.save(case/'seed.json',{'schema':SCHEMA,'point':point,'value':value})
        if child is None:
            proc=subprocess.run([sys.executable,'-B','-m','app.cp07_sr03_acceptance',
                                 '--crash-worker',str(case),'--crash-at',point],
                                cwd=str(Path(__file__).resolve().parents[1]),timeout=45)
            exit_code=proc.returncode
        else:exit_code=child(case,point)
        need(exit_code==code,'SR03_CHILD_EXIT_NOT_VERIFIED')
        interrupted=read(receipt)
        need(interrupted.get('state')=='SEND_CLAIMED'
             and interrupted.get('pending_result_sha256')==digest(value)
             and result.is_file()==(point=='AFTER_RESULT'),'SR03_INTERRUPTED_CHECKPOINT_INVALID')
        # After an actual process exit, reconstruct the production router from
        # disk; recover missing file from the original exact GET, or use disk.
        count=guard.calls
        endpoints={}
        if point=='BEFORE_RESULT':
            native=NativeMuseJSON(guard,case,PROBE_PID)
            endpoints={'MUSE':native.endpoint('SR01_LOCAL','muse-spark',lambda:False)}
        router=UnifiedTextRouter(case,PROBE_PID,endpoints)
        got=router.run(PROBE_TASK,TASK,PROBE_CONTEXT,PROBE_PROMPT,mode=MODE)
        need(got==value and guard.calls-count==int(point=='BEFORE_RESULT'),'SR03_RECOVERY_MISMATCH')
        final=read(receipt)
        need(final.get('state')=='COMPLETED' and final.get('result_sha256')==digest(value)
             and 'pending_result_sha256' not in final,'SR03_FINAL_CHECKPOINT')
        # Reopen again without any endpoints: completed result must remain reusable.
        again=UnifiedTextRouter(case,PROBE_PID,{}).run(PROBE_TASK,TASK,PROBE_CONTEXT,PROBE_PROMPT,mode=MODE)
        need(again==value and guard.calls-count==int(point=='BEFORE_RESULT'),'SR03_CACHE_REUSE')
        cases.append({'point':point,'child_exit_code':exit_code,'state':'PASS',
                      'recovery_gets':guard.calls-count,'result_sha256':digest(got)})
    need(all(link.sha(plain(p).read_bytes())==before[str(p)] for p in original),
         'SR03_ORIGINAL_CHANGED')
    result={'schema':SCHEMA,'state':'PROCESS_EXIT_CHECKPOINT_RECOVERY_PASS',
            'job_id':JOB,'source':'EXISTING_AUTHENTICATED_COMPLETED_RECEIPT',
            'source_artifact_sha256':link.sha(raw),'cases':cases,
            'gateway_gets':guard.calls,'new_submissions':0,
            'original_receipts_unchanged':True,'production_project_used':False,
            'scope':'LOCAL_TEXT_CHECKPOINT_PROCESS_EXIT_NOT_POWER_LOSS_OR_FULL_FILM'}
    link.save(run/'acceptance.json',result)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',type=Path)
    p.add_argument('--report-root',type=Path)
    p.add_argument('--crash-worker',type=Path)
    p.add_argument('--crash-at',choices=tuple(CASES))
    a=p.parse_args()
    try:
        if a.crash_worker is not None:
            crash_worker(a.crash_worker,a.crash_at)
            return 2
        need(a.source_root is not None and a.report_root is not None,'SR03_REQUIRED_PATHS')
        from .d_storage import read_policy,active_roots,configure_d_storage
        from .workspace_paths import read_layout,same_path
        from .cp07_sr01_release import current
        from .cp07_sr02_acceptance import BoundaryRelease
        from .muse2api_manager import GatewayManager,LOCAL_URL
        from .providers import MuseClient
        root=a.source_root.resolve()
        pol=read_policy(root);layout=read_layout(root)
        need(pol is not None and layout is not None and same_path(pol['muse_home'],layout['muse_home']),
             'SR03_WORKSPACE_POLICY')
        home=active_roots(root)['data']
        backup=root.parent/'07. BACKUPS'
        report=a.report_root.absolute()
        need(report.resolve()==report and report==backup/'SR03'/'ACCEPTANCE_20261201',
             'SR03_REPORT_SCOPE')
        source=backup/'SR01'/'ACCEPTANCE_20261201'/'live_probe'
        configure_d_storage(root,pol,install_guard=False)
        manager=GatewayManager(pol['muse_home'])
        with FileLock(str(home/'studio_instance.lock'),timeout=0),FileLock(str(home/'r8_production.lock'),timeout=0),FileLock(str(manager.data_home/'gateway'/'mega01_release.lock'),timeout=0):
            need(current(manager.directory,spec=BoundaryRelease)[0]=='CANDIDATE'
                 and manager.managed_pid() is not None,'SR03_EXISTING_GATEWAY_REQUIRED')
            secret=manager.secret()
            client=MuseClient(secret,LOCAL_URL,timeout=15,admin_key=secret)
            try:
                result=exercise(client,source,report)
                print('SR03 ACCEPTANCE',json.dumps(result,ensure_ascii=True),flush=True)
                return 0
            finally:client.session.close()
    except (Exception,KeyboardInterrupt) as ex:
        code=str(ex)
        print('SR03 STOPPED',code if isinstance(ex,RouteError) and code.startswith(('SR03_','NATIVE_','PENDING_')) and len(code)<120 and code.replace('_','').isalnum() else type(ex).__name__,flush=True)
        return 2

if __name__=='__main__':raise SystemExit(main())
