"""Actual local media evidence, never a fabricated artistic approval or automatic rerender."""
import hashlib,math,subprocess,shutil,re
from pathlib import Path
from .media import probe_media,file_sha256
from . import dialogue_r7 as dialogue,gpt_gateway_link as link

def inspect(shot,root,audio=None,model_path=None):
    path=Path(shot['media_path']);digest=file_sha256(path)
    link.require(digest==shot.get('media_hash'),'MEDIA_HASH_CHANGED')
    sid=shot['id'];link.require(re.fullmatch(r'[A-Za-z0-9_-]{1,120}',sid) is not None,'INVALID_SHOT_ID')
    prompt_hash=hashlib.sha256(shot['prompt'].encode()).hexdigest();out=Path(root)/sid/(digest+'_'+prompt_hash[:16]);out.mkdir(parents=True,exist_ok=True)
    meta=probe_media(path);duration=meta['duration_seconds'];link.require(math.isfinite(duration) and duration>0,'INVALID_DURATION')
    meta.pop('path',None);flags=[];frames=[];decode='NOT_TESTED';tool=shutil.which('ffmpeg')
    if tool:
        try:
            p=subprocess.run([tool,'-nostdin','-v','error','-xerror','-i',str(path),'-map','0:v:0','-map','0:a?','-f','null','-'],capture_output=True,timeout=180)
            decode='PASS' if p.returncode==0 else 'DECODE_FAILED';
        except subprocess.TimeoutExpired:decode='TIMEOUT'
        if decode=='PASS':
            for i,t in enumerate(sorted({0.,duration*.25,duration*.5,duration*.75,max(0.,duration-.15)})):
                name=f'frame_{i:02}.jpg';dst=out/name
                try:
                    p=subprocess.run([tool,'-nostdin','-v','error','-ss',str(t),'-i',str(path),'-frames:v','1','-vf','scale=640:-2','-y',str(dst)],capture_output=True,timeout=30)
                    if p.returncode==0 and dst.is_file() and dst.stat().st_size:frames.append({'requested_seconds':round(t,3),'file':name,'sha256':file_sha256(dst)})
                except subprocess.TimeoutExpired:pass
    if decode!='PASS':flags.append(decode)
    lines=dialogue.locked(shot)
    if audio and (audio.get('media_hash')!=digest or audio.get('prompt_hash')!=prompt_hash):audio=None;flags.append('STALE_AUDIO_REPORT')
    if audio is None and model_path and meta['has_audio'] and dialogue.strict(shot):
        try:audio=dialogue.analyze_video(shot,model_path)
        except Exception:flags.append('LOCAL_ASR_UNAVAILABLE')
    status='REVIEW_REQUIRED'
    if lines and not meta['has_audio'] and decode=='PASS':status='REGENERATE';flags.append('LOCKED_DIALOGUE_NO_AUDIO_STREAM')
    if lines and not audio:flags.append('ASR_NOT_AVAILABLE')
    if audio:
        flags.extend(audio.get('flags',[]))
        # Even identical transcript does not verify speaker, emotion or lip sync.
        if audio.get('asr_uncertain'):flags.append('ASR_UNCERTAIN')
    if len(frames)<2:flags.append('FRAME_EVIDENCE_INCOMPLETE')
    link.require(file_sha256(path)==digest,'MEDIA_CHANGED_DURING_QC')
    report={'schema':'HF16_CINEMA_QC_V1','shot_id':sid,'media_hash':digest,'prompt_hash':prompt_hash,'status':status,'technical':meta,'decode':decode,'flags':flags,'frames':frames,'audio':audio,'visual':'REVIEW_REQUIRED','continuity':'REVIEW_REQUIRED','note':'Actual local media evidence. Frame timestamps requested, not exact decoded PTS. No automatic approval or paid retry. Review adjacent videos and speaker/lip-sync before approval.'}
    link.save(out/'report.json',report);return report,out
