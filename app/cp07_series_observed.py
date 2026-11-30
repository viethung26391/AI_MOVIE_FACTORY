"""Read-only reuse of existing Muse/CP06 observations; no new approval.
Identity checks are not independent visual inspection, nor provenance signatures.
Historical CP06 drafts require an episode context binding captured during production.
"""
import hashlib
import json
from pathlib import Path
from .cp07_series_evidence import SHA,ID,hash_file

MAX_REPORT=4*1024*1024
MAX_ROWS=200
MAX_TEXT=16000
VISUAL=('PASS','REPAIR','UNCERTAIN')

def valid_sha(s):return isinstance(s,str) and SHA.fullmatch(s) is not None
def text(s):return isinstance(s,str) and 0<len(s.strip()) and len(s)<=MAX_TEXT
def span(x,duration):
    return (isinstance(x,dict) and type(x.get('start_ms')) is int and type(x.get('end_ms')) is int
            and 0<=x['start_ms']<x['end_ms']<=duration and text(x.get('observation')))

def observations(rows,duration,confidence=False):
    if not isinstance(rows,list) or len(rows)>MAX_ROWS:raise ValueError('OBSERVATIONS_SCHEMA')
    result=[]
    for x in rows:
        if not span(x,duration):raise ValueError('OBSERVATION_SPAN')
        r={k:x[k] for k in ('start_ms','end_ms','observation')}
        if confidence:
            if x.get('confidence') not in ('low','medium','high'):raise ValueError('OBSERVATION_CONFIDENCE')
            r['confidence']=x['confidence']
        result.append(r)
    return result

def source_matches(path,sha,*,media_hash_reader=None):
    read_media=hash_file if media_hash_reader is None else media_hash_reader
    return valid_sha(sha) and bool(path) and Path(path).is_file() and read_media(Path(path))==sha

def shot_observations(shot,media_path,raw,*,media_hash_reader=None):
    base={'state':'NO_CURRENT_REPORT','basis':'RECORDED_MUSE_CLAIMS_NOT_INDEPENDENTLY_VERIFIED',
          'script_context_revision':'NOT_CERTIFIED','source_sha256':shot['media_hash'],
          'approval':'NOT_GRANTED_BY_THIS_CHECK'}
    def state(s):return dict(base,state=s)
    if raw is None:return base
    try:
        if not isinstance(raw,str) or len(raw.encode('utf-8'))>MAX_REPORT:return state('REPORT_TOO_LARGE_OR_INVALID')
        sha=shot['media_hash'];ph=hashlib.sha256(shot['prompt'].encode()).hexdigest()
        if not source_matches(media_path,sha,media_hash_reader=media_hash_reader):return state('SOURCE_UNVERIFIED')
        r=json.loads(raw)
        q=r.get('fix01k_p1') if isinstance(r,dict) else None
        if not isinstance(q,dict):return state('NO_SUPPORTED_MUSE_REPORT')
        if q.get('contract') not in ('FIX01L_P0','FIX01L_SCOPED_QC_V2','FIX01L_SMART_POST_V1'):
            return state('NO_SUPPORTED_MUSE_REPORT')
        if any(x.get('media_hash')!=sha or x.get('prompt_hash')!=ph for x in (r,q)):
            return state('REPORT_IDENTITY_MISMATCH')
        v=q.get('video_report')
        if not isinstance(v,dict):return state('NO_SUPPORTED_MUSE_REPORT')
        if v.get('shot_id')!=shot['id'] or v.get('sha256')!=sha:return state('REPORT_IDENTITY_MISMATCH')
        if v.get('origin')=='LOCAL_CHECK_NOT_COMPLETED':return state('REMOTE_REVIEW_NOT_COMPLETED')
        if v.get('origin') not in (None,'MUSE'):return state('UNSUPPORTED_REPORT_ORIGIN')
        duration=q.get('duration_ms')
        if type(duration) is not int or duration<=0 or v.get('visual_status') not in VISUAL or v.get('speech_status') not in ('VERIFIED','UNCERTAIN'):
            return state('REPORT_SCHEMA_INVALID')
        obs=observations(v.get('observations'),duration,True)
        if not source_matches(media_path,sha,media_hash_reader=media_hash_reader):return state('SOURCE_UNVERIFIED')
        return dict(base,state='RECORDED_MUSE_OBSERVATIONS_SOURCE_MATCHED',prompt_sha256=ph,
                    report_sha256=hashlib.sha256(raw.encode('utf-8')).hexdigest(),
                    contract=q['contract'],duration_ms=duration,visual_status=v['visual_status'],
                    speech_status=v['speech_status'],observations=obs,time_basis='SOURCE_LOCAL_MS')
    except (OSError,ValueError,TypeError,AttributeError,OverflowError):
        return state('REPORT_UNREADABLE_OR_INVALID')

