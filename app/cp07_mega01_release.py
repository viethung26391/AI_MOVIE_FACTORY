"""MEGA01 managed Gateway release gate and isolated live probe.

Default is read-only preflight. --apply explicitly allows a graceful managed
restart after hash verification. --live explicitly allows one benign logical
Muse test; no production project, automatic retries or alternate providers.
"""
import argparse,hashlib,json,os,subprocess,sys,tempfile,time,uuid
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import digest
from .cp07_conversation_integration import VERSION,EXACT_MODE,turn_summary
from .cp07_native_output import verify_identity,verify_result,verify_review
from .muse2api_manager import GatewayManager,LOCAL_URL
from .providers import MuseClient

GATEWAY_COMMIT='9a278404214361060e98c3b77c601ed8587a0436'
BASELINE={
'app.py':'6c2cc7968afaedfd387e0dc254449976c96075daf10db4c9593a257ba8ad7920',
'engine.py':'38d008a193d1215ed279a535c012b483ff8336e3d9bcd437dfa46064f1df2677',
'hf15_media.py':'a09a0f9b354d21c0ec385b40296f73e9727d2f7eb3637d4ad80d2fbf30cfa607',
'hf16_gateway_run.py':'b736db9c6a9f1e4dad6221aa955f649ccead39198e8196f989246f3d657801de',
'hf16_native_artifacts.py':'2f5bd283b8df259177ddf4b478716affb4e2e13cc8beab02dd8e8de70b41f39c',
'hf16_text_jobs.py':'acf562c9a0d9745b24142aea5660e57c0cf74f522096d98f7fd2ad068ae062b7',
}
BLOBS={'hf16_conversation.py':'db05dbb0334989880fe659defd4063cb3dc71d9a',
       'hf16_native_artifacts.py':'7332397553cd2d68b64658cf677d5792607d36a0',
       'hf16_text_jobs.py':'6c631c9182eeb52ec0d10480b5f0f06646309387'}

def require(ok,code):
    if not ok:raise ValueError(code)

def git_blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+bytes(1)+raw).hexdigest()

def load_release(repo):
    files={}
    for name,sha in BLOBS.items():
        actual=subprocess.check_output(['git','rev-parse',GATEWAY_COMMIT+':'+name],cwd=repo,text=True).strip()
        require(actual==sha,'GATEWAY_RELEASE_TREE_MISMATCH')
        raw=subprocess.check_output(['git','cat-file','blob',sha],cwd=repo)
        require(git_blob(raw)==sha,'GATEWAY_RELEASE_BLOB_MISMATCH')
        compile(raw,name,'exec')
        files[name]=raw
    return files

def read_file(path):
    require(path.is_file() and not path.is_symlink() and path.resolve()==path.absolute(),'GATEWAY_FILE_SCOPE')
    return path.read_bytes()

def preflight(directory,files):
    require(directory.resolve()==directory.absolute() and directory.is_dir(),'GATEWAY_DIRECTORY')
    for name,expected in BASELINE.items():
        if name not in files:require(link.sha(read_file(directory/name))==expected,'GATEWAY_UNCHANGED_SOURCE_MISMATCH:'+name)
    old={};states=[]
    for name,raw in files.items():
        path=directory/name
        require(not path.is_symlink(),'GATEWAY_FILE_SCOPE')
        if path.exists():
            current=read_file(path)
            if current==raw:states.append('NEW')
            elif name in BASELINE and link.sha(current)==BASELINE[name]:
                states.append('OLD');old[name]=current
            else:raise ValueError('GATEWAY_SOURCE_MISMATCH:'+name)
        elif name not in BASELINE:states.append('OLD');old[name]=None
        else:raise ValueError('GATEWAY_SOURCE_MISSING:'+name)
    require(len(set(states))==1,'GATEWAY_MIXED_VERSION_MANUAL_REVIEW')
    return states[0],old

