"""SR01: exact-source, ownership-safe receiver release and one bounded live check.

No new connector, account import, quota bypass, forced kill or historic resend.
The operator must separately confirm permitted upstream automation/spend before
a new benign test. Without that confirmation this is deployment/read-only only.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from filelock import FileLock
from STAGE_MUSE_RECEIVER import BASE, CANDIDATE, patch, sha
from . import cp07_mega01_release as gate, gpt_gateway_link as link
from .cp07_native_output import NativeMuseJSON, verify_identity, native_review_summary, verify_result
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest
from .muse2api_manager import GatewayManager, LOCAL_URL
from .providers import MuseClient

SCHEMA='SR01_RECEIVER_RELEASE_V1'
OLD_JOB='2c5555851971ea1a1718a5a7dc79711f007def9e465185b76b6c73fb1682afd6'
OLD_PROMPT='3bb032414e8a1b86e5cba7f0f320a90d6de115cd810fdb362eaa01218d212f02'
OLD_TASK='PKG_7512cc01baeacb6ea31f3ec6ab316a462cf1b83dec13a1f6d4a2d2e0dc521a39_SC_d3e9f550f2e8a543d93c959fcca549fc'
PROBE_PID='SR01_ACCEPTANCE'
PROBE_TASK='SR01_NATIVE_PROBE'
PROBE_CONTEXT={'scene':{'id':'SR01_TEST_SCENE','script':'A fictional bird rests on a branch.'}}
PROBE_PROMPT=('Benign isolated text delivery test, not a film project. '
              'Return exactly {"schema":"HF16_CINEMA_ADVICE_V1","proposals":'
              '[{"scope":"SR01_TEST_SCENE","idea":"Bird rests.","tradeoff":"None."}]}. '
              'No external action, media, question or new factual claim.')
EXPECTED={'schema':'HF16_CINEMA_ADVICE_V1','proposals':[
          {'scope':'SR01_TEST_SCENE','idea':'Bird rests.','tradeoff':'None.'}]}

def need(ok,code):
    if not ok:raise RouteError(code)

def current(directory):
    directory=Path(directory).absolute()
    need(directory.is_dir() and directory.resolve()==directory,'SR01_GATEWAY_DIRECTORY_SCOPE')
    raws={name:gate.read_file(directory/name) for name in BASE}
    hashes={name:sha(raw) for name,raw in raws.items()}
    need(hashes in (BASE,CANDIDATE),'SR01_GATEWAY_SOURCE_MIXED_OR_UNKNOWN')
    return ('BASE' if hashes==BASE else 'CANDIDATE'),raws

def cap_ok(client):
    c=gate.caps(client)
    need(c.get('protocol')=='HF16_TEXT_V1'
         and c.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1'
         and 'JSON_OBJECT' in c.get('native_artifact_formats',[])
         and c.get('inline_json_receipt_v1') is True,'SR01_GATEWAY_CAPABILITY_MISMATCH')
    return True

def wait_running(manager,client,pid,*,clock=time.monotonic,sleep=time.sleep):
    deadline=clock()+40
    while clock()<deadline:
        try:
            if manager.managed_pid()==pid and cap_ok(client):return pid
        except Exception:pass
        sleep(.5)
    raise RouteError('SR01_GATEWAY_START_NOT_VERIFIED')

def stopped(manager):
    return not manager.port_busy() and not manager.running_owned()

def apply(manager,client,report,fixture_check):
    """Caller holds the existing Studio production and managed release locks."""
    directory=manager.directory
    mode,raws=current(directory)
    old_pid=manager.managed_pid()
    need(type(old_pid) is int and old_pid>0,'SR01_MANAGED_GATEWAY_REQUIRED')
    cap_ok(client)
    journal=report/'deployment.json'
    if mode=='CANDIDATE':
        # Never assume a previous interrupted installation completed.
        saved=link.load(journal) if journal.is_file() else {}
        need(saved.get('schema')==SCHEMA and saved.get('state')=='APPLIED'
             and saved.get('after')==CANDIDATE and saved.get('new_pid')==old_pid,
             'SR01_CANDIDATE_RUNTIME_UNVERIFIED_REVIEW_REQUIRED')
        backup_name=saved.get('backup_name')
        need(isinstance(backup_name,str) and backup_name.startswith('backup_') and Path(backup_name).name==backup_name,'SR01_BACKUP_SCOPE')
        for name in BASE:
            need(sha(gate.read_file(report/backup_name/name))==BASE[name],'SR01_BACKUP_HASH')
        fixture_check(raws)
        return saved
    files=patch(raws)
    fixture_check(files)
    backup=report/('backup_'+uuid.uuid4().hex)
    backup.mkdir(parents=True,exist_ok=False)
    for name,raw in raws.items():
        gate.atomic(backup/name,raw)
        need(sha(gate.read_file(backup/name))==BASE[name],'SR01_BACKUP_HASH')
    manifest={'schema':SCHEMA,'state':'BACKUP_VERIFIED','before':BASE,'after':CANDIDATE,
              'old_pid':old_pid,'backup_name':backup.name}
    link.save(backup/'manifest.json',manifest)
    link.save(journal,manifest)
    # Authenticated lifecycle stop refuses active work. No force-kill fallback.
    need(manager.managed_pid()==old_pid,'SR01_GATEWAY_PID_CHANGED')
    manager.stop()
    need(stopped(manager),'SR01_GATEWAY_NOT_STOPPED')
    mutated=[]
    try:
        need(current(directory)==('BASE',raws),'SR01_SOURCE_CHANGED_DURING_DRAIN')
        for name,raw in files.items():
            mutated.append(name)
            gate.atomic(directory/name,raw)
        need(current(directory)==('CANDIDATE',files),'SR01_INSTALLED_HASH_MISMATCH')
        started=manager.start()
        pid=started.get('pid')
        need(type(pid) is int and pid>0,'SR01_START_PID_INVALID')
        wait_running(manager,client,pid)
        need(current(directory)==('CANDIDATE',files),'SR01_INSTALLED_HASH_MISMATCH')
        result=dict(manifest,state='APPLIED',new_pid=pid,managed_restart_verified=True)
        link.save(journal,result)
        return result
    except (Exception,KeyboardInterrupt):
        try:
            # Do not modify a live/unverified process. Never kill a PID.
            if not stopped(manager):
                need(manager.managed_pid() is not None,'SR01_ROLLBACK_OWNERSHIP_REQUIRED')
                manager.stop()
            need(stopped(manager),'SR01_ROLLBACK_GATEWAY_BUSY')
            for name in mutated:
                old=gate.read_file(backup/name)
                need(sha(old)==BASE[name],'SR01_ROLLBACK_BACKUP_HASH')
                # Only our known old/new bytes may be replaced.
                need(sha(gate.read_file(directory/name)) in (BASE[name],CANDIDATE[name]),
                     'SR01_ROLLBACK_EXTERNAL_CHANGE')
                gate.atomic(directory/name,old)
            need(current(directory)==('BASE',raws),'SR01_ROLLBACK_HASH_MISMATCH')
            pid=manager.start().get('pid')
            need(type(pid) is int and pid>0,'SR01_ROLLBACK_PID_INVALID')
            wait_running(manager,client,pid)
            link.save(journal,dict(manifest,state='ROLLED_BACK',new_pid=pid))
        except (Exception,KeyboardInterrupt):
            link.save(journal,dict(manifest,state='MANUAL_RECOVERY_REQUIRED'))
            raise RouteError('SR01_APPLY_FAILED_MANUAL_RECOVERY_REQUIRED') from None
        raise RouteError('SR01_APPLY_FAILED_ROLLED_BACK') from None

def run_fixtures(report,files):
    need({k:sha(v) for k,v in files.items()}==CANDIDATE,'SR01_FIXTURE_SOURCE_HASH')
    folder=report/('receiver_fixture_'+uuid.uuid4().hex)
    folder.mkdir()
    for name,raw in files.items():gate.atomic(folder/name,raw)
    command=[sys.executable,'-B',str(Path(__file__).resolve().parents[1]/'TEST_STAGED_MUSE_RECEIVER.py'),str(folder)]
    p=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
    # Only isolated fixture output, never provider responses or cookies.
    (folder/'fixture.log').write_text(p.stdout+p.stderr,encoding='utf-8')
    need(p.returncode==0 and 'Ran 9 tests' in p.stdout+p.stderr,'SR01_RECEIVER_FIXTURE_FAILED')
    print('SR01 RECEIVER FIXTURE 9/9 PASS',flush=True)

def inspect_old(client,home):
    """Exact historical job inspection, GET only, no changes to production."""
    root=Path(home)/'hf16'
    if not root.is_dir():return {'state':'OLD_CLAIM_NOT_FOUND'}
    claims=[]
    for i,project in enumerate(root.iterdir()):
        if i>=4000:return {'state':'OLD_CLAIM_SCAN_LIMIT'}
        if not project.is_dir() or project.resolve()!=project.absolute():continue
        p=project/'native_text_v1'/OLD_TASK/'request.json'
        if p.is_file() and p.resolve()==p.absolute() and 0<p.stat().st_size<=2000000:
            claim=link.load(p);req=claim.get('request',{})
            if req.get('id')==OLD_JOB and req.get('prompt_sha256')==OLD_PROMPT:
                need(claim.get('sha256')==digest({'identity':claim['identity'],'request':req})
                     and link.sha(req['prompt'].encode())==OLD_PROMPT,'SR01_OLD_CLAIM_HASH')
                claims.append(req)
    if len(claims)!=1:return {'state':'OLD_CLAIM_NOT_UNIQUE','matches':len(claims)}
    req=claims[0]
    r=client._request('GET','/v1/hf16/text/jobs/'+OLD_JOB,timeout=15)
    verify_identity(req,r)
    obs=native_review_summary(req,r)
    state=r.get('state')
    result={'job_id':OLD_JOB,'state':state if state in ('COMPLETED','FAILED','UNKNOWN','RUNNING','QUEUED') else 'UNVERIFIED',
            'send_boundary':r.get('send_boundary') is True,'safe_retry':r.get('safe_retry') is True,
            'preserved_review':obs is not None,'verified_result':False,'no_resend':True}
    if state=='COMPLETED' and r.get('cleanup_pending') is False:
        try:
            _,value=verify_result(req,r)
            result['verified_result']=isinstance(value,dict)
        except Exception:pass
    return result

class ProbeClient:
    """Allow a single local job POST; no retries, fallback or unrelated route."""
    def __init__(self,client,folder,allow_send):
        self.client=client;self.folder=folder;self.allow_send=allow_send
        self.claim=folder/'submit_once.json'
    def _request(self,method,path,**kw):
        if method=='GET' and path=='/v1/hf16/text/capabilities':
            return self.client._request(method,path,**kw)
        if method=='POST' and path=='/v1/hf16/text/jobs':
            need(self.allow_send and not self.claim.exists(),'SR01_PROBE_POST_ALREADY_CLAIMED_NO_RESEND')
            req=kw.get('json')
            need(isinstance(req,dict) and req.get('account_id') is None,'SR01_PROBE_REQUEST_INVALID')
            link.save(self.claim,{'id':req['id'],'request_sha256':digest(req),'no_retry':True})
            return self.client._request(method,path,**kw)
        if method=='GET' and self.claim.is_file():
            saved=link.load(self.claim)
            need(path=='/v1/hf16/text/jobs/'+saved['id'],'SR01_PROBE_GET_SCOPE')
            return self.client._request(method,path,**kw)
        raise RouteError('SR01_PROBE_REQUEST_NOT_AUTHORIZED_NO_RESEND')

def live_probe(client,folder,*,allow_new=False):
    folder.mkdir(parents=True,exist_ok=True)
    wrapped=ProbeClient(client,folder,allow_new)
    native=NativeMuseJSON(wrapped,folder,PROBE_PID)
    router=UnifiedTextRouter(folder,PROBE_PID,{'MUSE':native.endpoint('SR01_LOCAL','muse-spark',lambda:True)})
    receipt=router.root/(PROBE_TASK+'.json')
    if not receipt.exists():
        need(allow_new and not wrapped.claim.exists(),'SR01_LIVE_AUTHORIZATION_REQUIRED')
        from .cp07_scene_pool import observe
        view=observe(client.accounts(),client.pool_health())
        need(view is not None and view['free']['text']>0,'SR01_NO_OBSERVED_READY_MUSE')
    else:
        need(wrapped.claim.is_file(),'SR01_PROBE_INCOMPLETE_NO_RESEND')
    value=router.run(PROBE_TASK,'SCENE_CONSULTATION',PROBE_CONTEXT,PROBE_PROMPT,mode='MUSE ONLY')
    need(value==EXPECTED,'SR01_LIVE_RESULT_CONTENT_MISMATCH')
    # Exact same Native request is fetched again; wrapper rejects all repeat POSTs.
    wrapped.allow_send=False
    recovered=native.recover(PROBE_TASK,'SCENE_CONSULTATION',PROBE_CONTEXT,PROBE_PROMPT)
    need(recovered==value,'SR01_LIVE_RECOVERY_RESULT_MISMATCH')
    # Recreate router without a provider to verify durable cache reuse.
    cached=UnifiedTextRouter(folder,PROBE_PID,{}).run(PROBE_TASK,'SCENE_CONSULTATION',
                  PROBE_CONTEXT,PROBE_PROMPT,mode='MUSE ONLY')
    need(cached==value,'SR01_LIVE_CACHE_MISMATCH')
    status=link.load(native.root/PROBE_TASK/'status.json')
    need(status.get('state')=='COMPLETED' and status.get('cleanup_pending') is False
         and status.get('semantic_state')=='JSON_RECEIVED','SR01_LIVE_STATUS_INVALID')
    return {'state':'LIVE_DELIVERY_AND_GET_ONLY_REUSE_PASS','job_id':status['id'],
            'response_source':status['response_source'],'artifact_sha256':status['artifact_sha256'],
            'logical_job_claims':1,'automatic_retry':False,'production_project_used':False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',required=True,type=Path)
    p.add_argument('--report-root',required=True,type=Path)
    p.add_argument('--allow-new-authorized-muse-probe',action='store_true')
    a=p.parse_args()
    try:
        from .d_storage import read_policy,active_roots,configure_d_storage
        from .workspace_paths import read_layout,same_path
        root=a.source_root.resolve()
        policy=read_policy(root);layout=read_layout(root)
        need(policy is not None and layout is not None and same_path(policy['muse_home'],layout['muse_home']),'SR01_WORKSPACE_POLICY')
        roots=active_roots(root);home=roots['data']
        report=a.report_root.absolute()
        backup_root=root.parent/'07. BACKUPS'
        need(report.resolve()==report and report.is_relative_to(backup_root) and report!=backup_root,
             'SR01_REPORT_SCOPE')
        report.mkdir(parents=True,exist_ok=True)
        # Explicit narrowly scoped gateway maintenance is outside the Studio
        # storage audit hook; all new reports and temp use the managed D paths.
        configure_d_storage(root,policy,install_guard=False)
        manager=GatewayManager(policy['muse_home'])
        with FileLock(str(home/'studio_instance.lock'),timeout=0), FileLock(str(home/'r8_production.lock'),timeout=0), FileLock(str(manager.data_home/'gateway'/'mega01_release.lock'),timeout=0), FileLock(str(report/'sr01.lock'),timeout=0):
            secret=manager.secret()
            client=MuseClient(secret,LOCAL_URL,timeout=10,admin_key=secret)
            try:
                deployed=apply(manager,client,report,lambda files:run_fixtures(report,files))
                print('SR01 GATEWAY APPLIED / MANAGED PID VERIFIED',flush=True)
                old=inspect_old(client,home)
                link.save(report/'old_job_observation.json',old)
                print('SR01 OLD JOB',json.dumps(old,ensure_ascii=True),flush=True)
                probe_dir=report/'live_probe'
                if not a.allow_new_authorized_muse_probe and not (probe_dir/'submit_once.json').exists():
                    print('SR01 LIVE NOT RUN: PROVIDER AUTHORIZATION / COST CONFIRMATION REQUIRED',flush=True)
                    return 3
                live=live_probe(client,probe_dir,allow_new=a.allow_new_authorized_muse_probe)
                result={'schema':SCHEMA,'deployment':deployed,'old_job':old,'live':live,
                        'negative_cases':'OFFLINE_FIXTURES_ONLY','old_job_recovered':False}
                link.save(report/'acceptance.json',result)
                print('SR01 ACCEPTANCE',json.dumps(result,ensure_ascii=True),flush=True)
                print('SR01 LIVE DELIVERY / GET-ONLY REUSE PASS; HISTORICAL JOB NOT MUTATED',flush=True)
                return 0
            finally:client.session.close()
    except (Exception,KeyboardInterrupt) as ex:
        code=str(ex)
        safe=code if isinstance(ex,RouteError) and code.startswith(('SR01_','NATIVE_','TASK_','PENDING_','NO_READY_')) and len(code)<120 and code.replace('_','').isalnum() else type(ex).__name__
        print('SR01 STOPPED',safe,flush=True)
        return 2

if __name__=='__main__':raise SystemExit(main())
