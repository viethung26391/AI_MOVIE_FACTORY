"""HF12 local production contract. No network submissions or synthetic QC.
New drafts only: existing R8 approved media and manifests remain immutable.
"""
from pathlib import Path
import json, math, re, shutil, uuid
from . import dialogue_r7 as dr, postproduction as pp
from .media import probe_media, file_sha256, _tool, export_subtitles, MediaError
from .r8_engine import atomic_json, read_json


def duration_plan(target,percent=100/3):
    if type(target) is not int or not 10<=target<=20000 or not math.isfinite(percent) or not 0<=percent<=100:raise ValueError('Thời lượng / tỷ lệ dự phòng sai')
    # Adapter supports 5,6,8,10; use a conservative 10s planning unit, not a mandatory shot length.
    source=math.ceil(target*(1+percent/100)/10-1e-9)*10
    return dict(target_seconds=target,source_seconds=source,reserve_seconds=source-target,buffer_percent=percent,shot_lengths=[5,6,8,10])


def settings_path(store,pid):
    if not store.project(pid):raise ValueError('Không có dự án')
    return store.path.parent/'hf12'/pid/'settings.json'


def configure(store,pid,percent=100/3,mode='TEXT_ONLY'):
    if mode not in ('TEXT_ONLY','MANUAL_MEDIA'):raise ValueError('Chế độ chưa nghiệm thu')
    p=store.project(pid); d=duration_plan(p['target_sec'],percent);d['mode']=mode
    atomic_json(settings_path(store,pid),d);return d


def planning_contract(store,pid):
    d=read_json(settings_path(store,pid))
    if not d:return None # Legacy projects unchanged unless user explicitly enables planning.
    d=duration_plan(store.project(pid)['target_sec'],d['buffer_percent'])
    from .hf16_fix01j import settings
    cfg=settings(store.path.parent,pid)
    if cfg['enabled'] and cfg['shot_expansion'] and d['buffer_percent']==100:
        n=2*math.ceil(d['target_seconds']/10);d.update(source_seconds=n*10,reserve_seconds=n*10-d['target_seconds'],shot_lengths=[10],source_shot_count=n,final_range_seconds=[d['target_seconds'],2*d['target_seconds']],mode='FIX01J_RANGE')
        d['instruction']=(f'Plan {n} distinct 10-second source shots per episode, with genuinely different story beats; final range {d["target_seconds"]}–{2*d["target_seconds"]} seconds. '
            f'Creative pacing level {cfg["pace"]}/5; dialogue density {cfg["dialogue_density"]}% is a soft final-film target, never mandatory per shot. '
            'Clearly mark intentional pauses and silent action with purpose and approximate planned timing in existing screenplay, audio and action fields. Preserve core story, locked dialogue, natural breathing and intended silence. All incidental extra waiting anywhere in a shot is editorial excess, not required footage. The actual edit is decided after observing media, not by invented exact timecodes. Use English instructions and original dialogue language. No extra files outside existing schema.')
        return d
    return d|{'instruction':('Use English for all AI instructions and generation prompts. Preserve the exact locked dialogue in its original selected language. '
        'Write for the FINAL target duration, not for the source footage duration. Plan additional usable coverage, edit handles, reaction shots and transitions within the source budget; '
        'scene estimated_seconds is the sum of source shot durations. Never invent observed timings, approval, or generation capabilities. '
        'Keep all essential actions and dialogue within the final target. Review screenplay, continuity, visual identity, props, wardrobe and audio before returning. '
        'Include concise story bible, continuity and music plan in existing workflow documents. No extra files outside the existing schema.')}


