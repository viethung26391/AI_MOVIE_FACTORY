"""Explicit human disposition. Automatic ASR report is never rewritten."""
import json,math
from . import dialogue_r7,native
from .media import probe_media,file_sha256
from .contracts import sha256

REVIEW_FLAGS={'SHORT_SPEECH_ESTIMATE','TRANSCRIPT_DIFF','LANGUAGE_UNCERTAIN_OR_WRONG','UNEXPECTED_SPEECH'}

def review_allowed(report):
    if not isinstance(report,dict) or not report:return False
    flags=report.get('flags')
    if not isinstance(flags,list) or any(not isinstance(x,str) for x in flags):return False
    # Text discrepancy can be overridden only if ASR was explicitly uncertain.
    if not set(flags)<=REVIEW_FLAGS:return False
    if set(flags)-{'SHORT_SPEECH_ESTIMATE'} and report.get('asr_uncertain') is not True:return False
    return True

def manual_accept(store,pid,sid,expected_hash,note):
    sh=store.shot(pid,sid)
    if not sh or not dialogue_r7.strict(sh) or not note.strip():raise ValueError('Cần Shot V7 và lý do duyệt')
    if sh['status']=='QC_PASS':raise ValueError('Shot đã đủ điều kiện QC; không duyệt trùng')
    if not sh['media_path'] or not expected_hash or sh['media_hash']!=expected_hash or file_sha256(sh['media_path'])!=expected_hash:raise ValueError('Video nguồn đã thay đổi')
    if dialogue_r7.unresolved(store,pid,sid):raise ValueError('Shot còn Job chưa giải quyết')
    report=dialogue_r7.report_for(store,pid,sh)
    if not review_allowed(report):raise ValueError('QC thiếu bằng chứng hoặc có lỗi thực sự; không thể duyệt ngoại lệ')
    meta=probe_media(sh['media_path']);duration=meta['duration_seconds']
    if not math.isfinite(duration) or duration<=0 or abs(duration-sh['duration_sec'])>max(.65,sh['duration_sec']*.12):raise ValueError('Thời lượng video lỗi; không thể duyệt ngoại lệ')
    if dialogue_r7.locked(sh) and not meta['has_audio']:raise ValueError('Thiếu audio bắt buộc')
    native.shot_assets(store,pid,sh)
    # Preserve original ASR verdict. QC_PASS is the existing downstream eligibility status;
    # qc_note and separate event distinguish the human disposition from automatic technical pass.
    info={'shot_id':sid,'media_sha256':expected_hash,'prompt_sha256':sha256(sh['prompt'].encode()),'asr_flags':report['flags'],'asr_uncertain':bool(report.get('asr_uncertain')),'reason':note[:1000],'decision':'HUMAN_ACCEPTED'}
    with store.transaction():
        cur=store.db.execute('UPDATE shots SET status=?,qc_note=? WHERE project_id=? AND id=? AND media_hash=? AND prompt=?',('QC_PASS','HF11 DUYỆT THỦ CÔNG — QC gốc giữ nguyên; '+note[:500],pid,sid,expected_hash,sh['prompt']))
        if cur.rowcount!=1:raise ValueError('Shot đã đổi khi duyệt')
        store.db.execute('UPDATE scenes SET video_rev=video_rev+1,c_rev=NULL WHERE project_id=? AND id=?',(pid,sh['scene_id']))
        store._event(pid,'HF11_HUMAN_QC',json.dumps(info,ensure_ascii=False))
        store._bump(pid,'SHOT_QC_HUMAN',sid)
