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

def probe_request():
    facts=facts_from({'language':'Vietnamese','target_sec':30},
                     {'smart_duration_policy':policy(30,'FLEXIBLE',min_seconds=25,max_seconds=40)},enhanced=True)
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

def live_probe(client,folder,*,allow_new=False,allow_pre_send_recovery=False,
               clock=time.monotonic,sleep=time.sleep):
    folder=Path(folder).absolute()
    need(folder.resolve()==folder,'SR02_REPORT_SCOPE')
    folder.mkdir(parents=True,exist_ok=True)
    with FileLock(str(folder/'probe.lock'),timeout=0):
        claim=folder/'probe_claim.json'
        req=probe_request()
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

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-root',required=True,type=Path)
    p.add_argument('--report-root',required=True,type=Path)
    p.add_argument('--allow-authorized-text-probe',action='store_true')
    a=p.parse_args()
    try:
        from .d_storage import read_policy,active_roots,configure_d_storage
        from .workspace_paths import read_layout,same_path
        from .cp07_sr01_release import current,CANDIDATE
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
            need(current(manager.directory)[0]=='CANDIDATE' and manager.managed_pid() is not None,'SR02_SR01_GATEWAY_REQUIRED')
            secret=manager.secret();client=MuseClient(secret,LOCAL_URL,timeout=10,admin_key=secret)
            try:
                fresh_caps(client)
                print('SR02 EXISTING SR01 GATEWAY VERIFIED / NO RESTART',flush=True)
                if not a.allow_authorized_text_probe and not (report/'live_probe'/'probe_claim.json').is_file():
                    print('SR02 LIVE NOT AUTHORIZED',flush=True)
                    return 3
                result=live_probe(client,report/'live_probe',allow_new=a.allow_authorized_text_probe,
                                  allow_pre_send_recovery=a.allow_authorized_text_probe)
                print('SR02 ACCEPTANCE',json.dumps(result,ensure_ascii=True),flush=True)
                return 0 if result['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS' else 3
            finally:client.session.close()
    except (Exception,KeyboardInterrupt) as ex:
        s=str(ex)
        print('SR02 STOPPED',s if isinstance(ex,RouteError) and s.startswith(('SR02_','CONVERSATION_','NATIVE_')) and len(s)<120 and s.replace('_','').isalnum() else type(ex).__name__,flush=True)
        return 2

if __name__=='__main__':raise SystemExit(main())
