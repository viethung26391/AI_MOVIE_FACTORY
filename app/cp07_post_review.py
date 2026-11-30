"""P4C3B: explicit picture/final review pilot with Muse evidence and text advice.

Never returns a replacement EDL. Does not invoke the old GPT-driven auto edit,
mutate source media, approve a film, or assert full Studio cutover.
"""
from contextlib import contextmanager
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .media import file_sha256,probe_media
from .cp07_unified_router import RouteError,digest
from .cp07_postproduction_bridge import PostEndpoint
from .cp07_screenplay_collaboration import dispatch_stage

KINDS=('PICTURE_REVIEW','FINAL_REVIEW')
STATES=('PASS','REPAIR','UNCERTAIN')


def validate_issues(rows,duration):
    if not isinstance(rows,list) or len(rows)>200:
        raise RouteError('POST_REVIEW_ISSUES_INVALID')
    for x in rows:
        if (not isinstance(x,dict) or type(x.get('start_ms')) is not int or
            type(x.get('end_ms')) is not int or not 0<=x['start_ms']<x['end_ms']<=duration or
            not isinstance(x.get('observation'),str) or not x['observation'].strip()):
            raise RouteError('POST_REVIEW_ISSUE_INVALID')
    return rows


def verify_muse(value,sha,duration):
    if (not isinstance(value,dict) or value.get('sha256')!=sha or
        value.get('status') not in STATES or set(value)-{'sha256','status','issues'}):
        raise RouteError('POST_MUSE_REVIEW_INVALID')
    validate_issues(value.get('issues'),duration)
    return value


def verify_advice(value,duration):
    # Only the advisory schema is accepted. No EDL, prompt rewrite or approval.
    if (not isinstance(value,dict) or set(value)-{'decision','reason','notes','_usage'} or
        value.get('decision') not in STATES or not isinstance(value.get('reason'),str) or
        not value['reason'].strip()):
        raise RouteError('POST_TEXT_ADVISORY_INVALID_NO_EDL')
    validate_issues(value.get('notes'),duration)
    return value


@contextmanager
def review_scope(muse,client,path,context,folder,kind):
    root=Path(folder).resolve()
    root.mkdir(parents=True,exist_ok=True)
    marker=root/'cp07_review_owner.json'
    with FileLock(str(root/'cp07_review.lock'),timeout=0):
        if not isinstance(client,PostEndpoint):
            if marker.exists():raise RouteError('POST_REVIEW_UNIFIED_OWNER_NO_LEGACY_SEND')
            yield None
            return
        if kind not in KINDS or not isinstance(context,dict):
            raise RouteError('POST_REVIEW_TASK_INVALID')
        source=Path(path).resolve()
        if source.suffix.lower()!='.mp4':
            raise RouteError('POST_REVIEW_MP4_REQUIRED')
        sha=file_sha256(source)
        if root!=client.home/'hf16'/client.pid/'post_review_pilot'/kind/sha:
            raise RouteError('POST_REVIEW_PILOT_SCOPE_REQUIRED')
        duration=round(probe_media(source)['duration_seconds']*1000)
        if duration<=0:raise RouteError('POST_REVIEW_DURATION_INVALID')
        identity=digest({'project_id':client.pid,'kind':kind,'picture_sha256':sha,
                         'duration_ms':duration,'context':context})
        base_id='POSTQC_'+identity
        binding={'schema':'CP07_POST_REVIEW_OWNER_V1','identity':identity,'policy':client.policy}
        if marker.exists():
            if link.load(marker)!=binding:raise RouteError('POST_REVIEW_OWNER_CHANGED_NO_RESEND')
        else:
            if any(p.name!='cp07_review.lock' for p in root.iterdir()) or any(client.core.root.glob(base_id+'_*.json')):
                raise RouteError('POST_REVIEW_EXISTING_ARTIFACTS_RECONCILE')
            link.save(marker,binding)

        def perform():
            from .hf15_auto import canonical,parse_json
            receipt=root/'cp07_muse_review.json'
            if receipt.exists():
                prior=link.load(receipt)
                if (prior.get('identity')!=identity or prior.get('state')!='COMPLETED' or
                    digest(prior.get('result'))!=prior.get('result_sha256')):
                    raise RouteError('POST_MUSE_REVIEW_UNRESOLVED_NO_RESEND')
                observed=verify_muse(prior['result'],sha,duration)
            else:
                # No billable operation before the durable claim.
                muse.check()
                prompt=('Inspect the actual attached MP4. Assess narrative, continuity, cuts, voice audibility, lip-sync and music balance. '
                        'Return exactly JSON {sha256, status: PASS or REPAIR or UNCERTAIN, issues: [{start_ms,end_ms,observation}]}. '
                        'Timecodes are local milliseconds. Mark inspection limits and uncertainty. No replacement EDL or approval.\n'+
                        canonical({'attachment_sha256':sha,'duration_ms':duration,'review_kind':kind}))
                link.save(receipt,{'identity':identity,'provider':'MUSE','state':'SEND_CLAIMED'})
                text,_=muse.run(str(source),prompt,'ANALYSIS',root)
                observed=verify_muse(parse_json(text),sha,duration)
                if file_sha256(source)!=sha:raise RouteError('POST_REVIEW_SOURCE_CHANGED')
                link.save(receipt,{'identity':identity,'provider':'MUSE','state':'COMPLETED',
                                  'result':observed,'result_sha256':digest(observed)})
            # Conditional second review. PASS does not incur another AI call.
            clean_pass=observed['status']=='PASS' and not observed['issues']
            if clean_pass:
                advice={'decision':'PASS','reason':'Muse review PASS; conditional second review skipped.',
                        'notes':[],'provider':None,'second_check':'SKIPPED_PASS'}
            else:
                evidence={'muse_report':observed,'picture_sha256':sha,'duration_ms':duration,'context':context}
                value,provider=dispatch_stage(client,root,base_id,'ADVISORY',kind,evidence,
                    'Review supplied text evidence only. Do not claim direct media inspection. '
                    'Return exactly JSON {decision: PASS or REPAIR or UNCERTAIN, reason: string, notes: [{start_ms,end_ms,observation}]}. '
                    'Do not propose replacement EDL, new shot prompt, approval, or override unresolved media uncertainty.')
                value=verify_advice(value,duration)
                advice=dict(value,provider=provider,second_check='ADVISORY_COMPLETED')
                # Text-only advice cannot certify an uncertain/failed media observation.
                if advice['decision']=='PASS':advice['decision']='UNCERTAIN' if observed['status']=='PASS' else observed['status']
            if file_sha256(source)!=sha:raise RouteError('POST_REVIEW_SOURCE_CHANGED')
            report={'schema':'CP07_POST_REVIEW_V1','picture_sha256':sha,'duration_ms':duration,
                    'muse':observed,'advisory':advice,'approval':'NOT_GRANTED',
                    'editorial_authority':'MUSE_SCRIPT_FIRST_ONLY',
                    'status':'REVIEW_PASS' if clean_pass else 'PASS_WITH_NOTE',
                    'notes':observed['issues']+advice['notes']}
            link.save(root/'review.json',report)
            return observed,advice
        yield perform