def check_plan_budget(plan,contract):
    if not contract:return
    scene_eps={s['key']:s['episode_id'] for s in plan['scenes']};totals={}
    for sh in plan['shots']:
        ep=scene_eps[sh['scene_key']];totals[ep]=totals.get(ep,0)+sh['estimated_seconds']
    if contract.get('mode')=='FIX01J_RANGE':
        for ep,n in totals.items():
            rows=[sh for sh in plan['shots'] if scene_eps[sh['scene_key']]==ep]
            if len(rows)!=contract['source_shot_count'] or any(sh['estimated_seconds']!=10 for sh in rows):raise ValueError(f'{ep}: cần {contract["source_shot_count"]} Shot nguồn 10s; không nhân bản Shot')
        return
    for ep,n in totals.items():
        if not contract['target_seconds']<=n<=contract['source_seconds']:
            raise ValueError(f'{ep}: nguồn {n}s ngoài ngân sách {contract["target_seconds"]}–{contract["source_seconds"]}s; sửa kế hoạch trước khi quay')


def inventory(store,pid,ep,shot_ids=None,editorial=False):
    p=store.project(pid);scenes=[s for s in store.scenes(pid) if s['episode_id']==ep];rows=[]
    for sc in scenes:
        dmap={d['dialogue_id']:d for d in json.loads(sc['dialogues']) if 'dialogue_id' in d}
        for sh in store.shots(pid,sc['id']):
            if shot_ids is not None and sh['id'] not in shot_ids:continue
            if sh['status']!='QC_PASS' or not sh['media_path'] or not Path(sh['media_path']).is_file():raise ValueError('Chưa đủ video QC: '+sh['id'])
            if dr.unresolved(store,pid,sh['id']):raise ValueError('Shot còn job chưa rõ kết quả: '+sh['id'])
            digest=file_sha256(sh['media_path'])
            if digest!=sh['media_hash']:raise ValueError('Video đổi hash: '+sh['id'])
            meta=probe_media(sh['media_path']);duration=round(meta['duration_seconds']*1000)
            if duration<=0:raise ValueError('Video sai thời lượng')
            lines=dr.locked(sh);report=dr.report_for(store,pid,sh);aligned=[];uncertain=False
            if lines:
                try:
                    if not report or (report.get('asr_uncertain') and not report.get('fix01j_review') and not report.get('fix01k_p1')):raise ValueError('ASR uncertain')
                    aligned=pp.align_dialogues([dmap[d['dialogue_id']] for d in lines],report,duration/1000)
                except (ValueError,KeyError,TypeError,MediaError):uncertain=True
                if report and report.get('fix01k_p1',{}).get('decision')=='PASS_WITH_NOTE':
                    if uncertain or len(aligned)!=len(lines):
                        from .hf16_fix01l import partial_alignment
                        aligned=partial_alignment([dmap[d['dialogue_id']] for d in lines],report,duration/1000)
                        uncertain=True
            elif meta['has_audio'] and (not report or report.get('asr_uncertain') or report.get('observed','').strip()):uncertain=True
            # CP04: explicitly scoped editorial drafts; preserve uncertainty and separate protection.
            editor=None
            if (shot_ids is not None or editorial) and report:
                qc=report.get('fix01k_p1',{})
                if qc.get('contract')=='FIX01L_SMART_POST_V1' and qc.get('media_hash')==digest and qc.get('prompt_hash')==dr.sha256(sh['prompt'].encode()):
                    ev=qc.get('editor_evidence') or {}
                    if ev.get('complete_timing_candidates') and len(ev.get('caption_rows',[]))==len(lines):
                        aligned=ev['caption_rows'] if qc.get('aligned_dialogue') is None else qc['aligned_dialogue']
                        editor={'contract':qc['contract'],'sha256':digest,'protected_intervals':ev['protected_intervals']}
            rows.append({'shot_id':sh['id'],'scene_id':sc['id'],'sha256':digest,'path':sh['media_path'],'duration_ms':duration,'prompt':sh['prompt'],
                         'locked_dialogue':lines,'aligned_dialogue':aligned,'uncertain_audio':uncertain,'script':sc['script']})
            if editor:rows[-1]['editorial_protection']=editor
    if not rows:raise ValueError('Chưa có Shot của tập')
    from .hf16_dynamic import part_targets
    if shot_ids is not None and set(shot_ids)!={s['shot_id'] for s in rows}:raise ValueError('Phạm vi Shot không khớp tập phim')
    from .cp07_smart_duration import imported_policy
    smart=imported_policy(store,pid) if shot_ids is None else None
    targets=part_targets(pid,list(dict.fromkeys(s['scene_id'] for s in rows)),p['target_sec']*1000) if shot_ids is None and smart is None else {}
    inv={'part_targets':targets,'schema':'HF12_EDIT_V1','project_id':pid,'episode':ep,'revision':p['revision'],'target_ms':p['target_sec']*1000,'aspect':p['aspect'],'subtitles':p['subtitles'],'shots':rows}
    if smart is not None:inv.update(smart_duration_policy=smart,target_ms=smart['target_ms'])
    return inv


