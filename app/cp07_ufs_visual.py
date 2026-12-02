"""Publication still selection from the actual verified CP06 MP4 via existing Muse media transport."""
from pathlib import Path
import json
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest
from .cp07_ufs_publish import source_path

VERSION='UFS_PUBLICATION_VISUAL_V1'


def validate_report(report,source_sha256,duration_ms):
    if not isinstance(report,dict) or set(report)!={'sha256','status','thumbnail_ms','poster_ms','reason'}:
        raise RouteError('UFS_VISUAL_SCHEMA')
    if report['sha256']!=source_sha256 or report['status'] not in ('PASS','UNCERTAIN'):
        raise RouteError('UFS_VISUAL_IDENTITY')
    if not isinstance(report['reason'],str) or not 0<len(report['reason'].strip())<=2000:
        raise RouteError('UFS_VISUAL_REASON')
    if report['status']=='PASS':
        if any(type(report[k]) is not int or not 0<=report[k]<duration_ms for k in ('thumbnail_ms','poster_ms')):
            raise RouteError('UFS_VISUAL_TIMECODE')
    elif any(report[k] is not None for k in ('thumbnail_ms','poster_ms')):
        raise RouteError('UFS_VISUAL_UNCERTAIN_TIMECODE')
    return report


def choose(root,delivery,context,muse,stop=None):
    """Caller holds publication lock. Freeze the first decision, including explicit fallback.

    The original gateway receipt is responsible for reconciling any interrupted
    send; never try a new task or provider on an ambiguous outcome.
    """
    root=Path(root);p=root/'visual_selection.json';src=source_path(delivery)
    sha=delivery['primary']['sha256'];ms=delivery['primary']['duration_ms']
    if type(ms) is not int or ms<1:raise RouteError('UFS_VISUAL_DURATION')
    identity=digest({'source_sha256':sha,'duration_ms':ms,'context':context,'version':VERSION})
    if p.is_symlink() or p.resolve()!=p.absolute():raise RouteError('UFS_VISUAL_SCOPE')
    if p.exists():
        old=link.load(p)
        if (not isinstance(old,dict) or old.get('schema')!=VERSION or old.get('identity')!=identity
            or digest({k:v for k,v in old.items() if k!='sha256'})!=old.get('sha256')):
            raise RouteError('UFS_VISUAL_CHANGED_NO_RESEND')
        if any(type(old.get(k)) is not int or not 0<=old[k]<ms for k in ('thumbnail_ms','poster_ms')):
            raise RouteError('UFS_VISUAL_TIMECODE')
        return old
    if stop is not None and stop.is_set():raise RouteError('UFS_VISUAL_SAFE_STOP')
    body={'schema':VERSION,'identity':identity,'source_sha256':sha,'thumbnail_ms':ms//3,
          'poster_ms':ms//2,'state':'LOCAL_FALLBACK_NOT_VISUALLY_VERIFIED','note':'MUSE_UNAVAILABLE','report':None}
    if muse is not None:
        try:
            payload={'sha256':sha,'duration_ms':ms,'title':context['title'],'episode':context['episode'],
                     'recipe_id':context['recipe_id'],'guidance':context['guidance']}
            prompt=('Inspect the attached completed episode itself. Choose one exact millisecond for an expressive '
                    'non-spoiler thumbnail and another for the premiere poster, avoiding blurry frames, text and '
                    'transitions. Return JSON only: sha256 (echo supplied attachment identity), status PASS or '
                    'UNCERTAIN, thumbnail_ms, poster_ms, reason. When uncertain set both timecodes null. '
                    'Do not invent observations or claim you reviewed the final designed poster.\n'+
                    json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(',',':')))
            from .hf15_auto import parse_json
            text,_=muse.run(str(src),prompt,'ANALYSIS',root/'visual_muse')
            report=validate_report(parse_json(text),sha,ms)
            body['report']=report
            if report['status']=='PASS':
                body.update(thumbnail_ms=report['thumbnail_ms'],poster_ms=report['poster_ms'],
                            state='MUSE_FRAME_SELECTION_RECEIVED',note=None)
            else:body['note']='MUSE_FRAME_SELECTION_UNCERTAIN'
        except Exception as ex:
            if stop is not None and stop.is_set():raise
            body['note']='MUSE_FRAME_SELECTION_'+type(ex).__name__.upper()
    if stop is not None and stop.is_set():raise RouteError('UFS_VISUAL_SAFE_STOP')
    source_path(delivery)
    rec=dict(body,sha256=digest(body));link.save(p,rec);return rec
