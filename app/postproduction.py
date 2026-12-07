"""Local, non-generative media tools. Outputs are new drafts, never overwrite masters."""
from pathlib import Path
import json, math, subprocess, tempfile, os, uuid
from .media import _tool,probe_media,file_sha256,render_clips,export_subtitles,MediaError,quiet_run
from . import dialogue_r7

def run(args):
    p=quiet_run([str(x) for x in args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=3600)
    if p.returncode:raise MediaError(p.stderr.decode('utf-8','replace')[-1000:])

def frames(video,folder):
    meta=probe_media(video);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if meta['duration_seconds']<=0:raise MediaError('Video không có thời lượng')
    digest=file_sha256(video);result={}
    for name,at in [('first',0),('last',max(0,meta['duration_seconds']-.15))]:
        dest=folder/(digest[:16]+'_'+name+'.png');tmp=folder/(uuid.uuid4().hex+'.png')
        try:
            run([_tool('ffmpeg'),'-v','error','-y','-ss',str(at),'-i',video,'-frames:v','1',tmp])
            if not tmp.is_file():raise MediaError('Không trích được frame '+name)
            os.replace(tmp,dest);result[name]=str(dest)
        finally:tmp.unlink(missing_ok=True)
    if file_sha256(video)!=digest:raise MediaError('Video đã đổi khi trích frame')
    return result|{'media_sha256':digest,'last_frame_note':'Frame gần cuối, không đảm bảo là frame cuối chính xác hoặc Muse hỗ trợ nối.'}

def align_dialogues(lines,report,duration):
    """Exact ASR tokens only. Prefer word timestamps, otherwise exact one segment per line.
    Returns *draft* timing; listener must review before publishing.
    """
    if not lines:return []
    from .hf16_fix01j import review_alignment
    reviewed=review_alignment(lines,report,duration)
    if reviewed is not None:return reviewed
    if not report or any(x in report.get('flags',[]) for x in ('TRANSCRIPT_DIFF','LANGUAGE_UNCERTAIN_OR_WRONG','NO_AUDIO')):raise MediaError('ASR không khớp nguyên văn; chưa thể xuất phụ đề tự động')
    segments=report.get('segments',[]);expected=[dialogue_r7.tokens(d['text']) for d in lines]
    words=[]
    for s in segments:
        for w in s.get('words',[]):
            for token in dialogue_r7.tokens(w['word']):words.append((token,w['start'],w['end']))
    result=[];pos=0;prev=0
    if words and [x[0] for x in words]==[t for arr in expected for t in arr]:
        for d,toks in zip(lines,expected):
            if not toks:raise MediaError('Thoại rỗng')
            chunk=words[pos:pos+len(toks)];pos+=len(toks);result.append(dict(d,start_ms=round(chunk[0][1]*1000),end_ms=round(chunk[-1][2]*1000)))
    elif len(lines)==1 and dialogue_r7.tokens(' '.join(s['text'] for s in segments))==expected[0] and segments:
        result=[dict(lines[0],start_ms=round(segments[0]['start']*1000),end_ms=round(segments[-1]['end']*1000))]
    elif len(segments)==len(lines) and all(dialogue_r7.tokens(s['text'])==t for s,t in zip(segments,expected)):
        result=[dict(d,start_ms=round(s['start']*1000),end_ms=round(s['end']*1000)) for s,d in zip(segments,lines)]
    else:raise MediaError('Không map được ASR theo câu. Chạy lại Audio QC có word timestamps hoặc sửa thủ công.')
    for d in result:
        if not 0<=prev<=d['start_ms']<d['end_ms']<=round(duration*1000):raise MediaError('Timecode ASR ngoài clip hoặc chồng lấn')
        prev=d['end_ms']
    return result

def episode_subtitles(store,pid,ep,output,lang):
    """Use actual duration of original shots. Refuse nonstandard timeline or stale render."""
    offset=0;rows=[]
    scenes=[s for s in store.scenes(pid) if s['episode_id']==ep]
    if not scenes or any(not store.gates(s)['C'] for s in scenes):raise MediaError('Cần duyệt phim từng cảnh trước')
    for sc in scenes:
        manifest=Path(sc['scene_video']+'.timing.json')
        if not manifest.is_file():raise MediaError('Cảnh chưa có timing render mới; dựng lại cảnh bằng Dựng cảnh chuẩn và duyệt C')
        meta=json.loads(manifest.read_text(encoding='utf-8'))
        if meta.get('mode')!='standard' or meta.get('output_sha256')!=file_sha256(sc['scene_video']):raise MediaError('Timeline tùy chỉnh hoặc render đã đổi: cần đồng bộ sub trên bản final thực')
        shots=store.shots(pid,sc['id']);entries=meta['clips']
        if [s['id'] for s in shots]!=[e['id'] for e in entries]:raise MediaError('Thứ tự Shot đã đổi')
        scene_start=offset
        for sh,e in zip(shots,entries):
            if sh['media_hash']!=e['sha256'] or file_sha256(sh['media_path'])!=e['sha256'] or sh['status']!='QC_PASS':raise MediaError('Shot đã đổi hoặc chưa QC')
            lines=dialogue_r7.locked(sh);dmap={d['dialogue_id']:d for d in json.loads(sc['dialogues'])}
            duration=e['duration_ms']/1000
            if lines:
                aligned=align_dialogues([dmap[d['dialogue_id']] for d in lines],dialogue_r7.report_for(store,pid,sh),duration)
                for d in aligned:rows.append(dict(d,start_ms=d['start_ms']+offset,end_ms=d['end_ms']+offset))
            offset+=e['duration_ms']
        actual=round(probe_media(sc['scene_video'])['duration_seconds']*1000)
        if abs(offset-scene_start-actual)>max(80,len(shots)*45):raise MediaError('Thời lượng render lệch quá nhiều; cần đồng bộ trực tiếp audio final')
        offset=scene_start+actual
    return export_subtitles(rows,output,lang)

def standard_scene(shots,output,aspect,progress=None,live_progress=False):
    """Render source clips and save measured per-clip durations from render engine."""
    entries=[]
    for s in shots:
        digest=file_sha256(s['media_path'])
        if digest!=s['media_hash']:raise MediaError('Shot đã thay đổi: '+s['id'])
        entries.append({'id':s['id'],'sha256':digest})
    durations=[];info=render_clips([s['media_path'] for s in shots],output,aspect,progress=progress,clip_durations=durations,live_progress=live_progress)
    for s,e,d in zip(shots,entries,durations):
        if file_sha256(s['media_path'])!=e['sha256']:raise MediaError('Shot thay đổi khi render')
        e['duration_ms']=round(d*1000)
    Path(str(output)+'.timing.json').write_text(json.dumps({'mode':'standard','clips':entries,'output_sha256':file_sha256(output)},indent=2),encoding='utf-8')
    return info

def render_edit(clips,tracks,output,aspect,progress=None):
    """Trim/reorder shot drafts; mix additional audio with explicit offsets and volumes.
    Not a frame-accurate NLE, no auto J/L edit or lip-sync correction.
    """
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():raise MediaError('Chọn tên xuất mới, không ghi đè')
    if not clips or len(clips)>400 or len(tracks)>12:raise MediaError('Số clip/track không hợp lệ')
    from .workspace_paths import runtime_directory
    with tempfile.TemporaryDirectory(prefix='hungpv_timeline_',dir=runtime_directory('FFMPEG_TEMP')) as td:
        td=Path(td);paths=[]
        for i,c in enumerate(clips):
            path=c['path'];duration=probe_media(path)['duration_seconds'];a=float(c['in']);b=float(c['out'])
            if not math.isfinite(a+b) or not 0<=a<b<=duration+.02:raise MediaError('Trim sai: '+str(i+1))
            dst=td/f'{i:04d}.mp4'
            run([_tool('ffmpeg'),'-v','error','-y','-ss',str(a),'-i',path,'-t',str(b-a),'-map','0:v:0','-map','0:a:0?','-c:v','libx264','-threads','2','-preset','veryfast','-c:a','aac',dst]);paths.append(dst)
        base=td/'base.mp4';render_clips(paths,base,aspect,progress)
        duration=probe_media(base)['duration_seconds'];temp=td/'mix.mp4'
        if tracks:
            args=[_tool('ffmpeg'),'-v','error','-y','-i',base];filters=[];labels=['[0:a]']
            for i,t in enumerate(tracks,1):
                delay=float(t['offset']);volume=float(t['volume']);p=Path(t['path'])
                if not p.is_file() or not math.isfinite(delay+volume) or not 0<=delay<duration or not 0<=volume<=2:raise MediaError('Track âm thanh sai')
                args+=['-i',p];filters.append(f'[{i}:a]aresample=48000,volume={volume},adelay={round(delay*1000)}:all=1[a{i}]');labels.append(f'[a{i}]')
            filters.append(''.join(labels)+f'amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95[mix]')
            run(args+['-filter_complex',';'.join(filters),'-map','0:v','-map','[mix]','-c:v','copy','-c:a','aac','-t',str(duration),temp])
        else:temp=base
        import shutil
        working=output.with_name(output.stem+'.'+uuid.uuid4().hex+'.working.mp4')
        try:shutil.copyfile(temp,working);probe_media(working);os.replace(working,output)
        finally:working.unlink(missing_ok=True)
    return probe_media(output)



def mix_episode_music(video,expected_hash,music,output,volume=.18):
    """Loop one licensed music track across the entire film; duck against source audio.
    New draft only; the original approved file/manifest are untouched.
    """
    if not 0<=volume<=1 or file_sha256(video)!=expected_hash:raise MediaError('Video đã đổi hoặc âm lượng sai')
    output=Path(output)
    if output.exists() or not Path(music).is_file():raise MediaError('File nhạc/đường dẫn xuất không hợp lệ')
    meta=probe_media(video);d=float(meta['duration_seconds'])
    if d<=0:raise MediaError('Video không hợp lệ')
    fade=min(.7,d/3);end=max(0,d-fade)
    args=[_tool('ffmpeg'),'-v','error','-nostdin','-i',video,'-stream_loop','-1','-i',music]
    filt=f'[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={volume},atrim=duration={d},afade=t=in:st=0:d={fade},afade=t=out:st={end}:d={fade}[bg]'
    if meta['has_audio']:
        filt+=';[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration='+str(d)+',asplit=2[voice][side];[bg][side]sidechaincompress=threshold=0.035:ratio=6:attack=25:release=350[duck];[voice][duck]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]'
    else:filt+=';[bg]alimiter=limit=0.95[a]'
    tmp=output.with_name(output.stem+'.working.mp4')
    try:
        run(args+['-filter_complex',filt,'-map','0:v:0','-map','[a]','-c:v','copy','-c:a','aac','-t',str(d),tmp]);result=probe_media(tmp)
        if abs(result['duration_seconds']-d)>.12 or file_sha256(video)!=expected_hash:raise MediaError('Thời lượng hoặc video nguồn đã thay đổi')
        os.replace(tmp,output)
    finally:tmp.unlink(missing_ok=True)
    return result
