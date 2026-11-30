"""P4C3C: advisory review of existing CP06 final-film evidence.

No media request, EDL change, approval or new renderer here. Explicit opt-in
endpoint at the actual CP06 auto_edit/Engine boundary; not Studio activation.
"""
from fractions import Fraction
from pathlib import Path
from filelock import FileLock, Timeout
from . import gpt_gateway_link as link
from .media import file_sha256
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_postproduction_bridge import PostEndpoint
from .cp07_post_review import validate_issues,verify_advice
from .cp07_screenplay_collaboration import dispatch_stage


def check_endpoint(client,home,pid):
    if not isinstance(client,PostEndpoint) or client.home!=Path(home).resolve() or client.pid!=pid:
        raise RouteError('CP07_POST_ENDPOINT_SCOPE_MISMATCH')


def frame_ranges(rec,inv):
    """Map output positions using cumulative frames, not planned milliseconds."""
    q=rec['frame_qc'];rate=Fraction(q['fps'])
    if not 0<rate<=120 or type(q['actual_frames']) is not int or q['actual_frames']<=0 or q['expected_frames']!=q['actual_frames']:
        raise RouteError('CP07_FRAME_QC_INVALID')
    by={s['shot_id']:s for s in inv['shots']}
    clips=q['clips'];plan=rec['plan']['clips']
    if not isinstance(clips,list) or not clips or len(clips)!=len(plan):
        raise RouteError('CP07_FRAME_CLIPS_INVALID')
    result=[];offset=0
    ms=lambda f:round(Fraction(f)*1000/rate)
    for f,p in zip(clips,plan):
        sid=f['shot_id'];s=by[sid];a=f['start_frame'];b=f['end_frame_exclusive'];n=f['source_frames']
        if (f['sha256']!=s['sha256'] or p['sha256']!=s['sha256'] or p['shot_id']!=sid or
            any(type(v) is not int for v in (a,b,n)) or not 0<=a<b<=n or
            p['in_ms']!=ms(a) or p['out_ms']!=min(s['duration_ms'],ms(b))):
            raise RouteError('CP07_FRAME_CLIP_IDENTITY')
        result.append({'shot_id':sid,'source_sha256':s['sha256'],'film_start_ms':ms(offset),
                       'film_end_ms':ms(offset+b-a),'source_start_ms':ms(a),'source_end_ms':ms(b)})
        offset+=b-a
    if offset!=q['actual_frames'] or abs(ms(offset)-rec['duration_ms'])>100:
        raise RouteError('CP07_FRAME_TOTAL_MISMATCH')
    return result


def map_notes(issues,ranges,duration,origin):
    validate_issues(issues,duration)
    out=[]
    for issue in issues:
        start=issue['start_ms'];end=issue['end_ms'];cursor=start
        for row in ranges:
            a=max(start,row['film_start_ms']);b=min(end,row['film_end_ms'])
            if a>=b:continue
            if cursor<a:
                out.append({'shot_id':None,'film_start_ms':cursor,'film_end_ms':a,
                            'origin':origin,'observation':issue['observation'],'mapping':'UNMAPPED'})
            out.append({'shot_id':row['shot_id'],'source_sha256':row['source_sha256'],
                        'film_start_ms':a,'film_end_ms':b,
                        'source_start_ms':min(row['source_end_ms'],row['source_start_ms']+a-row['film_start_ms']),
                        'source_end_ms':min(row['source_end_ms'],row['source_start_ms']+b-row['film_start_ms']),
                        'origin':origin,'observation':issue['observation'],'mapping':'FRAME_DERIVED_MS'})
            cursor=b
        if cursor<end:
            out.append({'shot_id':None,'film_start_ms':cursor,'film_end_ms':end,
                        'origin':origin,'observation':issue['observation'],'mapping':'UNMAPPED'})
    return out