def director_request(inv):
    safe={k:v for k,v in inv.items() if k!='shots'};safe['shots']=[{k:v for k,v in sh.items() if k!='path'} for sh in inv['shots']]
    return {'context':safe,'instructions':('Act as a cinematic editor. Use the actual Muse video-analysis report (if supplied) and these verified source records. '
        'Do not claim visual inspection from text alone. Retain essential story, dialogue and continuity. Source timestamps are local milliseconds. '
        'Return JSON matching example, one contiguous interval per retained shot, original order, preserve all locked dialogue with a 120ms handle where possible. '
        'Uncertain audio must retain the full shot; do not guess. A silent shot may be omitted only if justified in an omitted object mapping shot_id to reason. '+
        (inv['smart_duration_policy']['instruction'] if 'smart_duration_policy' in inv else 'Aim at target_ms, do not add filler.')+
        ' If impossible, return a reason instead of inventing footage. No file paths or commands.'),
        'example':{'schema':'HF12_EDIT_V1','project_id':inv['project_id'],'episode':inv['episode'],'revision':inv['revision'],'clips':[{'shot_id':sh['shot_id'],'sha256':sh['sha256'],'in_ms':0,'out_ms':sh['duration_ms'],'reason':'Review actual source before selecting.'} for sh in inv['shots']]}}


def validate_edit(inv,plan):
    for k in ('schema','project_id','episode','revision'):
        if plan.get(k)!=inv[k]:raise ValueError('Edit plan sai phiên bản / dự án: '+k)
    clips=plan.get('clips');rows=inv['shots'];by={s['shot_id']:s for s in rows};order={s['shot_id']:i for i,s in enumerate(rows)}
    if not isinstance(clips,list) or not 1<=len(clips)<=min(400,len(rows)):raise ValueError('Số clip sai')
    used=set();last=-1;total=0;result=[];subs=[]
    for c in clips:
        if not isinstance(c,dict) or c.get('shot_id') not in by:raise ValueError('Shot không tồn tại')
        s=by[c['shot_id']];idx=order[s['shot_id']];a,b=c.get('in_ms'),c.get('out_ms');d=s['duration_ms']
        if idx<=last or c.get('sha256')!=s['sha256'] or type(a) is not int or type(b) is not int or not 0<=a<b<=d or b-a<200:raise ValueError('Thứ tự, hash hoặc trim sai: '+s['shot_id'])
        if not isinstance(c.get('reason'),str) or not c['reason'].strip():raise ValueError('Thiếu lý do chọn cảnh')
        if s['uncertain_audio'] and (a!=0 or b!=d):raise ValueError('ASR chưa chắc chắn: giữ nguyên Shot '+s['shot_id'])
        for line in s['aligned_dialogue']:
            if a>max(0,line['start_ms']-120) or b<min(d,line['end_ms']+120):raise ValueError('Điểm cắt chạm thoại: '+s['shot_id'])
            subs.append(dict(line,start_ms=total+line['start_ms']-a,end_ms=total+line['end_ms']-a))
        used.add(s['shot_id']);last=idx;total+=b-a;result.append({'path':s['path'],'in':a/1000,'out':b/1000,'sha256':s['sha256']})
    if any(s['shot_id'] not in used and (s['locked_dialogue'] or s['uncertain_audio']) for s in rows):raise ValueError('Không được bỏ Shot có thoại hoặc audio chưa chắc chắn')
    omitted=plan.get('omitted',{});
    if not isinstance(omitted,dict) or any(not isinstance(omitted.get(s['shot_id']),str) or not omitted[s['shot_id']].strip() for s in rows if s['shot_id'] not in used):raise ValueError('Thiếu lý do bỏ Shot')
    for scene,goal in inv.get('part_targets',{}).items():
        retained=sum(c['out_ms']-c['in_ms'] for c in clips if by[c['shot_id']]['scene_id']==scene)
        if abs(retained-goal)>100:raise ValueError('Thời lượng Part chưa đạt: '+scene)
    from .cp07_smart_duration import enforce_edit
    if 'smart_duration_policy' in inv:enforce_edit(inv,total)
    elif abs(total-inv['target_ms'])>100:raise ValueError(f'Timeline {total/1000:.3f}s chưa đạt mục tiêu {inv["target_ms"]/1000:.3f}s; không tự kéo chậm hoặc gọi Muse')
    return result,subs,total


