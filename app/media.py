"""Media verification and safe FFmpeg rendering. Actual QC remains manual."""
from __future__ import annotations
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import hashlib
import uuid
from fractions import Fraction
import math
import queue
import threading
import time

class MediaError(RuntimeError):pass

def media_process_options(options, platform=None):
    """Keep FFmpeg/FFprobe console-free in Windows desktop mode."""
    opts=dict(options)
    if (os.name if platform is None else platform)=="nt":
        opts["creationflags"]=opts.get("creationflags",0)|getattr(subprocess,"CREATE_NO_WINDOW",0x08000000)
    if "input" not in opts:
        opts.setdefault("stdin",subprocess.DEVNULL)
    return opts

def quiet_run(args, **kwargs):
    return subprocess.run(args, **media_process_options(kwargs))

def quiet_popen(args, **kwargs):
    return subprocess.Popen(args, **media_process_options(kwargs))


def _tool(name):
    path=shutil.which(name)
    if not path:raise MediaError(f'Cần cài {name} và thêm vào PATH')
    return path

def probe_media(path):
    file=Path(path)
    if not file.is_file():raise MediaError('File video chưa tồn tại')
    p=quiet_run([_tool('ffprobe'),'-v','error','-show_format','-show_streams','-of','json',str(file)],
                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=50)
    if p.returncode:raise MediaError('ffprobe không đọc được media: '+p.stderr.decode('utf-8','replace')[:400])
    info=json.loads(p.stdout)
    video=next((s for s in info.get('streams',[]) if s.get('codec_type')=='video'),None)
    if not video:raise MediaError('Media không có video stream')
    return {'path':str(file),'duration_seconds':float(info.get('format',{}).get('duration') or 0),
            'video_codec':video.get('codec_name','unknown'),'width':video.get('width'),
            'height':video.get('height'), 'fps':video.get('avg_frame_rate','25/1'),
            'has_audio':any(s.get('codec_type')=='audio' for s in info.get('streams',[])),
            'bytes':file.stat().st_size}

def file_sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for c in iter(lambda:f.read(1024*1024),b''):h.update(c)
    return h.hexdigest()


def _run_render(command,duration,callback=None,stall_seconds=180,wall_seconds=3600):
    """FFmpeg progress from encoded timestamps, watchdog kills only owned process.
    Separate stdout reader avoids Windows pipe blocking. No shell invocation.
    """
    with tempfile.TemporaryFile() as stderr:
        proc=quiet_popen([command[0],'-progress','pipe:1','-nostats',*command[1:]],stdout=subprocess.PIPE,stderr=stderr,text=True,encoding='utf-8',errors='replace')
        messages=queue.Queue()
        def read():
            try:
                for line in proc.stdout:
                    if line.startswith('out_time_us='):
                        try:messages.put(float(line.split('=',1)[1])/1_000_000)
                        except ValueError:pass
            finally:messages.put(None)
        thread=threading.Thread(target=read,daemon=True);thread.start();start=last=time.monotonic();seen=-1.;finished=False
        try:
            while not finished or proc.poll() is None:
                try:
                    value=messages.get(timeout=.5)
                    if value is None:finished=True
                    elif value>seen:seen=value;last=time.monotonic()
                except queue.Empty:pass
                if callback:callback(max(0,min(seen,duration)))
                now=time.monotonic()
                if now-start>wall_seconds or now-last>stall_seconds:raise MediaError('FFmpeg quá thời gian/không có tiến triển; đã dừng tiến trình dựng')
            if proc.wait()!=0:
                stderr.seek(0,os.SEEK_END);stderr.seek(max(0,stderr.tell()-1000));raise MediaError('FFmpeg lỗi: '+stderr.read().decode('utf-8','replace'))
        finally:
            if proc.poll() is None:proc.kill();proc.wait(timeout=10)
            thread.join(timeout=2)
            if proc.stdout:proc.stdout.close()

