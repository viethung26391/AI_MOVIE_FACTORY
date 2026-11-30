"""P3B2B1: read existing HF16 Cinema QC, never generate or approve media.
Only report metadata from the exact current shot/prompt and verified files.
Hashes establish byte identity, not authenticity or semantic continuity.
"""
import hashlib
import json
import math
import re
from pathlib import Path

SHA=re.compile(r'[0-9a-f]{64}')
ID=re.compile(r'[A-Za-z0-9_-]{1,120}')
FLAG=re.compile(r'[A-Z0-9_]{1,100}')
FRAME=re.compile(r'frame_[0-9]{2}\.jpg')
REPORT_MAX=2*1024*1024

def hash_file(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

class SnapshotMediaHashes:
    """Reuse full media hashes within ONE snapshot, never across snapshots.
    Fully rehash each successfully read file before returning the snapshot.
    Metadata is not evidence of unchanged content. Not atomic isolation.
    """
    def __init__(self):
        self._hashes={}

    def read(self,path):
        key=Path(path).absolute()
        if key not in self._hashes:self._hashes[key]=hash_file(key)
        return self._hashes[key]

    def verify(self):
        from .cp07_unified_router import RouteError
        for path,expected in self._hashes.items():
            try:actual=hash_file(path)
            except OSError as ex:raise RouteError('SERIES_EVIDENCE_CHANGED_DURING_SNAPSHOT') from ex
            if actual!=expected:raise RouteError('SERIES_EVIDENCE_CHANGED_DURING_SNAPSHOT')
        return True

def local_evidence(home,pid,shot,media_path,*,media_hash_reader=None):
    read_media=hash_file if media_hash_reader is None else media_hash_reader
    sha=shot['media_hash']
    prompt=hashlib.sha256(shot['prompt'].encode()).hexdigest()
    base={'source_sha256':sha,'prompt_sha256':prompt,
          'recorded_qc_status':shot['status'],'semantic_continuity':'NOT_VERIFIED',
          'approval':'NOT_GRANTED_BY_THIS_CHECK'}
    def state(s):return dict(base,state=s)
    if not media_path:return state('NO_SOURCE')
    if not isinstance(sha,str) or not SHA.fullmatch(sha):return state('SOURCE_HASH_MISSING_OR_INVALID')
    if not ID.fullmatch(pid) or not ID.fullmatch(shot['id']):return state('INVALID_SCOPE')
    try:
        root=(Path(home)/'hf16'/pid/'cinema_qc').resolve()
        folder=(root/shot['id']/(sha+'_'+prompt[:16])).resolve()
        report=(folder/'report.json').resolve()
        if not folder.is_relative_to(root) or not report.is_relative_to(folder):
            return state('REPORT_SCOPE_INVALID')
        if not report.is_file():return state('NO_CURRENT_REPORT')
        source=Path(media_path)
        if not source.is_file():return state('SOURCE_MISSING')
        if read_media(source)!=sha:return state('SOURCE_HASH_MISMATCH')
        with report.open('rb') as f:raw=f.read(REPORT_MAX+1)
        if len(raw)>REPORT_MAX:return state('REPORT_TOO_LARGE')
        r=json.loads(raw)
        if not isinstance(r,dict) or r.get('schema')!='HF16_CINEMA_QC_V1' or r.get('shot_id')!=shot['id'] or r.get('media_hash')!=sha or r.get('prompt_hash')!=prompt:
            return state('REPORT_IDENTITY_MISMATCH')
        t=r.get('technical');frames=r.get('frames');flags=r.get('flags')
        if not isinstance(t,dict) or not isinstance(frames,list) or len(frames)>5 or not isinstance(flags,list):
            return state('REPORT_SCHEMA_INVALID')
        duration=t.get('duration_seconds')
        if type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0 or type(t.get('has_audio')) is not bool:
            return state('REPORT_SCHEMA_INVALID')
        if r.get('decode') not in ('PASS','DECODE_FAILED','TIMEOUT','NOT_TESTED') or r.get('status') not in ('REVIEW_REQUIRED','REGENERATE'):
            return state('REPORT_SCHEMA_INVALID')
        seen=set();checked=[]
        for item in frames:
            if not isinstance(item,dict):return state('FRAME_SCHEMA_INVALID')
            name=item.get('file');h=item.get('sha256');sec=item.get('requested_seconds')
            if (not isinstance(name,str) or not FRAME.fullmatch(name) or name in seen
                or not isinstance(h,str) or not SHA.fullmatch(h) or type(sec) not in (int,float)
                or not math.isfinite(sec) or not 0<=sec<=duration+0.001):
                return state('FRAME_SCHEMA_INVALID')
            seen.add(name)
            path=(folder/name).resolve()
            if not path.is_relative_to(folder) or not path.is_file() or hash_file(path)!=h:
                return state('FRAME_HASH_MISMATCH')
            checked.append({'requested_seconds':sec,'frame_sha256':h})
        # Recheck the source and report after reading frame files. No raw path,
        # media bytes, unrestricted report fields or ASR internals leave here.
        if read_media(source)!=sha or hash_file(report)!=hashlib.sha256(raw).hexdigest():
            return state('EVIDENCE_CHANGED_DURING_READ')
        return dict(base,state='LOCAL_QC_FILE_IDENTITIES_VERIFIED',
                    report_sha256=hashlib.sha256(raw).hexdigest(),
                    recorded_review_status=r['status'],recorded_decode=r['decode'],
                    duration_seconds=duration,has_audio=t['has_audio'],
                    verified_frame_refs=checked,
                    technical_flags=[x for x in flags if isinstance(x,str) and FLAG.fullmatch(x)],
                    frame_time_basis='REQUESTED_NOT_EXACT_PTS')
    except (OSError,ValueError,TypeError,OverflowError):
        return state('EVIDENCE_UNREADABLE')