def render_draft(store,pid,ep,plan,notify=None):
    inv=inventory(store,pid,ep);clips,subs,total=validate_edit(inv,plan)
    root=store.path.parent/'hf12'/pid/'drafts'/ep/uuid.uuid4().hex;root.mkdir(parents=True,exist_ok=False)
    dest=root/'picture.mp4';meta=pp.render_edit(clips,[],dest,inv['aspect'])
    for c in clips:
        if file_sha256(c['path'])!=c['sha256']:raise ValueError('Nguồn đổi khi dựng; bản nháp không được duyệt')
    if abs(meta['duration_seconds']*1000-total)>max(120,len(clips)*50):raise ValueError('Thời lượng render lệch; cần kiểm tra')
    warnings=[];subfiles={}
    if any(s['uncertain_audio'] and s['locked_dialogue'] for s in inv['shots']):warnings.append('ASR chưa chắc chắn: chỉ xuất phụ đề phần có bằng chứng nếu khả thi')
    else:
        for lang in ('vi','en'):
            if lang.upper() in inv['subtitles'] and subs:
                try:
                    path=export_subtitles(subs,root/f'{lang}.srt',lang);subfiles[lang]={'path':str(path),'sha256':file_sha256(path)}
                except MediaError as ex:warnings.append(str(ex))
    record={'schema':'HF12_DRAFT_V1','project_id':pid,'episode':ep,'revision':inv['revision'],'picture':str(dest),'sha256':file_sha256(dest),'duration_ms':round(meta['duration_seconds']*1000),'plan':plan,'subtitles':subfiles,'warnings':warnings,'artistic_review':'REQUIRED','status':'DRAFT_NOT_APPROVED'}
    from .cp07_smart_duration import record_measured
    record_measured(inv,record)
    atomic_json(root/'draft.json',record);return record


def proxy(video,folder,max_bytes=30_000_000,chunk_seconds=60,overlap=5):
    if not 1_000_000<=max_bytes<=40_000_000 or not 10<=chunk_seconds<=90 or not 0<=overlap<chunk_seconds:raise ValueError('Proxy settings sai')
    video=Path(video);digest=file_sha256(video);meta=probe_media(video);duration=meta['duration_seconds'];folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    entries=[];start=0.
    while start<duration:
        length=min(chunk_seconds,duration-start);dest=folder/f'chunk_{len(entries)+1:03d}.mp4';bps=min(3_000_000,int(max_bytes*8*.82/max(length,.1))-128000)
        if bps<100000:raise ValueError('Proxy budget quá nhỏ')
        for attempt in range(3):
            pp.run([_tool('ffmpeg'),'-v','error','-nostdin','-y','-ss',str(start),'-i',video,'-t',str(length),'-vf',"scale=w='min(720,iw)':h=-2",'-c:v','libx264','-threads','2','-preset','veryfast','-b:v',str(bps),'-maxrate',str(bps),'-bufsize',str(bps*2),'-c:a','aac','-b:a','128k','-movflags','+faststart',dest])
            if dest.stat().st_size<=max_bytes:break
            bps=int(bps*.7)
        else:raise ValueError('Không đạt dung lượng Proxy')
        actual=probe_media(dest)['duration_seconds'];entries.append({'file':dest.name,'start_ms':round(start*1000),'end_ms':round((start+length)*1000),'actual_duration_ms':round(actual*1000),'sha256':file_sha256(dest),'bytes':dest.stat().st_size})
        if start+length>=duration:break
        start+=length-overlap
    if file_sha256(video)!=digest:raise ValueError('Video nguồn đổi khi tạo Proxy')
    record={'source_sha256':digest,'source_duration_ms':round(duration*1000),'chunks':entries,'purpose':'ANALYSIS_ONLY','instruction':'Analyze the attached video. Report actual observations, source-local millisecond intervals, continuity and cut candidates. Mark uncertainty. Do not generate or modify video.'}
    atomic_json(folder/'proxy.json',record);return record


