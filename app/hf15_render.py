"""Single-pass CFR picture and sample-timed audio rendering; no re-encoding individual AAC clips.
Rejects unsupported VFR/mixed frame rates instead of pretending exact cuts.
"""
from fractions import Fraction
from pathlib import Path
import json,subprocess,math,uuid,tempfile
from functools import lru_cache
from .media import _tool,file_sha256,probe_media,export_subtitles
from . import hf12_director as d, postproduction as pp, gpt_gateway_link as g

@lru_cache(maxsize=8)
def _probe_filter_file_option(executable,mtime_ns,size):
    """Test actual binary; prefer modern syntax, fall back only on unknown option."""
    with tempfile.TemporaryDirectory(prefix='hf15_ffmpeg_cap_') as td:
        script=Path(td)/'probe.filter'
        script.write_text('[0:v]null[v]',encoding='ascii')
        for option in ('-/filter_complex','-filter_complex_script'):
            result=subprocess.run([executable,'-v','error','-nostdin','-f','lavfi','-i',
                'color=c=black:s=16x16:r=1',option,str(script),'-map','[v]',
                '-frames:v','1','-f','null','-'],capture_output=True,timeout=30)
            if result.returncode==0:return option
            err=result.stderr.decode('utf-8','replace')
            if option.lstrip('-') not in err or not any(x in err.lower() for x in ('unrecognized option','option not found','unknown option')):
                raise pp.MediaError('FFmpeg filter capability check failed: '+err[-1000:])
        raise pp.MediaError('FFmpeg không hỗ trợ đọc filter_complex từ file; kiểm tra bản FFmpeg.')

def filter_file_option(executable):
    path=Path(executable).resolve();st=path.stat()
    return _probe_filter_file_option(str(path),st.st_mtime_ns,st.st_size)

def probe_frames(path):
    p=subprocess.run([_tool('ffprobe'),'-v','error','-select_streams','v:0','-show_frames','-show_entries','stream=avg_frame_rate,time_base,width,height:frame=best_effort_timestamp','-of','json',str(path)],capture_output=True,check=True,timeout=120)
    obj=json.loads(p.stdout);stream=obj['streams'][0];rate=Fraction(stream['avg_frame_rate']);base=Fraction(stream['time_base']);pts=[int(x['best_effort_timestamp']) for x in obj['frames']]
    if not pts or not 0<rate<=120:raise ValueError('Unsupported frame rate')
    if any(abs(Fraction(pts[i]-pts[0])*base-Fraction(i,1)/rate)>base for i in range(len(pts))):raise ValueError('VFR: chưa có bộ render chính xác cho nguồn này')
    return rate,len(pts),int(stream['width']),int(stream['height'])

def prepare(inv,plan,mode='AI_RECOMMENDED'):
    if mode not in ('AI_RECOMMENDED','STRICT','RANGE'):raise ValueError('Unknown duration mode')
    if not isinstance(plan,dict) or not isinstance(plan.get('clips'),list):raise ValueError('Invalid EDL')
    # Legacy one interval per shot validator is reused. Duration is chosen by accepted EDL, not by an arbitrary initial target.
    normalized=dict(plan);normalized['clips']=[];frames=[];rate=None;probe_cache={};shs={s['shot_id']:s for s in inv['shots']}
    for c in plan['clips']:
        if not isinstance(c,dict) or c.get('shot_id') not in shs:raise ValueError('Unknown shot')
        sh=shs[c['shot_id']];key=(sh['path'],sh['sha256'])
        if key not in probe_cache:probe_cache[key]=probe_frames(sh['path'])
        fps,n,w,h=probe_cache[key];rate=fps if rate is None else rate
        if fps!=rate:raise ValueError('Mixed FPS: cần chuẩn hóa trước, không tự đổi frame')
        a,b=c.get('in_ms'),c.get('out_ms')
        if type(a) is not int or type(b) is not int or not 0<=a<b<=sh['duration_ms']:raise ValueError('Invalid millisecond interval')
        # Snap outward so the intended protected dialogue margin is not shortened by rounding.
        start=max(0,math.floor(Fraction(a)*fps/1000));end=min(n,math.ceil(Fraction(b)*fps/1000))
        # An exact frame timestamp represented as rounded milliseconds may differ by <0.5ms.
        if abs(Fraction(round(Fraction(a)*fps/1000),1)/fps*1000-a)<=Fraction(1,2):start=round(Fraction(a)*fps/1000)
        if abs(Fraction(round(Fraction(b)*fps/1000),1)/fps*1000-b)<=Fraction(1,2):end=min(n,round(Fraction(b)*fps/1000))
        aa=round(Fraction(start)*1000/fps);bb=min(sh['duration_ms'],round(Fraction(end)*1000/fps))
        if not 0<=start<end<=n:raise ValueError('Invalid frame interval')
        normalized['clips'].append(dict(c,in_ms=aa,out_ms=bb));frames.append({'shot_id':sh['shot_id'],'start_frame':start,'end_frame_exclusive':end,'source_frames':n,'path':sh['path'],'sha256':sh['sha256'],'width':w,'height':h})
    total=sum(x['out_ms']-x['in_ms'] for x in normalized['clips']);target=inv['target_ms'] if mode=='STRICT' else total
    if mode=='RANGE':
        from .hf16_fix01j import validate_edit
        offsets=[];nframes=0
        for f in frames:
            offsets.append(round(Fraction(nframes)*1000/rate));nframes+=f['end_frame_exclusive']-f['start_frame']
        _,subs,_=validate_edit(inv,normalized,offsets)
    else:_,subs,_=d.validate_edit(inv if 'smart_duration_policy' in inv else dict(inv,target_ms=target),normalized)
    for scene,goal in inv.get('part_targets',{}).items():
        count=sum(f['end_frame_exclusive']-f['start_frame'] for f in frames if shs[f['shot_id']]['scene_id']==scene)
        if abs(Fraction(count)*1000/rate-goal)>Fraction(1000,1)/rate:raise ValueError('Part frame budget mismatch: '+scene)
    if 'smart_duration_policy' not in inv and mode=='STRICT' and abs(Fraction(sum(f['end_frame_exclusive']-f['start_frame'] for f in frames))*1000/rate-target)>Fraction(1000,1)/rate:raise ValueError('Final frame budget mismatch')
    return normalized,frames,rate,subs,total

