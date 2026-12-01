"""SR02 isolated live acceptance of the installed managed factual conversation.
Reuses the existing local Gateway and Native receipt protocol. No receiver
installation, production mutation, new connector, quota bypass or paid API.
One explicitly authorized logical text job; GET-only recovery after uncertainty.
"""
import argparse,json,sys,time
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest
from .cp07_conversation_integration import (VERSION,EXACT_MODE,facts_from,
    supports_exact_conversation,turn_summary)
from .cp07_native_output import (verify_identity,verify_result,verify_review,
    safe_retry_allowed,retry_claim)
from .cp07_smart_duration import policy
from .hf16_ai_router import MuseRefused

SCHEMA='SR02_CONVERSATION_ACCEPTANCE_V1'
FIELDS=['duration_policy','language']
QUESTION={'schema':'CP07_CONVERSATION_QUESTION_V1','kind':'CLARIFICATION',
          'question_id':'SR02_FACTS','fields':FIELDS,
          'question':'What are the existing language and duration policy?'}

def need(ok,code):
    if not ok:raise RouteError(code)

def probe_request(generation='ORIGINAL'):
    # The corrective test is a different, explicitly authorized benign
    # question. Never reuse or overwrite the historical UNKNOWN claim.
    options={'ORIGINAL':('Vietnamese',30,25,40),'BOUNDARY_FIX':('English',35,30,45),
             'READINESS_RECHECK':('Vietnamese',40,35,50)}
    need(generation in options,'SR02_PROBE_GENERATION')
    language,target,lo,hi=options[generation]
    facts=facts_from({'language':language,'target_sec':target},
                     {'smart_duration_policy':policy(target,'FLEXIBLE',min_seconds=lo,max_seconds=hi)},enhanced=True)
    need(set(facts)==set(FIELDS),'SR02_FACT_POLICY')
    conv={'protocol':VERSION,'question_mode':EXACT_MODE,'max_turns':3,'facts':facts}
    identity=digest({'schema':SCHEMA,'policy':conv,'question':QUESTION})
    contract={'protocol':'HF16_NATIVE_ARTIFACT_V1','format':'JSON_OBJECT',
              'filename':'sr02_'+identity[:16]+'.json','marker':'HF16_NATIVE_'+identity[:32]}
    prompt=('Benign isolated factual clarification test. First reply with only the following exact JSON question, no prose: '
            +json.dumps(QUESTION,sort_keys=True,ensure_ascii=False,separators=(',',':'))
            +'\nAfter receiving the requested existing facts, return exactly one JSON object with keys language and duration_policy, '
             'copying the exact supplied values without paraphrase. Deliver directly as JSON in chat or attach the originally requested '
             'JSON file named '+contract['filename']+'. Do not generate media, request approval, change facts or take external action. '
             'Request reference: '+contract['marker'])
    ph=link.sha(prompt.encode())
    return {'id':digest({'schema':SCHEMA,'identity':identity,'prompt_sha256':ph}),
            'prompt':prompt,'prompt_sha256':ph,'account_id':None,
            'output_contract':contract,'conversation_policy':conv}

def classify(req,r):
    verify_identity(req,r)
    turns=turn_summary(req,r)
    need(r.get('state')=='COMPLETED' and r.get('cleanup_pending') is False,'SR02_NOT_COMPLETE')
    if r.get('response_source')=='CHAT_REVIEW':
        verify_review(req,r)
        return {'state':'REVIEW_REQUIRED_NO_RESEND','followup_claims':len(turns)}
    try:raw,obj=verify_result(req,r)
    except MuseRefused:return {'state':'PROVIDER_REFUSED_NO_RESEND','followup_claims':len(turns)}
    if obj!=req['conversation_policy']['facts']:
        return {'state':'RESULT_FACT_MISMATCH_NO_RESEND','followup_claims':len(turns)}
    # Exact structured question or a valid equivalent structured question
    # must have requested both fields. The reply bytes are verified by
    # turn_summary's EXACT_V2 gate. No PASS from just a correct final echo.
    if len(turns)!=1 or turns[0]['fields']!=FIELDS:
        return {'state':'FOLLOWUP_NOT_VERIFIED_NO_RESEND','followup_claims':len(turns)}
    return {'state':'SAME_THREAD_FACTS_AND_RESULT_PASS','followup_claims':1,
            'artifact_sha256':link.sha(raw),'reply_sha256':turns[0]['reply_sha256'],
            'response_source':r['response_source']}