def music_request(record):
    return {'picture_sha256':record['sha256'],'duration_ms':record['duration_ms'],'instruction':'Analyze the attached locked picture and compose an original instrumental soundtrack synchronized to the final timeline. Preserve intentional silence and dialogue. Return a separate WAV or MP3, not a video or a description. If unsupported, state the limitation. Also propose cue start/end milliseconds, mood and intended volume. Do not copy existing music.'}


def mix_cues(record,cues,output):
    """Actual local mix. One source audio stream, not invented separated stems."""
    video=Path(record['picture']);output=Path(output);d=record['duration_ms']/1000
    if output.exists() or file_sha256(video)!=record['sha256'] or not 1<=len(cues)<=12:raise ValueError('Nguồn/đích hoặc cue không hợp lệ')
    args=[_tool('ffmpeg'),'-v','error','-nostdin','-y','-i',video];filters=[];labels=[];last=0
    for i,c in enumerate(cues,1):
        a,b=c['start_ms'],c['end_ms'];vol=c['volume'];p=Path(c['path'])
        if type(a) is not int or type(b) is not int or not last<=a<b<=record['duration_ms'] or not math.isfinite(vol) or not 0<=vol<=1 or not p.is_file() or not c.get('rights_confirmed'):raise ValueError('Cue sai, chồng lấn hoặc chưa xác nhận quyền sử dụng')
        audio_info=__import__('subprocess').run([_tool('ffprobe'),'-v','error','-select_streams','a:0','-show_entries','format=duration:stream=codec_type','-of','json',str(p)],capture_output=True,timeout=30,check=True)
        info=json.loads(audio_info.stdout);length=(b-a)/1000
        if not info.get('streams') or float(info.get('format',{}).get('duration',0))+.05<length:raise ValueError('Nhạc ngắn hơn cue; không tự lặp')
        args+=['-i',p];fade=min(.25,length/3);filters.append(f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={length},asetpts=PTS-STARTPTS,volume={vol},afade=t=in:d={fade},afade=t=out:st={length-fade}:d={fade},adelay={a}:all=1[m{i}]');labels.append(f'[m{i}]');last=b
    filters.append(''.join(labels)+f'amix=inputs={len(labels)}:duration=longest:normalize=0,apad,atrim=duration={d}[bg]')
    if probe_media(video)['has_audio']:filters+= [f'[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={d},asplit=2[original][side]', '[bg][side]sidechaincompress=threshold=0.035:ratio=6:attack=25:release=350[duck]','[original][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]']
    else:filters+=['[bg]alimiter=limit=0.95[a]']
    tmp=output.with_name(output.stem+'.'+uuid.uuid4().hex+'.working.mp4')
    try:
        pp.run(args+['-filter_complex',';'.join(filters),'-map','0:v:0','-map','[a]','-c:v','copy','-c:a','aac','-t',str(d),tmp]);meta=probe_media(tmp)
        if abs(meta['duration_seconds']-d)>.12 or file_sha256(video)!=record['sha256']:raise ValueError('Mix lệch thời lượng / nguồn đổi')
        tmp.replace(output)
    finally:tmp.unlink(missing_ok=True)
    return {'path':str(output),'sha256':file_sha256(output),'duration_ms':round(meta['duration_seconds']*1000),'status':'DRAFT_AUDIO_REVIEW_REQUIRED','picture_sha256':record['sha256']}