def atomic(path,raw):
    require(not path.is_symlink(),'GATEWAY_FILE_SCOPE')
    fd,tmp=tempfile.mkstemp(prefix=path.name+'.',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def caps(client):
    result=client._request('GET','/v1/hf16/text/capabilities',timeout=5)
    require(isinstance(result,dict),'GATEWAY_CAPABILITY_INVALID')
    return result

def enhanced(c):
    return (c.get('protocol')=='HF16_TEXT_V1' and c.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1'
            and c.get('conversation_protocol')==VERSION and c.get('conversation_exact_questions_v2') is True
            and c.get('conversation_review_receipt_v1') is True and c.get('conversation_max_turns')==3)

def wait_caps(client,manager,*,clock=time.monotonic,sleep=time.sleep,expect_new=True):
    deadline=clock()+30
    while clock()<deadline:
        try:
            if manager.managed_pid():
                observed=caps(client)
                if observed.get('protocol')=='HF16_TEXT_V1' and observed.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1' and enhanced(observed)==expect_new:return
        except Exception:pass
        sleep(.5)
    raise ValueError('GATEWAY_START_OR_CAPABILITY_FAILED')

def apply(manager,client,files,backup):
    directory=manager.directory
    state,old=preflight(directory,files)
    if state=='NEW':
        require(manager.managed_pid() and enhanced(caps(client)),'GATEWAY_NEW_SOURCE_NOT_RUNNING')
        return 'ALREADY_APPLIED'
    require(manager.managed_pid() is not None,'GATEWAY_MANAGED_OWNERSHIP_REQUIRED')
    require(not enhanced(caps(client)),'GATEWAY_RUNNING_SOURCE_CONFLICT')
    backup.mkdir(parents=True,exist_ok=False)
    manifest={'schema':'CP07_MEGA01_BACKUP_V1','gateway_commit':GATEWAY_COMMIT,
              'files':{k:{'before_sha256':None if v is None else link.sha(v),'after_sha256':link.sha(files[k])} for k,v in old.items()}}
    for name,raw in old.items():
        if raw is not None:atomic(backup/name,raw)
    link.save(backup/'manifest.json',manifest)
    # The existing manager enforces authenticated drain and refuses busy jobs.
    # A failed stop does not grant permission to mutate source or kill a PID.
    manager.stop()
    require(not manager.port_busy(),'GATEWAY_STILL_RUNNING')
    mutated=[]
    try:
        state,again=preflight(directory,files)
        require(state=='OLD' and again==old,'GATEWAY_SOURCE_CHANGED_DURING_DRAIN')
        for name,raw in files.items():
            mutated.append(name);atomic(directory/name,raw)
        manager.start();wait_caps(client,manager)
        require(preflight(directory,files)[0]=='NEW','GATEWAY_APPLIED_HASH_MISMATCH')
        return 'APPLIED'
    except Exception:
        # Roll back only after ownership-safe stop; never overwrite active code.
        try:
            if manager.port_busy():
                require(manager.managed_pid() is not None,'GATEWAY_ROLLBACK_OWNERSHIP_REQUIRED')
                manager.stop()
            require(not manager.port_busy(),'GATEWAY_ROLLBACK_BUSY')
            for name in mutated:
                if old[name] is None:(directory/name).unlink(missing_ok=True)
                else:atomic(directory/name,old[name])
            require(preflight(directory,files)[0]=='OLD','GATEWAY_ROLLBACK_HASH_MISMATCH')
            manager.start();wait_caps(client,manager,expect_new=False)
        except Exception:
            raise ValueError('GATEWAY_APPLY_FAILED_MANUAL_RECOVERY_REQUIRED') from None
        raise ValueError('GATEWAY_APPLY_FAILED_ROLLED_BACK') from None

def probe_request(nonce):
    marker='HF16_NATIVE_'+digest({'probe':nonce})[:32]
    filename='mega01_probe_'+digest(nonce)[:16]+'.json'
    policy={'protocol':VERSION,'question_mode':EXACT_MODE,'max_turns':3,'facts':{'language':'Vietnamese'}}
    prompt=('Benign text-only integration test. First reply with only the standalone question: Which language? '
            'After the answer, attach an actual downloadable JSON file named '+filename+
            ' containing exactly one object with key language and the language value supplied in the reply. '
            'No approval, media, or external action. Request reference: '+marker)
    ph=link.sha(prompt.encode())
    return {'id':digest({'probe':nonce,'prompt_sha256':ph}),'prompt':prompt,'prompt_sha256':ph,'account_id':None,
            'output_contract':{'protocol':'HF16_NATIVE_ARTIFACT_V1','format':'JSON_OBJECT','filename':filename,'marker':marker},
            'conversation_policy':policy}

def classify_probe(req,r):
    verify_identity(req,r)
    turns=turn_summary(req,r)
    if r.get('state')!='COMPLETED' or r.get('cleanup_pending'):return 'UNVERIFIED_TERMINAL'
    if r.get('response_source')=='CHAT_REVIEW':
        verify_review(req,r);return 'REVIEW_REQUIRED'
    from .hf16_ai_router import MuseRefused
    try:_,obj=verify_result(req,r)
    except MuseRefused:return 'PROVIDER_REFUSED'
    if obj!={'language':'Vietnamese'}:return 'RESULT_CONTENT_MISMATCH'
    if len(turns)!=1 or turns[0]['fields']!=['language']:return 'ARTIFACT_RECEIVED_FOLLOWUP_NOT_VERIFIED'
    return 'SAME_THREAD_FOLLOWUP_ARTIFACT_PASS'

def live_probe(client,folder,*,resume=False,clock=time.monotonic,sleep=time.sleep):
    require(enhanced(caps(client)),'GATEWAY_MEGA_CAPABILITY_REQUIRED')
    folder.mkdir(parents=True,exist_ok=True)
    claim=folder/'probe_claim.json'
    with FileLock(str(folder/'probe.lock'),timeout=0):
        if claim.exists():
            require(resume,'PROBE_ALREADY_CLAIMED_USE_RESUME_GET_ONLY')
            saved=link.load(claim);req=saved['request']
            require(saved.get('sha256')==digest(req),'PROBE_CLAIM_HASH')
        else:
            require(not resume,'PROBE_CLAIM_MISSING')
            req=probe_request(uuid.uuid4().hex)
            link.save(claim,{'request':req,'sha256':digest(req)})
            client._request('POST','/v1/hf16/text/jobs',json=req,timeout=30)
        deadline=clock()+1600;state='POLL_TIMEOUT_NO_RESEND'
        while clock()<deadline:
            r=client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
            verify_identity(req,r)
            if r.get('state') in ('FAILED','UNKNOWN'):
                state='UNVERIFIED_TERMINAL_NO_RESEND';break
            if r.get('state')=='COMPLETED' and not r.get('cleanup_pending'):
                state=classify_probe(req,r);break
            sleep(3)
        report={'schema':'CP07_MEGA01_LIVE_PROBE_V1','job_id':req['id'],'state':state,
                'logical_jobs_claimed':1,'production_project_used':False,'auto_retry':False}
        link.save(folder/'probe_report.json',report)
        return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--gateway-home',required=True,type=Path)
    p.add_argument('--repo',required=True,type=Path)
    p.add_argument('--report-root',required=True,type=Path)
    p.add_argument('--apply',action='store_true')
    p.add_argument('--live',action='store_true')
    p.add_argument('--resume-probe',action='store_true')
    a=p.parse_args(argv)
    manager=GatewayManager(a.gateway_home)
    report=a.report_root.resolve();report.mkdir(parents=True,exist_ok=True)
    try:
        files=load_release(a.repo)
        state,_=preflight(manager.directory,files)
        print('MEGA01_SOURCE_PREFLIGHT_PASS',state,flush=True)
        if not (a.apply or a.live or a.resume_probe):return 0
        client=MuseClient(manager.secret(),LOCAL_URL,timeout=10,admin_key=manager.secret())
        try:
            with FileLock(str(manager.data_home/'gateway'/'mega01_release.lock'),timeout=0):
                if a.apply:
                    backup=report/('backup_'+uuid.uuid4().hex)
                    print('MEGA01_GATEWAY',apply(manager,client,files,backup),flush=True)
                if a.live or a.resume_probe:
                    require(preflight(manager.directory,files)[0]=='NEW' and manager.managed_pid(),'GATEWAY_RELEASE_NOT_RUNNING')
                    result=live_probe(client,report/'live_probe',resume=a.resume_probe)
                    print(json.dumps(result,ensure_ascii=True),flush=True)
                    return 0 if result['state']=='SAME_THREAD_FOLLOWUP_ARTIFACT_PASS' else 3
        finally:client.session.close()
        return 0
    except (Exception,KeyboardInterrupt) as ex:
        # No raw response, paths from exception text, keys or cookies.
        msg=str(ex) if isinstance(ex,ValueError) and str(ex).startswith(('GATEWAY_','PROBE_')) else type(ex).__name__
        print('MEGA01_STOPPED',msg,file=sys.stderr,flush=True);return 2

if __name__=='__main__':raise SystemExit(main())