def fresh_caps(client):
    c=client._request('GET','/v1/hf16/text/capabilities',timeout=10)
    need(supports_exact_conversation(c)
         and c.get('protocol')=='HF16_TEXT_V1'
         and c.get('native_artifact_protocol')=='HF16_NATIVE_ARTIFACT_V1'
         and 'JSON_OBJECT' in c.get('native_artifact_formats',[])
         and c.get('inline_json_receipt_v1') is True,'SR02_GATEWAY_CAPABILITY_REQUIRED')
    return c

def terminal_diagnostic(req,r):
    """Bounded authenticated receipt summary. Never exports prompt, text or secrets."""
    import re
    verify_identity(req,r)
    def safe(v):
        return v if isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,120}',v) else None
    out={k:safe(r.get(k)) for k in ('id','state','stage','error','native_error','account_id','response_source','review_reason')}
    for k in ('send_boundary','safe_retry','cleanup_pending'):
        out[k]=r.get(k) if type(r.get(k)) is bool else None
    out['attempt']=r.get('attempt') if type(r.get('attempt')) is int and 1<=r['attempt']<=3 else None
    out['result_present']=bool(r.get('native_artifact'))
    out['review_present']=bool(r.get('native_review'))
    turns=r.get('conversation_turns',[])
    out['followup_claims']=len(turns) if isinstance(turns,list) and len(turns)<=2 else None
    d=r.get('error_detail')
    if not isinstance(d,dict):d={}
    out['error_detail']={k:safe(d.get(k)) for k in ('type','stage','file')}
    for k in ('winerror','errno'):
        out['error_detail'][k]=d.get(k) if type(d.get(k)) is int else None
    frames=d.get('frames')
    if not isinstance(frames,list):frames=[]
    out['frames']=[{'module':safe(x.get('module')),'function':safe(x.get('function')),
                    'line':x.get('line') if type(x.get('line')) is int else None}
                   for x in frames[-8:] if isinstance(x,dict)]
    return out