def render_clips(clips, output, aspect='16:9', progress=None, clip_durations=None, live_progress=False):
    """Transcode to one profile and concatenate. No synthetic AI shots."""
    from .d_storage import check_output
    check_output(output)
    if not clips:raise MediaError('Không có Shot để dựng')
    if clip_durations is not None:clip_durations.clear()
    infos=[probe_media(c) for c in clips]
    if aspect not in ('16:9','9:16','1:1','2.39:1'):
        raise MediaError('Tỷ lệ khung hình không hỗ trợ')
    # Fit all source clips inside the requested aspect without reducing the largest
    # source's spatial resolution. Pad rather than crop. No invented native 4K.
    ratio={'16:9':16/9,'9:16':9/16,'1:1':1,'2.39:1':2.39}[aspect]
    w=max(max(int(x['width']),math.ceil(int(x['height'])*ratio)) for x in infos)
    h=math.ceil(w/ratio);w=2*math.ceil(w/2);h=2*math.ceil(h/2)
    fps=max(Fraction(x['fps']) if x['fps'] not in ('0/0','0/1','N/A') else Fraction(25) for x in infos)
    fps=min(fps,Fraction(120))
    rate=f'{fps.numerator}/{fps.denominator}'
    ffmpeg=_tool('ffmpeg');output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hungpv_render_',dir=output.parent) as td:
        dest=Path(td)/'final.mp4';processed=[]
        for i,src in enumerate(clips):
            info=infos[i]
            p=Path(td)/f'clip_{i:04d}.mp4'
            command=[ffmpeg,'-nostdin','-hide_banner','-loglevel','error','-y','-i',str(src)]
            if not info['has_audio']:
                command+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
            command+=['-map','0:v:0','-map',('0:a:0' if info['has_audio'] else '1:a:0'),
                      '-vf',f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={rate}',
                      '-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p',
                      '-af','apad','-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-t',str(info['duration_seconds']),'-threads','2','-movflags','+faststart',str(p)]
            duration=info['duration_seconds']
            _run_render(command,duration,lambda t:progress('Chuẩn hóa Shot '+str(i+1),i+t/max(duration,.001),len(clips)+1,'Thời gian FFmpeg đã mã hóa') if progress and live_progress else None)
            processed.append(p)
            if clip_durations is not None:clip_durations.append(probe_media(p)['duration_seconds'])
            if progress:progress('Chuẩn hóa Shot bằng FFmpeg',i+1,len(clips)+1,
                                 f'Đã chuẩn hóa {i+1}/{len(clips)} clip')
        concat=Path(td)/'concat.txt'
        # All paths are inside safe temporary dir; normalize to forward slash.
        concat.write_text(''.join(f"file '{p.name}'\n" for p in processed),encoding='utf-8')
        duration=sum(x['duration_seconds'] for x in infos)
        _run_render([ffmpeg,'-nostdin','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-c','copy','-movflags','+faststart',str(dest)],duration,lambda t:progress('Ghép clip',len(clips)+t/max(duration,.001),len(clips)+1,'Thời gian FFmpeg đã ghép') if progress and live_progress else None)
        probe_media(dest)
        if progress:progress('Ghép Shot thành MP4',len(clips)+1,len(clips)+1,'Đã ghép các clip')
        os.replace(dest,output)
    return probe_media(output)

def export_subtitles(dialogues,output,language='vi'):
    """Only timestamps explicitly verified against final audio are exportable."""
    from .d_storage import check_output
    check_output(output)
    if language not in ('vi','en'):raise MediaError('Ngôn ngữ sub phải là vi hoặc en')
    lines=[];last=0
    for i,d in enumerate(dialogues,1):
        a,b=d.get('start_ms'),d.get('end_ms')
        text=d.get('subtitle_'+language,'').strip()
        if not isinstance(a,int) or not isinstance(b,int) or a<last or b<=a or not text:
            raise MediaError(f'DIALOGUE {i} thiếu timecode sub {language}: cần đồng bộ bằng audio master thật')
        last=b
        def timestamp(v):
            hr=v//3600000;v%=3600000;mn=v//60000;v%=60000;sec=v//1000;ms=v%1000
            return f'{hr:02d}:{mn:02d}:{sec:02d},{ms:03d}'
        lines.append(f'{i}\n{timestamp(a)} --> {timestamp(b)}\n{text}\n')
    if not lines:raise MediaError('Chưa có lời thoại')
    path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:tmp.write_text('\n'.join(lines),encoding='utf-8-sig');os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)
    return path


def export_editing_tracks(source, progress=None):
    """Non-generative derivatives of the final timeline, never overwrite source.
    Copy compressed video bitstream; decode existing mixed audio to PCM WAV.
    """
    source=Path(source);meta=probe_media(source);digest=file_sha256(source)
    if not meta['has_audio']:raise MediaError('Phim cuối chưa có audio stream')
    from .d_storage import check_output
    folder=source.parent/(source.stem+'_EDIT');check_output(folder);folder.mkdir(parents=True,exist_ok=True)
    paths={'video':folder/'VIDEO.mp4','audio':folder/'AUDIO.wav'}
    result={}
    for i,(kind,path) in enumerate(paths.items(),1):
        temp=path.with_name(path.stem+'.working'+path.suffix)
        args=['-map','0:v:0','-an','-c:v','copy','-movflags','+faststart'] if kind=='video' else ['-map','0:a:0','-vn','-c:a','pcm_s16le']
        if progress:progress('Xuất '+kind,i-1,2,'Tách từ timeline cuối')
        try:
            proc=quiet_run([_tool('ffmpeg'),'-nostdin','-v','error','-y','-i',str(source),*args,str(temp)],capture_output=True,timeout=3600)
            if proc.returncode:raise MediaError('Xuất '+kind+' lỗi: '+proc.stderr.decode('utf-8','replace')[-300:])
            probe=quiet_run([_tool('ffprobe'),'-v','error','-show_format','-show_streams','-of','json',str(temp)],capture_output=True,timeout=50,check=True)
            info=json.loads(probe.stdout);types={s.get('codec_type') for s in info['streams']}
            duration=float(info['format']['duration'])
            if types!={kind} or abs(duration-meta['duration_seconds'])>.15:raise MediaError('Track '+kind+' lệch timeline hoặc sai stream')
            # Never replace an existing derivative with a different file; create a version instead.
            if path.exists() and file_sha256(path)!=file_sha256(temp):
                import uuid
                path=path.with_name(path.stem+'_'+uuid.uuid4().hex[:8]+path.suffix)
            if not path.exists():os.replace(temp,path)
            result[kind]={'path':str(path),'sha256':file_sha256(path),'duration_seconds':duration}
        finally:temp.unlink(missing_ok=True)
    if file_sha256(source)!=digest:raise MediaError('Phim nguồn thay đổi trong lúc xuất')
    if progress:progress('Đã xuất bộ chỉnh sửa',2,2,'Video sạch và audio WAV')
    return result


