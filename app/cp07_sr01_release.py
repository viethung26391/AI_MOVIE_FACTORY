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

def read_known(directory):
    directory=Path(directory).absolute()
    need(directory.is_dir() and directory.resolve()==directory,'SR01_GATEWAY_DIRECTORY_SCOPE')
    raws={name:gate.read_file(directory/name) for name in BASE}
    hashes={name:sha(raw) for name,raw in raws.items()}
    need(all(hashes[name] in (BASE[name],CANDIDATE[name]) for name in BASE),
         'SR01_GATEWAY_SOURCE_UNKNOWN')
    mode='BASE' if hashes==BASE else 'CANDIDATE' if hashes==CANDIDATE else 'MIXED'
    return mode,raws


def current(directory):
    mode,raws=read_known(directory)
    need(mode!='MIXED','SR01_GATEWAY_SOURCE_MIXED_OR_UNKNOWN')
    return mode,raws


def cap_ok(client):
    c=gate.caps(client)
    need(c.get('protocol')=='HF16_TEXT_V1'
         and c.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1'
         and 'JSON_OBJECT' in c.get('native_artifact_formats',[])
         and c.get('inline_json_receipt_v1') is True,'SR01_GATEWAY_CAPABILITY_MISMATCH')
    return True


def wait_running(manager,client,launcher_pid,*,clock=time.monotonic,sleep=time.sleep):
    # GatewayManager.start rotates the private instance token before spawning.
    # managed_pid authenticates that token, the local API key and the lifecycle
    # protocol. The service PID need not be the Windows venv/Store launcher PID.
    need(type(launcher_pid) is int and launcher_pid>0,'SR01_START_PID_INVALID')
    deadline=clock()+60
    while clock()<deadline:
        try:
            actual=manager.managed_pid()
            if type(actual) is int and actual>0 and manager.port_busy() and cap_ok(client):
                return actual
        except Exception:pass
        sleep(.5)
    raise RouteError('SR01_GATEWAY_START_NOT_VERIFIED')


def gateway_process_present(manager):
    """Only count Python processes running the known managed runner on Windows.
    Never print command lines, identify accounts or terminate processes.
    A failed process census is not evidence that the service is stopped.
    """
    if os.name!='nt' or not isinstance(manager,GatewayManager):return False
    command=(
        "$ErrorActionPreference='Stop'; "
        "$p=@(Get-CimInstance Win32_Process -Filter \"Name LIKE 'python%'\" | "
        "Where-Object { $_.CommandLine -match '(?i)(^|\\s)-m\\s+\"?hf16_gateway_run(\"|\\s|$)' }); "
        "[Console]::WriteLine($p.Count)"
    )
    p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],
                     capture_output=True,text=True,timeout=20)
    need(p.returncode==0 and p.stdout.strip().isdigit(),'SR01_PROCESS_CENSUS_UNAVAILABLE')
    return int(p.stdout.strip())>0


def stopped(manager):
    return not manager.port_busy() and not manager.running_owned() and not gateway_process_present(manager)


def ensure_stopped(manager,*,clock=time.monotonic,sleep=time.sleep):
    """Authenticate and drain any existing service; never stop an unrelated PID.
    Also allow a previously stopped service to be recovered from a valid journal.
    """
    deadline=clock()+30
    while clock()<deadline:
        pid=manager.managed_pid()
        if pid is not None:
            manager.stop()  # busy/drain refusal propagates without mutation
            need(stopped(manager) or not manager.port_busy(),'SR01_GATEWAY_NOT_STOPPED')
        if stopped(manager):
            return
        sleep(.5)
    raise RouteError('SR01_GATEWAY_STILL_RUNNING_OR_UNOWNED')


def safe_error(ex):
    value=str(ex)
    if isinstance(ex,RouteError) and value.startswith('SR01_') and len(value)<120 and value.replace('_','').isalnum():
        return value
    return type(ex).__name__


def diagnostic(manager,phase,ex):
    result={'phase':phase,'error':safe_error(ex)}
    try:result['managed_pid']=manager.managed_pid()
    except Exception:result['managed_pid']=None
    try:result['port_busy']=manager.port_busy()
    except Exception:result['port_busy']=None
    try:
        proc=getattr(manager,'_proc',None)
        result['launcher_exit_code']=proc.poll() if proc is not None else None
    except Exception:result['launcher_exit_code']=None
    # Allowlisted startup categories only, not raw logs/paths/cookies/keys.
    try:
        root=os.environ.get('HUNGPV_GATEWAY_LOG_ROOT')
        if root:
            p=Path(root)/'muse2api_stdout.log'
            with p.open('rb') as f:
                f.seek(max(0,p.stat().st_size-32000))
                tail=f.read().decode('utf-8','replace')
            result['recent_log_indicators']=[label for label,needle in (
                ('IMPORT_ERROR','ImportError'),('MODULE_NOT_FOUND','ModuleNotFoundError'),
                ('SYNTAX_ERROR','SyntaxError'),('PERMISSION_ERROR','PermissionError'),
                ('ADDRESS_IN_USE','10048'),('STARTUP_FAILURE','Application startup failed'),
                ('STARTUP_COMPLETE','Application startup complete')) if needle in tail]
    except (OSError,ValueError):pass
    return result