def live_probe(client,folder,*,allow_new=False,allow_pre_send_recovery=False,generation='ORIGINAL',
               clock=time.monotonic,sleep=time.sleep):
    folder=Path(folder).absolute()
    need(folder.resolve()==folder,'SR02_REPORT_SCOPE')
    folder.mkdir(parents=True,exist_ok=True)
    with FileLock(str(folder/'probe.lock'),timeout=0):
        claim=folder/'probe_claim.json'
        req=probe_request(generation)
        if claim.exists():
            need(claim.resolve()==claim.absolute() and link.load(claim)=={'schema':SCHEMA,'request':req,'sha256':digest(req)},'SR02_CLAIM_MISMATCH')
        else:
            need(allow_new,'SR02_AUTHORIZATION_REQUIRED')
            c=fresh_caps(client)
            need(len(req['prompt'].encode())<=c['max_prompt_bytes'],'SR02_PROMPT_LIMIT')
            from .cp07_scene_pool import observe
            view=observe(client.accounts(),client.pool_health())
            need(view is not None and view['free']['text']>0,'SR02_NO_OBSERVED_READY_MUSE')
            link.save(claim,{'schema':SCHEMA,'request':req,'sha256':digest(req)})
            client._request('POST','/v1/hf16/text/jobs',json=req,timeout=30)
        fresh_caps(client)
        path='/v1/hf16/text/jobs/'+req['id']
        deadline=clock()+1850
        history=folder/'verified_turns.json'
        result={'state':'POLL_TIMEOUT_NO_RESEND'}
        while clock()<deadline:
            r=client._request('GET',path,timeout=15)
            verify_identity(req,r)
            if r.get('state') in ('COMPLETED','FAILED','UNKNOWN'):
                # Keep the cause even if later semantic verification raises.
                link.save(folder/'terminal_diagnostic.json',terminal_diagnostic(req,r))
                print('SR02 TERMINAL DIAGNOSTIC',json.dumps(terminal_diagnostic(req,r),ensure_ascii=True),flush=True)
            turns=turn_summary(req,r)
            if history.exists():
                prior=link.load(history)
                need(isinstance(prior,list) and prior==turns[:len(prior)],'SR02_TURN_HISTORY_CHANGED_NO_RESEND')
            link.save(history,turns)
            if r.get('state')=='COMPLETED' and r.get('cleanup_pending') is False:
                result=classify(req,r)
                if result['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS':
                    # Read back exactly once, independently verify final receipt
                    # and compare exact bytes before declaring acceptance.
                    again=client._request('GET',path,timeout=15)
                    need(classify(req,again)==result and turn_summary(req,again)==turns,'SR02_GET_ONLY_REUSE_MISMATCH')
                    raw,_=verify_result(req,again)
                    from .cp07_native_output import exact_file
                    exact_file(folder/'verified_result.json',raw)
                    result['get_only_reuse']=True
                break
            if r.get('state')=='UNKNOWN':
                result={'state':'UNKNOWN_NO_RESEND','followup_claims':len(turns)}
                break
            if r.get('state')=='FAILED' and r.get('cleanup_pending') is False:
                # Existing Gateway-authorized pre-send recovery only. Never
                # retry a refusal, a quota/limit, a followup or ambiguous send.
                if (allow_pre_send_recovery and not turns and not r.get('output_sha256')
                    and not r.get('native_review') and safe_retry_allowed(req,r,fresh_caps(client))):
                    marker=folder/('retry_attempt_'+str(r['attempt'])+'.claim')
                    if marker.exists() or marker.is_symlink():
                        result={'state':'PRE_SEND_RETRY_ALREADY_CLAIMED_NO_RESEND'}
                        break
                    retry_claim(folder,req,r)
                    ack=client._request('POST',path+'/retry',json=req,timeout=30)
                    verify_identity(req,ack)
                    need(type(ack.get('attempt')) is int and ack['attempt']==r['attempt']+1,
                         'SR02_RETRY_ACK_UNCONFIRMED_NO_RESEND')
                    deadline=clock()+1850
                    continue
                result={'state':'FAILED_NO_RESEND','followup_claims':len(turns)}
                break
            need(r.get('state') in ('QUEUED','RUNNING','FAILED','COMPLETED'),'SR02_STATE_INVALID')
            sleep(3)
        report=dict(result,schema=SCHEMA,job_id=req['id'],logical_job_claims=1,
                    pre_send_retry_claims=len(list(folder.glob('retry_attempt_*.claim'))),
                    production_project_used=False,negative_cases='OFFLINE_ONLY')
        link.save(folder/'acceptance.json',report)
        return report

class BoundaryRelease:
    from STAGE_MUSE_RECEIVER_SR02 import BASE,CANDIDATE,patch
    patch=staticmethod(patch)
    SCHEMA='SR02_BOUNDARY_RELEASE_V1'

    @staticmethod
    def verify_new(client):
        need(fresh_caps(client).get('native_pre_send_boundary_v1') is True,'SR02_BOUNDARY_CAPABILITY_REQUIRED')


def boundary_fixtures(report,files):
    import subprocess,uuid
    from . import cp07_mega01_release as gate
    from STAGE_MUSE_RECEIVER_SR02 import CANDIDATE,sha
    need({k:sha(v) for k,v in files.items()}==CANDIDATE,'SR02_FIXTURE_SOURCE_HASH')
    folder=report/('receiver_fixture_'+uuid.uuid4().hex)
    folder.mkdir()
    for name,raw in files.items():gate.atomic(folder/name,raw)
    command=[sys.executable,'-B',str(Path(__file__).resolve().parents[1]/'TEST_SR02_RECEIVER.py'),str(folder)]
    p=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
    (folder/'fixture.log').write_text(p.stdout+p.stderr,encoding='utf-8')
    need(p.returncode==0 and 'Ran 13 tests' in p.stdout+p.stderr,'SR02_RECEIVER_FIXTURE_FAILED')
    print('SR02 EXACT RECEIVER FIXTURE 13/13 PASS',flush=True)


def original_unknown(client,report):
    """Inspect the exact legacy failure. No retry, no state rewrite."""
    req=probe_request()
    claim=report/'live_probe'/'probe_claim.json'
    need(claim.is_file() and claim.resolve()==claim.absolute()
         and link.load(claim)=={'schema':SCHEMA,'request':req,'sha256':digest(req)},'SR02_ORIGINAL_CLAIM')
    r=client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
    verify_identity(req,r)
    detail=r.get('error_detail') or {}
    frames=detail.get('frames',[])
    need(r.get('state')=='UNKNOWN' and r.get('error')=='MuseGenerationError'
         and r.get('send_boundary') is True and r.get('safe_retry') is False
         and r.get('cleanup_pending') is False and not r.get('conversation_turns')
         and not any(r.get(k) for k in ('text','native_artifact','native_review','response_source','output_sha256'))
         and isinstance(frames,list) and any(isinstance(f,dict) and f.get('module')=='engine.py'
                      and f.get('function')=='ensure_page' for f in frames),
         'SR02_ORIGINAL_FAILURE_NOT_EXACT')
    return {'job_id':req['id'],'state':'UNKNOWN','error':'MuseGenerationError',
            'phase':'ensure_page','no_resend':True}


def readiness_recheck(client,report,*,authorized=False):
    """Reconcile old claims, then test the affected pages via existing action.

    New benign conversation probe is gated by both page tests and explicit
    authorization. Never reset or retry either historical job.
    """
    from .cp07_sr02_readiness import readiness
    from .cp07_scene_pool import observe
    BoundaryRelease.verify_new(client)
    fix=report/'boundary_fix'
    out=report/'readiness_recheck'
    out.mkdir(exist_ok=True)
    need(out.resolve()==out.absolute(),'SR02_REPORT_SCOPE')
    history=[]
    for gen,folder in (('ORIGINAL',report/'live_probe'),('BOUNDARY_FIX',fix/'live_probe')):
        req=probe_request(gen)
        p=folder/'probe_claim.json'
        need(p.is_file() and p.resolve()==p.absolute() and
             link.load(p)=={'schema':SCHEMA,'request':req,'sha256':digest(req)},
             'SR02_OLD_CLAIM_MISMATCH')
        r=client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
        history.append(terminal_diagnostic(req,r))
    link.save(out/'historical_diagnostics.json',history)
    print('SR02 PRIOR JOBS GET ONLY',json.dumps(history,ensure_ascii=True),flush=True)
    probe_dir=out/'live_probe'
    if (probe_dir/'probe_claim.json').exists():
        # Re-entry after a send: only reconcile the same job, no page test
        # or extra provider submission.
        return live_probe(client,probe_dir,generation='READINESS_RECHECK')
    need(history[0]['state']=='UNKNOWN' and history[0]['safe_retry'] is False
         and history[1]['state']=='FAILED' and history[1]['send_boundary'] is False
         and history[1]['safe_retry'] is False
         and all(h['cleanup_pending'] is False and h['followup_claims']==0
                 and not h['result_present'] and not h['review_present'] for h in history),
         'SR02_HISTORICAL_STATE_CHANGED_REVIEW_REQUIRED')
    if not authorized:return {'state':'AUTHORIZATION_REQUIRED'}
    # Never run two concurrent maintenance checks or repeat an uncertain
    # account-test transport on invocation re-entry.
    with FileLock(str(out/'readiness.lock'),timeout=0):
        marker=out/'readiness_claim.json'
        need(not marker.exists() and not marker.is_symlink(),
             'SR02_READINESS_ALREADY_CLAIMED_REVIEW_REQUIRED')
        link.save(marker,{'schema':'SR02_READINESS_CLAIM_V1','authorized':True})
        result=readiness(client,observe,authorized=True,
                         save=lambda r:link.save(out/'readiness.json',r))
        link.save(out/'readiness.json',result)
        print('SR02 GATEWAY PAGE READINESS',json.dumps(result,ensure_ascii=True),flush=True)
        if result['state']!='AFFECTED_PAGES_READY':return result
        # No automatic retry/failover of this fresh probe. Both historical
        # failures remain immutable. Existing gateway admission still applies.
        return live_probe(client,probe_dir,allow_new=True,
                          allow_pre_send_recovery=False,generation='READINESS_RECHECK')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',required=True,type=Path)
    p.add_argument('--report-root',required=True,type=Path)
    p.add_argument('--allow-authorized-text-probe',action='store_true')
    p.add_argument('--apply-boundary-fix',action='store_true',help='Install exact SR02 successor; old UNKNOWN is never replayed.')
    p.add_argument('--readiness-recheck',action='store_true',help='Recheck affected pages and one separately authorized fresh text probe; no Gateway installation.')
    a=p.parse_args()
    if a.readiness_recheck and a.apply_boundary_fix:p.error('Select one acceptance path')
    try:
        from .d_storage import read_policy,active_roots,configure_d_storage
        from .workspace_paths import read_layout,same_path
        from .cp07_sr01_release import current,apply
        from .muse2api_manager import GatewayManager,LOCAL_URL
        from .providers import MuseClient
        root=a.source_root.resolve()
        pol=read_policy(root);layout=read_layout(root)
        need(pol is not None and layout is not None and same_path(pol['muse_home'],layout['muse_home']),'SR02_WORKSPACE_POLICY')
        home=active_roots(root)['data']
        report=a.report_root.absolute()
        backup=root.parent/'07. BACKUPS'
        need(report.resolve()==report and report.is_relative_to(backup) and report!=backup,'SR02_REPORT_SCOPE')
        report.mkdir(parents=True,exist_ok=True)
        configure_d_storage(root,pol,install_guard=False)
        manager=GatewayManager(pol['muse_home'])
        with FileLock(str(home/'studio_instance.lock'),timeout=0),FileLock(str(home/'r8_production.lock'),timeout=0),FileLock(str(manager.data_home/'gateway'/'mega01_release.lock'),timeout=0):
            if a.readiness_recheck:
                need(current(manager.directory,spec=BoundaryRelease)[0]=='CANDIDATE' and manager.managed_pid() is not None,'SR02_BOUNDARY_GATEWAY_REQUIRED')
            elif not a.apply_boundary_fix:
                need(current(manager.directory)[0]=='CANDIDATE' and manager.managed_pid() is not None,'SR02_SR01_GATEWAY_REQUIRED')
            secret=manager.secret();client=MuseClient(secret,LOCAL_URL,timeout=10,admin_key=secret)
            try:
                if a.readiness_recheck:
                    result=readiness_recheck(client,report,authorized=a.allow_authorized_text_probe)
                    print('SR02 ACCEPTANCE',json.dumps(result,ensure_ascii=True),flush=True)
                    return 0 if result['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS' else 3
                if a.apply_boundary_fix:
                    fix=report/'boundary_fix'
                    fix.mkdir(exist_ok=True)
                    need(fix.resolve()==fix.absolute(),'SR02_REPORT_SCOPE')
                    deployed=apply(manager,client,fix,lambda files:boundary_fixtures(fix,files),spec=BoundaryRelease)
                    BoundaryRelease.verify_new(client)
                    print('SR02 BOUNDARY FIX DEPLOYMENT',json.dumps(deployed,ensure_ascii=True),flush=True)
                    old=original_unknown(client,report)
                    link.save(fix/'original_observation.json',old)
                    print('SR02 ORIGINAL RETAINED',json.dumps(old,ensure_ascii=True),flush=True)
                    probe_dir=fix/'live_probe'
                    generation='BOUNDARY_FIX'
                else:
                    fresh_caps(client)
                    print('SR02 EXISTING SR01 GATEWAY VERIFIED / NO RESTART',flush=True)
                    probe_dir=report/'live_probe'
                    generation='ORIGINAL'
                if not a.allow_authorized_text_probe and not (probe_dir/'probe_claim.json').is_file():
                    print('SR02 LIVE NOT AUTHORIZED',flush=True)
                    return 3
                result=live_probe(client,probe_dir,allow_new=a.allow_authorized_text_probe,
                                  allow_pre_send_recovery=a.allow_authorized_text_probe,generation=generation)
                print('SR02 ACCEPTANCE',json.dumps(result,ensure_ascii=True),flush=True)
                return 0 if result['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS' else 3
            finally:client.session.close()
    except (Exception,KeyboardInterrupt) as ex:
        s=str(ex)
        print('SR02 STOPPED',s if isinstance(ex,RouteError) and s.startswith(('SR02_','CONVERSATION_','NATIVE_')) and len(s)<120 and s.replace('_','').isalnum() else type(ex).__name__,flush=True)
        return 2

if __name__=='__main__':raise SystemExit(main())
