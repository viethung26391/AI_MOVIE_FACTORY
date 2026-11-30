"""Scoped preview from current hash-bound QC evidence; no remote request or source mutation."""
from pathlib import Path
from . import hf12_director as d, hf15_render as r, hf16_fix01k_p1 as p, hf15_auto as a, hf16_fix01j as j, dialogue_r7 as dr
from .media import file_sha256, burn_subtitles, MediaError
from .gpt_gateway_link import save, load


def scoped_plan(inv,reports):
    """AI classifies intervals; Tool validates identity, coverage and protected speech.
    No verified edit evidence => preserve complete source, with an explicit NOTE.
    """
    keys={k:inv[k] for k in ('schema','project_id','episode','revision')};clips=[];notes=[]
    for sh in inv['shots']:
        sid=sh['shot_id'];report=reports.get(sid,{}) or {};qc=report.get('fix01k_p1',{})
        smart=qc.get('contract')=='FIX01L_SMART_POST_V1'
        video=qc.get('editor_report' if smart else 'video_report') or {}
        if not isinstance(video,dict):video={}
        proposed=None
        if ((not sh['uncertain_audio'] or (smart and sh.get('editorial_protection'))) and qc.get('contract') in ('FIX01L_SCOPED_QC_V2','FIX01L_SMART_POST_V1')
            and qc.get('media_hash')==sh['sha256'] and qc.get('prompt_hash')==report.get('prompt_hash')
            and video.get('origin')!='LOCAL_CHECK_NOT_COMPLETED' and (video.get('speech_status')=='VERIFIED' or (smart and (sh.get('editorial_protection') or (not sh['locked_dialogue'] and not sh['uncertain_audio'])))) and video.get('visual_status') in ('PASS','REPAIR')):
            try:
                a.validate_shot(sh,video);j.partition(sh,video)
                spans=[(max(0,x-120),min(sh['duration_ms'],y+120)) for line in sh['aligned_dialogue'] for x,y in j.speech_intervals(line)]
                if smart:spans.extend((max(0,x-120),min(sh['duration_ms'],y+120)) for x,y in j.editorial_spans(sh))
                timeline=[]
                for interval in video['timeline']:
                    cut=interval['kind'] in j.CUT
                    if cut and any(interval['start_ms']<b and interval['end_ms']>a for a,b in spans):
                        timeline.append(dict(interval,kind='UNCERTAIN',reason='Protected dialogue; retain original AI candidate interval'))
                        notes.append(sid+' — giữ '+str(interval['start_ms'])+'–'+str(interval['end_ms'])+'ms vì giao vùng thoại.')
                    else:timeline.append(interval)
                proposed=j.partition(sh,dict(video,timeline=timeline))
                one=dict(inv,shots=[sh],part_targets={});one.pop('smart_duration_policy',None);j.validate_edit(one,keys|{'clips':proposed})
                # Verify actual frame-snapped EDL before rendering; no silent loss at seams.
                r.prepare(one,keys|{'clips':proposed},mode='RANGE')
            except (ValueError,KeyError,TypeError,MediaError) as ex:
                proposed=None;notes.append(sid+' — EDL chưa hợp lệ: '+str(ex)[:180])
        if proposed is None:
            proposed=[p.full_clip(sh,'No verified editorial cut evidence; preserve source')]
            notes.append(sid+' — giữ nguyên nguồn; chưa xác minh đủ căn cứ cắt.')
        clips.extend(proposed)
    plan=keys|{'clips':clips};j.validate_edit(inv,plan);return plan,notes


def preview(store,pid,ep,shot_ids):
    inv=d.inventory(store,pid,ep,shot_ids=shot_ids)
    inv['p1_best_effort']=True;inv['target_ms']=sum(x['duration_ms'] for x in inv['shots'])
    burn=j.settings(store.path.parent,pid)['burn_subtitles']
    reports={sid:dr.report_for(store,pid,store.shot(pid,sid)) for sid in shot_ids}
    plan,notes=scoped_plan(inv,reports)
    identity=a.hash_obj({'inventory':inv,'plan':plan,'notes':notes,'burn':burn,'version':'FIX01L_SCOPED_PREVIEW_V3'})
    ref=store.path.parent/'hf16'/pid/'shot_previews'/ep/(identity+'.json')
    if ref.is_file():
        rec=load(ref)
        from .hf16_cp07 import valid_draft
        if valid_draft(rec):return rec
    rec=r.render(store,inv,plan,mode='RANGE')
    rec['scope']='SHOT_PREVIEW';rec['completion']='SHOT_PREVIEW_READY';rec['selected_shots']=list(shot_ids);rec['burned_subtitles']={}
    for sid,report in reports.items():
        qc=(report or {}).get('fix01k_p1',{})
        if qc.get('contract')=='FIX01L_SMART_POST_V1':notes.extend(sid+' — '+x for x in qc.get('editor_evidence',{}).get('notes',[]))
    rec['warnings'].extend(notes);rec['warnings'].append('Bản dựng phạm vi Shot; không phải phim hoàn chỉnh.')
    rec['source_duration_ms']=inv['target_ms'];rec['subtitle_coverage']={s['shot_id']:{'expected_turns':len(s['locked_dialogue']),'timed_turns':sum(not x.get('partial_text',False) for x in s['aligned_dialogue']),'uncertain_audio':s['uncertain_audio']} for s in inv['shots']}
    if burn:
        for lang,v in rec['subtitles'].items():
            try:path=burn_subtitles(rec['picture'],v['path'],lang);rec['burned_subtitles'][lang]={'path':str(path),'sha256':file_sha256(path),'subtitle_sha256':v['sha256']}
            except (MediaError,OSError,ValueError) as ex:
                rec['burn_failed']=True;rec['warnings'].append('Gắn phụ đề '+lang+' chưa đạt; giữ MP4 sạch + SRT. '+str(ex)[:180])
    if any(sh['uncertain_audio'] for sh in inv['shots']):rec['warnings'].append('Thoại còn nghi vấn; phụ đề có thể chỉ một phần.')
    save(Path(rec['picture']).parent/'draft.json',rec);save(ref,rec);return rec