def episode_observations(data_root,pid,ep,revision,scenes,paths,*,context_sha=None,media_hash_reader=None):
    base={'state':'NO_CURRENT_REVISION_DRAFT','basis':'RECORDED_RENDER_REVIEW_NOT_INDEPENDENTLY_VERIFIED',
          'approval':'NOT_GRANTED_BY_THIS_CHECK','revision':revision}
    def state(s):return dict(base,state=s)
    if not ID.fullmatch(pid) or not ID.fullmatch(ep):return state('INVALID_SCOPE')
    try:
        root=Path(data_root).resolve()
        from .cp07_episode_binding import choose_draft,check_binding
        selected=choose_draft(root,pid,ep,revision)
        if selected is None:return base
        ref,render_revision=selected
        historical=render_revision!=revision
        base['render_revision']=render_revision
        with ref.open('rb') as f:raw=f.read(MAX_REPORT+1)
        if len(raw)>MAX_REPORT:return state('REPORT_TOO_LARGE_OR_INVALID')
        r=json.loads(raw)
        if (not isinstance(r,dict) or r.get('schema')!='HF12_DRAFT_V1' or
            (r.get('project_id'),r.get('episode'),r.get('revision'))!=(pid,ep,render_revision) or
            r.get('editorial_engine')!='SCRIPT_FIRST_FINAL_EDITOR_V1'):
            return state('DRAFT_IDENTITY_MISMATCH')
        binding=r.get('episode_evidence_binding')
        if binding is None and historical:return base
        if binding is not None:
            if not check_binding(r,context_sha):return state('EPISODE_CONTEXT_OR_BINDING_CHANGED')
        elif r.get('episode_evidence_binding_status')=='UNAVAILABLE':
            return state('EPISODE_BINDING_UNAVAILABLE')
        sha=r.get('sha256');duration=r.get('duration_ms')
        if not valid_sha(sha) or type(duration) is not int or duration<=0:return state('DRAFT_SCHEMA_INVALID')
        picture=Path(r['picture']).resolve()
        if not picture.is_relative_to(root/'hf12'/pid/'drafts'/ep) or picture.name!='picture.mp4':
            return state('DRAFT_SCOPE_INVALID')
        if not source_matches(picture,sha,media_hash_reader=media_hash_reader):return state('RENDER_HASH_MISMATCH')
        by={sh['id']:sh for sc in scenes for sh in sc['shots']}
        plan=r.get('plan')
        if not isinstance(plan,dict) or (plan.get('project_id'),plan.get('episode'),plan.get('revision'))!=(pid,ep,render_revision):
            return state('PLAN_IDENTITY_MISMATCH')
        clips=plan.get('clips')
        if not isinstance(clips,list) or not clips or len(clips)>10000:return state('PLAN_SCHEMA_INVALID')
        included=set()
        for c in clips:
            if not isinstance(c,dict):return state('PLAN_SCHEMA_INVALID')
            sid=c.get('shot_id');sh=by.get(sid)
            if not sh or c.get('sha256')!=sh['media_hash']:return state('PLAN_SOURCE_MISMATCH')
            if sid not in included and not source_matches(paths.get(sid),sh['media_hash'],media_hash_reader=media_hash_reader):return state('PLAN_SOURCE_MISMATCH')
            included.add(sid)
        muse=r.get('muse_review')
        if not isinstance(muse,dict) or muse.get('sha256')!=sha or muse.get('status') not in VISUAL:
            return state('NO_VALID_MUSE_REVIEW')
        origin=muse.get('origin')
        if origin=='LOCAL_QC_NOT_COMPLETED':return state('REMOTE_REVIEW_NOT_COMPLETED')
        if origin not in (None,'MUSE_FINAL_REVIEW','SEGMENTED_PROXY_REVIEW_NOT_FULL_FILM'):
            return state('UNSUPPORTED_REPORT_ORIGIN')
        issues=observations(muse.get('issues'),duration)
        # Existing CP07 mapping is an advisory projection. Verify exact current
        # source identities and film intervals, but never claim new frame mapping.
        mapped=[];post=r.get('cp07_post_review')
        if post is not None:
            if (not isinstance(post,dict) or post.get('schema')!='CP07_CP06_POST_REVIEW_V1'
                or post.get('picture_sha256')!=sha or post.get('duration_ms')!=duration
                or post.get('muse_status')!=muse['status'] or post.get('approval')!='NOT_GRANTED'):
                return state('POST_REVIEW_IDENTITY_MISMATCH')
            notes=post.get('notes')
            if not isinstance(notes,list) or len(notes)>MAX_ROWS:return state('POST_NOTES_INVALID')
            for n in notes:
                if not isinstance(n,dict) or not text(n.get('observation')):return state('POST_NOTES_INVALID')
                a,b=n.get('film_start_ms'),n.get('film_end_ms')
                if type(a) is not int or type(b) is not int or not 0<=a<b<=duration+100:return state('POST_NOTES_INVALID')
                sid=n.get('shot_id');mapping=n.get('mapping')
                item={k:n[k] for k in ('film_start_ms','film_end_ms','observation')}
                item.update(shot_id=sid,mapping=mapping,origin=n.get('origin'))
                if not text(item['origin']):return state('POST_NOTES_INVALID')
                if sid is None:
                    if mapping!='UNMAPPED':return state('POST_NOTES_INVALID')
                else:
                    if sid not in included or mapping!='FRAME_DERIVED_MS' or n.get('source_sha256')!=by[sid]['media_hash']:
                        return state('POST_NOTES_SOURCE_MISMATCH')
                    sa,sb=n.get('source_start_ms'),n.get('source_end_ms')
                    if type(sa) is not int or type(sb) is not int or not 0<=sa<=sb:return state('POST_NOTES_INVALID')
                    item.update(source_sha256=n['source_sha256'],source_start_ms=sa,source_end_ms=sb)
                mapped.append(item)
        if not source_matches(picture,sha,media_hash_reader=media_hash_reader) or hash_file(ref)!=hashlib.sha256(raw).hexdigest():
            return state('EVIDENCE_CHANGED_DURING_READ')
        return dict(base,state='RECORDED_CP06_REVIEW_SOURCE_MATCHED',picture_sha256=sha,
                    report_sha256=hashlib.sha256(raw).hexdigest(),duration_ms=duration,
                    muse_status=muse['status'],review_origin=origin or 'RECORDED_DIRECT_REVIEW',
                    coverage='SEGMENTED_PROXY_ONLY' if origin=='SEGMENTED_PROXY_REVIEW_NOT_FULL_FILM' else 'RECORDED_DIRECT_REVIEW',
                    included_shot_ids=sorted(included),issues=issues,recorded_mapped_notes=mapped,
                    time_basis='RENDER_LOCAL_MS',mapping_basis='RECORDED_NOT_RECOMPUTED',
                    episode_binding='VERIFIED' if binding is not None else 'LEGACY_CURRENT_REVISION_ONLY',
                    historical_reuse=historical)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return state('REPORT_UNREADABLE_OR_INVALID')