def _stream_signature(path):
    p=quiet_run([_tool('ffprobe'),'-v','error','-show_streams','-show_data_hash','sha256','-of','json',str(path)],capture_output=True,timeout=50,check=True)
    fields=('codec_type','codec_name','profile','level','width','height','pix_fmt','sample_aspect_ratio','r_frame_rate','time_base','sample_rate','channels','channel_layout','extradata_hash','color_space','color_transfer','color_primaries')
    return [tuple(s.get(k) for k in fields) for s in json.loads(p.stdout)['streams']]


def concat_scenes(clips,output,aspect,progress=None,clip_durations=None):
    """Avoid the second encode if normalized streams are truly compatible.
    Otherwise normalize with source-preserving profile. Verify output before publish.
    """
    from .d_storage import check_output
    check_output(output)
    if not clips:raise MediaError('Không có cảnh')
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    if clip_durations is not None:clip_durations.clear()
    infos=[probe_media(c) for c in clips];sigs=[_stream_signature(c) for c in clips]
    if all(s==sigs[0] for s in sigs) and all(x['has_audio'] for x in infos):
        with tempfile.TemporaryDirectory(prefix='hungpv_concat_',dir=output.parent) as td:
            td=Path(td);lst=td/'concat.txt';dest=td/'film.mp4'
            # ffmpeg concat syntax escaping for arbitrary user paths including apostrophes.
            lst.write_text(''.join("file '"+Path(c).resolve().as_posix().replace("'","'\\''")+"'\n" for c in clips),encoding='utf-8')
            if progress:progress('Ghép cảnh không mã hóa lại',0,len(clips),'Stream copy')
            p=quiet_run([_tool('ffmpeg'),'-nostdin','-v','error','-y','-f','concat','-safe','0','-i',str(lst),'-map','0:v:0','-map','0:a:0','-c','copy','-movflags','+faststart',str(dest)],capture_output=True,timeout=3600)
            if not p.returncode:
                m=probe_media(dest);total=sum(x['duration_seconds'] for x in infos)
                if abs(m['duration_seconds']-total)<=max(.08,len(clips)*.05):
                    os.replace(dest,output)
                    if clip_durations is not None:clip_durations.extend(x['duration_seconds'] for x in infos)
                    if progress:progress('Ghép cảnh không mã hóa lại',len(clips),len(clips),'Hoàn tất')
                    return probe_media(output)
    return render_clips(clips,output,aspect,progress,clip_durations,live_progress=True)


def burn_subtitles(source,srt,lang):
    """Optional separate publishing version, source stays byte-identical."""
    if lang not in ('vi','en'):raise MediaError('Ngôn ngữ không hợp lệ')
    source=Path(source).resolve();srt=Path(srt).resolve();digest=file_sha256(source);meta=probe_media(source)
    dest=source.with_name(source.stem+'_SUB_'+lang.upper()+'_'+uuid.uuid4().hex[:8]+'.mp4')
    from .d_storage import check_output
    check_output(dest)
    with tempfile.TemporaryDirectory(prefix='hungpv_sub_',dir=source.parent) as td:
        td=Path(td);shutil.copyfile(srt,td/'captions.srt');tmp=td/'burn.mp4'
        vf="subtitles=captions.srt:force_style='MarginV=50'" if (meta.get('height') or 0)>(meta.get('width') or 0) else 'subtitles=captions.srt'
        proc=quiet_run([_tool('ffmpeg'),'-nostdin','-v','error','-y','-i',str(source),'-vf',vf,'-map','0:v:0','-map','0:a:0?','-c:v','libx264','-crf','18','-preset','veryfast','-threads','2','-c:a','copy','-movflags','+faststart',str(tmp)],cwd=td,capture_output=True,timeout=3600)
        if proc.returncode:raise MediaError('Gắn phụ đề: '+proc.stderr.decode('utf-8','replace')[-350:])
        m=probe_media(tmp)
        if abs(m['duration_seconds']-meta['duration_seconds'])>.15 or m['has_audio']!=meta['has_audio'] or file_sha256(source)!=digest:raise MediaError('Bản phụ đề lệch timeline hoặc nguồn thay đổi')
        os.replace(tmp,dest)
    return dest
