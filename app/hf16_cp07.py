"""Shared per-shot review; no creative decisions, no extra renderer."""
from . import hf16_fix01l_editor as editor, hf16_fix01l_preview as previews
from .hf15_auto import MuseTransport


def review_shots(engine,episode,shot_ids):
    reviews={};individual={}
    if not shot_ids:return reviews,individual
    transport=MuseTransport(engine.client,scope=engine.pid+'/FIX01L_FINAL_EDITOR_REVIEW',stop=engine.stop)
    for sid in shot_ids:
        if engine.check_stop():raise ValueError('Safe stop before AI shot review')
        rec=previews.preview(engine.store,engine.pid,episode,[sid])
        try:
            rec=editor.review_rendered(engine.store,engine.pid,episode,sid,rec,transport,lambda detail:engine.activity('SMART_POST_REVIEW',sid,detail=detail))
        except (OSError,ValueError,KeyError,TypeError) as ex:
            from .media import file_sha256
            if engine.check_stop() or file_sha256(rec['picture'])!=rec['sha256']:raise
            rec=dict(rec,editor_review={'status':'REVIEW_NOTE','reason':str(ex)[:300]},warnings=list(rec['warnings'])+['AI review chưa hoàn tất; giữ bản dựng.'])
        individual[sid]=rec
        reviews[sid]=rec.get('editor_review',{'status':'REVIEW_NOT_COMPLETED'})
    return reviews,individual


def voice_summary(store,pid,shot_ids):
    from . import dialogue_r7 as dr
    from statistics import median
    groups={};missing=[]
    for sid in shot_ids:
        sh=store.shot(pid,sid);r=dr.report_for(store,pid,sh) or {};q=r.get('fix01k_p1',{})
        pitch=q.get('pitch') or {}
        if q.get('media_hash')!=sh.get('media_hash') or pitch.get('status')!='MEASURED':missing.append(sid);continue
        for row in pitch.get('rows',[]):
            cid=row.get('speaker_char_id');f=row.get('median_hz')
            if not cid or not isinstance(f,(int,float)) or not 0<f<1000:continue
            groups.setdefault(cid,[]).append({'shot_id':sid,'dialogue_id':row.get('dialogue_id'),'median_hz':f,'formant_median_hz':row.get('formant_median_hz',{}),'outside_design_range':row.get('outside_design_range',False)})
    return {'characters':{cid:{'attribution':'SCRIPT_ALIGNED_NOT_VERIFIED_IDENTITY','median_of_turn_medians_hz':median([x['median_hz'] for x in rows]),'turns':rows} for cid,rows in groups.items()},'unmeasured_shots':missing,'note':'Descriptive evidence only; no identity, emotion or automatic QC decision.'}


def valid_draft(rec):
    from pathlib import Path
    from .media import file_sha256
    if not isinstance(rec,dict):return False
    try:
        assets=[{'path':rec['picture'],'sha256':rec['sha256']},*rec.get('subtitles',{}).values(),*rec.get('burned_subtitles',{}).values()]
        assets.extend(f for v in rec.get('subtitles',{}).values() for f in v.get('formats',{}).values())
        return not rec.get('burn_failed') and all(Path(x['path']).is_file() and file_sha256(x['path'])==x['sha256'] for x in assets)
    except (OSError,KeyError,TypeError,AttributeError):return False