def review_existing(client,rec,muse_report,inv,notify=lambda _:None,*,stop=None):
    check_endpoint(client,client.home,inv['project_id'])
    sha=rec['sha256'];duration=rec['duration_ms'];ep=require_id(inv['episode'])
    if (rec['project_id']!=inv['project_id'] or rec['episode']!=ep or rec['revision']!=inv['revision']
        or not link.SHA.fullmatch(sha) or file_sha256(rec['picture'])!=sha):
        raise RouteError('CP07_POST_RENDER_IDENTITY')
    if muse_report.get('sha256')!=sha or muse_report.get('status') not in ('PASS','REPAIR','UNCERTAIN'):
        raise RouteError('CP07_POST_EVIDENCE_IDENTITY')
    ranges=frame_ranges(rec,inv)
    issues=muse_report['issues'];notes=map_notes(issues,ranges,duration,'MUSE')
    origin=muse_report.get('origin','MUSE_FINAL_REVIEW')
    root=client.home/'hf16'/client.pid/'cp06_post_review'/ep/sha
    root.mkdir(parents=True,exist_ok=True)
    identity=digest({'project_id':client.pid,'episode':ep,'picture_sha256':sha})
    binding={'schema':'CP07_CP06_POST_OWNER_V1','identity':identity,'policy':client.policy,
             'evidence_sha256':digest(muse_report),'frame_ranges_sha256':digest(ranges)}
    marker=root/'owner.json';base_id='CP06QC_'+identity
    result={'schema':'CP07_CP06_POST_REVIEW_V1','picture_sha256':sha,'duration_ms':duration,
            'muse_status':muse_report['status'],'muse_origin':origin,'notes':notes,
            'editorial_authority':'MUSE_SCRIPT_FIRST_ONLY','approval':'NOT_GRANTED',
            'status':'REVIEW_PASS' if muse_report['status']=='PASS' and not notes else 'PASS_WITH_NOTE',
            'second_check':'SKIPPED_PASS' if muse_report['status']=='PASS' and not notes else 'NOT_COMPLETED'}
    if stop is not None and stop.is_set():raise RouteError('SAFE_STOP')
    try:
        with FileLock(str(root/'review.lock'),timeout=0):
            if marker.exists():
                if link.load(marker)!=binding:raise RouteError('CP06_POST_EVIDENCE_OR_POLICY_CHANGED_NO_RESEND')
            else:
                if any(p.name!='review.lock' for p in root.iterdir()) or any(client.core.root.glob(base_id+'_*.json')):
                    raise RouteError('CP06_POST_EXISTING_ARTIFACTS_RECONCILE')
                link.save(marker,binding)
            if muse_report['status']!='PASS' or issues:
                if origin=='LOCAL_QC_NOT_COMPLETED' or not issues:
                    result['second_check']='SKIPPED_NO_OBSERVED_ISSUES'
                else:
                    notify('Unified AI · phản biện NOTE hậu kỳ CP06')
                    context={'picture_sha256':sha,'duration_ms':duration,'muse_status':muse_report['status'],
                             'muse_origin':origin,'observations':issues,'render_ranges':ranges}
                    advice,provider=dispatch_stage(client,root,base_id,'ADVISORY','FINAL_REVIEW',context,
                        'Review only supplied textual observations. No direct media inspection or creative cut decision. '
                        'Return JSON {decision: PASS|REPAIR|UNCERTAIN, reason: string, notes: [{start_ms,end_ms,observation}]}. '
                        'All timecodes are rendered-film milliseconds. No EDL or approval; do not claim unresolved issues are verified.')
                    advice=verify_advice(advice,duration)
                    # Text advice cannot clear actual unresolved media observations.
                    result['advisory']=dict(advice,provider=provider)
                    if advice['decision']=='PASS':result['advisory']['decision']='UNCERTAIN' if muse_report['status']=='PASS' else muse_report['status']
                    result['second_check']='ADVISORY_COMPLETED'
                    result['notes']+=map_notes(advice['notes'],ranges,duration,provider)
            if stop is not None and stop.is_set():raise RouteError('SAFE_STOP')
            if file_sha256(rec['picture'])!=sha:raise RouteError('CP07_POST_RENDER_CHANGED')
            link.save(root/'review.json',result)
    except (ValueError,OSError,RuntimeError,TimeoutError,Timeout) as exc:
        if (stop is not None and stop.is_set()) or file_sha256(rec['picture'])!=sha:raise
        # No fresh retry or replacement EDL. Keep the valid rendered artifact.
        result.update(status='PASS_WITH_NOTE',second_check='ADVISORY_UNAVAILABLE',
                      advisory_error=type(exc).__name__)
    return result