def journal_backup(report,saved):
    need(isinstance(saved,dict) and saved.get('schema')==SCHEMA
         and saved.get('before')==BASE and saved.get('after')==CANDIDATE
         and saved.get('state') in ('BACKUP_VERIFIED','INSTALLING','STARTING','APPLIED','ROLLED_BACK','MANUAL_RECOVERY_REQUIRED'),
         'SR01_JOURNAL_INVALID')
    name=saved.get('backup_name')
    need(isinstance(name,str) and name.startswith('backup_') and len(name)==39
         and all(c in '0123456789abcdef' for c in name[7:]),'SR01_BACKUP_SCOPE')
    backup=report/name
    need(backup.resolve()==backup.absolute() and backup.is_dir(),'SR01_BACKUP_SCOPE')
    manifest=link.load(backup/'manifest.json')
    need(manifest.get('schema')==SCHEMA and manifest.get('state')=='BACKUP_VERIFIED'
         and manifest.get('before')==BASE and manifest.get('after')==CANDIDATE
         and manifest.get('backup_name')==name and manifest.get('old_pid')==saved.get('old_pid'),
         'SR01_BACKUP_MANIFEST_INVALID')
    old={n:gate.read_file(backup/n) for n in BASE}
    need({n:sha(v) for n,v in old.items()}==BASE,'SR01_BACKUP_HASH')
    return manifest,old


def write_exact(directory,target):
    # Every current module must be recognized, even during rollback.
    _,existing=read_known(directory)
    for name,raw in target.items():
        if existing[name]!=raw:gate.atomic(directory/name,raw)
    need(read_known(directory)[1]==target,'SR01_INSTALLED_HASH_MISMATCH')


def apply(manager,client,report,fixture_check):
    """Resume exact known-source deployment, including failed v1 rollback.
    Caller holds Studio production and managed release locks.
    """
    directory=manager.directory
    mode,raws=read_known(directory)
    journal=report/'deployment.json'
    pid=manager.managed_pid()
    if journal.exists():
        need(journal.resolve()==journal.absolute() and journal.is_file(),'SR01_JOURNAL_SCOPE')
        saved=link.load(journal)
        manifest,old=journal_backup(report,saved)
        files=patch(old)
        fixture_check(files)
        if (mode=='CANDIDATE' and saved['state']=='APPLIED'
            and type(pid) is int and saved.get('new_pid')==pid):
            cap_ok(client)
            return saved
        print('SR01 RESUME',saved['state'],mode,flush=True)
    else:
        need(mode=='BASE','SR01_CANDIDATE_RUNTIME_UNVERIFIED_REVIEW_REQUIRED')
        need(type(pid) is int and pid>0,'SR01_MANAGED_GATEWAY_REQUIRED')
        cap_ok(client)
        old=raws;files=patch(old)
        fixture_check(files)
        backup=report/('backup_'+uuid.uuid4().hex)
        backup.mkdir(parents=True,exist_ok=False)
        for name,raw in old.items():
            gate.atomic(backup/name,raw)
            need(sha(gate.read_file(backup/name))==BASE[name],'SR01_BACKUP_HASH')
        manifest={'schema':SCHEMA,'state':'BACKUP_VERIFIED','before':BASE,'after':CANDIDATE,
                  'old_pid':pid,'backup_name':backup.name}
        link.save(backup/'manifest.json',manifest)
        link.save(journal,manifest)
        journal_backup(report,manifest)
    # Drain outside mutation/rollback block: a busy service must be left alone.
    ensure_stopped(manager)
    phase='INSTALL'
    try:
        need(stopped(manager),'SR01_GATEWAY_NOT_STOPPED')
        link.save(journal,dict(manifest,state='INSTALLING'))
        write_exact(directory,files)
        phase='START'
        link.save(journal,dict(manifest,state='STARTING'))
        launched=manager.start()
        launcher_pid=launched.get('pid')
        phase='VERIFY_RUNTIME'
        actual=wait_running(manager,client,launcher_pid)
        need(type(actual) is int and actual>0,'SR01_MANAGED_PID_INVALID')
        need(current(directory)==('CANDIDATE',files),'SR01_INSTALLED_HASH_MISMATCH')
        result=dict(manifest,state='APPLIED',new_pid=actual,launcher_pid=launcher_pid,
                    managed_restart_verified=True)
        link.save(journal,result)
        print('SR01 MANAGED START VERIFIED',json.dumps({'launcher_pid':launcher_pid,'service_pid':actual}),flush=True)
        return result
    except (Exception,KeyboardInterrupt) as ex:
        first=diagnostic(manager,phase,ex)
        print('SR01 APPLY DIAGNOSTIC',json.dumps(first,ensure_ascii=True),flush=True)
        rollback_phase='ROLLBACK_DRAIN'
        try:
            ensure_stopped(manager)
            need(stopped(manager),'SR01_ROLLBACK_GATEWAY_BUSY')
            rollback_phase='ROLLBACK_SOURCE'
            _,verified_old=journal_backup(report,manifest)
            write_exact(directory,verified_old)
            need(current(directory)==('BASE',old),'SR01_ROLLBACK_HASH_MISMATCH')
            rollback_phase='ROLLBACK_START'
            launched=manager.start()
            actual=wait_running(manager,client,launched.get('pid'))
            need(type(actual) is int and actual>0,'SR01_ROLLBACK_PID_INVALID')
            link.save(journal,dict(manifest,state='ROLLED_BACK',new_pid=actual,apply_error=first))
        except (Exception,KeyboardInterrupt) as rollback_error:
            second=diagnostic(manager,rollback_phase,rollback_error)
            print('SR01 ROLLBACK DIAGNOSTIC',json.dumps(second,ensure_ascii=True),flush=True)
            link.save(journal,dict(manifest,state='MANUAL_RECOVERY_REQUIRED',apply_error=first,rollback_error=second))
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