def render(store,inv,plan,mode='AI_RECOMMENDED'):
    plan,frames,rate,subs,total=prepare(inv,plan,mode);pid=inv['project_id'];ep=inv['episode']
    root=store.path.parent/'hf12'/pid/'drafts'/ep/uuid.uuid4().hex;root.mkdir(parents=True,exist_ok=False)
    dest=root/'picture.mp4';working=root/'picture.working.mp4';sample_total=0;total_frames=0
    ratio={'16:9':16/9,'9:16':9/16,'1:1':1,'2.39:1':2.39}[inv['aspect']]
    w=2*math.ceil(max(max(x['width'],math.ceil(x['height']*ratio)) for x in frames)/2);h=2*math.ceil(w/ratio/2)
    # A bounded batch prevents Windows command-line overflow. Lossless PCM is stored separately
    # so AAC priming happens only once in the final output; no re-encoding individual AAC clips.
    # Use a conservative batch size for long Windows paths.
    parts=[];batch=[];budget=0
    for f in frames:
        cost=len(str(f['path']))*2+850
        if batch and (len(batch)>=20 or budget+cost>20000):parts.append(batch);batch=[];budget=0
        batch.append(f);budget+=cost
    if batch:parts.append(batch)
    partfiles=[];sources={f['path']:f['sha256'] for f in frames};audio_cache={}
    for f in frames:
        if sources[f['path']]!=f['sha256']:raise ValueError('Conflicting source hashes')
    for path,sha in sources.items():
        if file_sha256(path)!=sha:raise ValueError('Source changed before render')
        audio_cache[path]=probe_media(path)['has_audio']
    ffmpeg=_tool('ffmpeg');filter_option=filter_file_option(ffmpeg)
    try:
        for part_no,part in enumerate(parts):
            args=[ffmpeg,'-v','error','-nostdin','-y','-filter_complex_threads','1'];filters=[];labels=[]
            part_start=total_frames;part_sample_start=sample_total
            for i,f in enumerate(part):
                args+=['-i',f['path']];a,b=f['start_frame'],f['end_frame_exclusive'];n=b-a
                next_samples=round(Fraction(total_frames+n)*48000/rate);length=next_samples-sample_total;sample_total=next_samples;total_frames+=n
                start_sample=round(Fraction(a)*48000/rate)
                filters.append(f'[{i}:v]trim=start_frame={a}:end_frame={b},setpts=N/({rate.numerator}/{rate.denominator}*TB),scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p[v{i}]')
                if audio_cache[f['path']]:
                    filters.append(f'[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=start_sample={start_sample}:end_sample={start_sample+length},asetpts=N/SR/TB,apad,atrim=end_sample={length}[a{i}]')
                else:filters.append(f'anullsrc=r=48000:cl=stereo,atrim=end_sample={length},asetpts=N/SR/TB[a{i}]')
                labels.extend([f'[v{i}]',f'[a{i}]'])
            filters.append(''.join(labels)+f'concat=n={len(part)}:v=1:a=1[vcat][acat]')
            filters.extend([f'[vcat]setpts=N/({rate.numerator}/{rate.denominator}*TB)[v]','[acat]asetpts=N/SR/TB[a]'])
            picture=root/f'part_{part_no:05d}.mp4';pcm=root/f'part_{part_no:05d}.pcm';script=root/f'part_{part_no:05d}.filter'
            script.write_text(';'.join(filters),encoding='utf-8');partfiles.extend([picture,pcm,script])
            pp.run(args+[filter_option,str(script),'-map','[v]','-c:v','libx264','-threads','2','-preset','veryfast','-crf','0','-r',str(rate),'-an',str(picture),'-map','[a]','-vn','-c:a','pcm_s16le','-ar','48000','-ac','2','-f','s16le',str(pcm)])
            out_rate,n,_,_=probe_frames(picture)
            if out_rate!=rate or n!=total_frames-part_start:raise ValueError('Part frame count/rate mismatch')
            if pcm.stat().st_size!=(sample_total-part_sample_start)*4:raise ValueError('Part audio sample count mismatch')
        concat=root/'parts.txt';audio=root/'audio.pcm';partfiles.extend([concat,audio])
        # Relative filenames generated locally; no user-controlled concat directives.
        concat.write_text(''.join(f"file part_{i:05d}.mp4\n" for i in range(len(parts))),encoding='ascii')
        with audio.open('wb') as out:
            import shutil
            for i in range(len(parts)):
                with (root/f'part_{i:05d}.pcm').open('rb') as inp:shutil.copyfileobj(inp,out,1024*1024)
        pp.run([_tool('ffmpeg'),'-v','error','-nostdin','-y','-f','concat','-safe','1','-i',str(concat),'-f','s16le','-ar','48000','-ac','2','-i',str(audio),'-map','0:v:0','-map','1:a:0','-vf',f'setpts=N/({rate.numerator}/{rate.denominator}*TB)','-r',str(rate),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','18','-c:a','aac','-b:a','192k','-movflags','+faststart',str(working)])
        out_rate,n,_,_=probe_frames(working)
        if out_rate!=rate or n!=total_frames:raise ValueError('Frame count/rate mismatch after render')
        if any(file_sha256(path)!=sha for path,sha in sources.items()):raise ValueError('Source changed during render')
        actual=round(probe_media(working)['duration_seconds']*1000)
        if abs(actual-round(Fraction(total_frames)*1000/rate))>100:raise ValueError('Render duration mismatch')
        working.replace(dest)
    finally:
        working.unlink(missing_ok=True)
        for part in partfiles:part.unlink(missing_ok=True)
    # Existing final-version reader understands HF12 draft manifests.
    record={'schema':'HF12_DRAFT_V1','project_id':pid,'episode':ep,'revision':inv['revision'],'picture':str(dest),'sha256':file_sha256(dest),'duration_ms':actual,'plan':plan,'subtitles':{},'warnings':['Frame count verified; semantic boundaries and lip-sync still require independent review.'],'artistic_review':'REQUIRED','status':'DRAFT_NOT_APPROVED','duration_mode':mode,'planned_duration_ms':inv['target_ms'],'accepted_duration_ms':total,'frame_qc':{'fps':str(rate),'render_parts':len(parts),'expected_frames':total_frames,'actual_frames':n,'audio_samples_before_encoding':sample_total,'clips':[{k:v for k,v in x.items() if k!='path'} for x in frames]}}
    from .cp07_smart_duration import record_measured
    record_measured(inv,record)
    for lang in ('vi','en'):
        if lang.upper() in inv['subtitles'] and subs:
            selected=subs
            if inv.get('p1_best_effort'):
                selected=[x for x in subs if isinstance(x.get('subtitle_'+lang),str) and x['subtitle_'+lang].strip()]
                if len(selected)!=len(subs):record['warnings'].append('Thiếu bản dịch xác minh '+lang+'; xuất phụ đề một phần')
                if not selected:continue
            path=export_subtitles(selected,root/(lang+'.srt'),lang);record['subtitles'][lang]={'path':str(path),'sha256':file_sha256(path)}
            if mode=='RANGE':
                record['subtitles'][lang]['formats']={}
                for ext in ('ass','vtt'):
                    target=root/(lang+'.'+ext)
                    pp.run([_tool('ffmpeg'),'-nostdin','-v','error','-i',path,str(target)])
                    record['subtitles'][lang]['formats'][ext]={'path':str(target),'sha256':file_sha256(target)}
    from .hf16_dynamic import cut_evidence
    try:record['seam_evidence']=cut_evidence(frames,rate,root/'seams')
    except (ValueError,OSError,subprocess.SubprocessError) as ex:record['warnings'].append('Cut-frame evidence unavailable: '+type(ex).__name__)
    g.save(root/'draft.json',record);return record
