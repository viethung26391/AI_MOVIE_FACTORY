"""C3C1: snapshot hash reuse and exact linear optional packing."""
import json
import os
from collections import Counter
import pytest
from app import cp07_series_evidence as ev,cp07_series_memory as mem
from app.cp07_unified_router import RouteError
from app.cp07_adaptive_capsule import size
from test_cp07_series_memory import series
from test_cp07_series_observed import observed,sha

def test_combined_qc_hashes_media_twice_per_snapshot(tmp_path,observed,monkeypatch):
    db,pid,shot,src,pic,ref,r=observed
    ph=r['prompt_hash']
    folder=tmp_path/'hf16'/pid/'cinema_qc'/shot/(sha(src)+'_'+ph[:16])
    folder.mkdir(parents=True)
    frame=folder/'frame_00.jpg';frame.write_bytes(b'synthetic frame')
    report={'schema':'HF16_CINEMA_QC_V1','shot_id':shot,'media_hash':sha(src),'prompt_hash':ph,
            'status':'REVIEW_REQUIRED','decode':'PASS','technical':{'duration_seconds':10.,'has_audio':True},
            'flags':[],'frames':[{'file':frame.name,'sha256':sha(frame),'requested_seconds':0.}]}
    (folder/'report.json').write_text(json.dumps(report),encoding='utf-8')
    counts=Counter();original=ev.hash_file
    def counted(path):
        counts[path.resolve()]+=1
        return original(path)
    monkeypatch.setattr(ev,'hash_file',counted)
    source=mem.snapshot(db.path,pid,evidence_home=tmp_path,evidence_episode_ids=['S01E01'])
    ep=source['episodes']['S01E01'];sh=ep['scenes'][0]['shots'][0]
    assert sh['actual_local_evidence']['state']=='LOCAL_QC_FILE_IDENTITIES_VERIFIED'
    assert sh['recorded_muse_evidence']['state']=='RECORDED_MUSE_OBSERVATIONS_SOURCE_MATCHED'
    assert ep['recorded_cp06_evidence']['state']=='RECORDED_CP06_REVIEW_SOURCE_MATCHED'
    assert counts[src.resolve()]==2 and counts[pic.resolve()]==2
    again=mem.snapshot(db.path,pid,evidence_home=tmp_path,evidence_episode_ids=['S01E01'])
    assert again==source and counts[src.resolve()]==4 and counts[pic.resolve()]==4

def test_hash_cache_detects_same_size_same_mtime_change(tmp_path):
    p=tmp_path/'video.mp4';p.write_bytes(b'1234')
    t=p.stat();h=ev.SnapshotMediaHashes();first=h.read(p)
    p.write_bytes(b'4321');os.utime(p,ns=(t.st_atime_ns,t.st_mtime_ns))
    assert h.read(p)==first
    with pytest.raises(RouteError,match='CHANGED_DURING_SNAPSHOT'):h.verify()
    fresh=ev.SnapshotMediaHashes()
    assert fresh.read(p)!=first and fresh.verify()

def test_hash_cache_detects_deleted_file(tmp_path):
    p=tmp_path/'video.mp4';p.write_bytes(b'1234')
    h=ev.SnapshotMediaHashes();h.read(p);p.unlink()
    with pytest.raises(RouteError,match='CHANGED_DURING_SNAPSHOT'):h.verify()

def test_optional_selection_matches_full_serialization(series):
    db,pid,_=series;s=mem.snapshot(db.path,pid);ep='S01E80'
    base,r0=mem.capsule(s,ep,optional_budget_bytes=0)
    initial=size(base)
    for budget in (0,1,2000,10000,256000):
        selected=set(r0['required_episode_ids'])
        for k in sorted(set(s['episodes'])-selected,reverse=True):
            trial=selected|{k}
            candidate=dict(base,episode_records=[s['episodes'][x] for x in sorted(trial)])
            if size(candidate)<=initial+budget:selected=trial
        body,r=mem.capsule(s,ep,optional_budget_bytes=budget)
        assert body==dict(base,episode_records=[s['episodes'][x] for x in sorted(selected)])
        assert r['body_bytes']==size(body)

def test_optional_selection_serializes_full_body_only_twice(series,monkeypatch):
    db,pid,_=series;s=mem.snapshot(db.path,pid);counts=Counter()
    def counted(obj):
        counts['body' if isinstance(obj,dict) and 'episode_records' in obj else 'unit']+=1
        return size(obj)
    monkeypatch.setattr(mem,'size',counted)
    body,r=mem.capsule(s,'S01E80',optional_budget_bytes=256000)
    assert len(body['episode_records'])==80
    assert counts['body']==2 and counts['unit']==78
    assert r['body_bytes']==size(body)
