"""MEGA03: real local picture/mix projection; fake AI only."""
import shutil
from pathlib import Path
import pytest
from app import cp07_output_collector as collector,gpt_gateway_link as link,hf15_auto as auto
from app.cp07_unified_router import RouteError,digest
from test_cp07_postproduction_bridge import picture,Media,endpoint

def setup(tmp_path,picture):
    rec,_=picture
    dest=tmp_path/'hf12'/'P'/'drafts'/'E'/'render1'/'picture.mp4'
    dest.parent.mkdir(parents=True);shutil.copyfile(rec['picture'],dest)
    rec.update(picture=str(dest),project_id='P',episode='E',revision=1,
        editorial_engine='SCRIPT_FIRST_FINAL_EDITOR_V1',completion='DRAFT_REVIEWED',
        muse_review={'status':'PASS','issues':[]},cp07_post_review={'picture_sha256':rec['sha256'],'status':'REVIEW_PASS'},
        warnings=[],subtitles={},burned_subtitles={})
    ref=tmp_path/'fix01j'/'P'/'edit'/'E'/'1'/'draft_ref.json';link.save(ref,rec)
    return rec,ref

def test_verified_picture_and_missing_music(tmp_path,picture):
    rec,_=setup(tmp_path,picture)
    d=collector.film_delivery(tmp_path,'P','E',1,rec)
    assert d['primary']['path']==rec['picture'] and d['state']=='INTERNAL_PREVIEW_READY'
    assert d['approval']=='NOT_GRANTED' and d['sha256']==digest({k:v for k,v in d.items() if k!='sha256'})
    d=collector.film_delivery(tmp_path,'P','E',1,rec,music_requested=True)
    assert d['primary']['kind']=='PICTURE_DRAFT' and d['state']=='INTERNAL_PREVIEW_WITH_NOTES'
    assert 'MUSIC_MIX_UNAVAILABLE_KEEP_PICTURE' in d['notes']

def test_real_mixed_artifact_and_tamper_fallback(tmp_path,picture):
    rec,_=setup(tmp_path,picture);calls=[];m=Media()
    root=tmp_path/'hf16'/'P'/'post_pilot'/rec['sha256']
    mix,_=auto.mix_auto(rec,m,endpoint(tmp_path,calls),root)
    d=collector.film_delivery(tmp_path,'P','E',1,rec,music_requested=True)
    assert d['primary']['sha256']==mix['sha256'] and d['primary']['kind']=='MIXED_INTERNAL_PREVIEW'
    assert 'FINAL_MIX_REVIEW_MISSING' in d['notes'] and d['variants'][0]['path']==rec['picture']
    Path(mix['path']).write_bytes(b'tampered')
    d=collector.film_delivery(tmp_path,'P','E',1,rec,music_requested=True)
    assert d['primary']['path']==rec['picture']
    assert len(calls)==2 and len(m.calls)==1

def test_changed_scope_or_source_rejected(tmp_path,picture):
    rec,ref=setup(tmp_path,picture)
    with pytest.raises(RouteError,match='DRAFT_CHANGED'):
        collector.film_delivery(tmp_path,'P','E',2,rec)
    wrong=dict(rec,picture=str(tmp_path/'picture.mp4'));link.save(ref,wrong)
    with pytest.raises(RouteError,match='ARTIFACT_SCOPE'):
        collector.film_delivery(tmp_path,'P','E',1,wrong)
    link.save(ref,rec);Path(rec['picture']).write_bytes(b'tampered')
    with pytest.raises(RouteError,match='ARTIFACT_HASH'):
        collector.film_delivery(tmp_path,'P','E',1,rec)

def test_subtitle_failure_preserves_verified_picture(tmp_path,picture):
    rec,ref=setup(tmp_path,picture)
    rec['subtitles']={'vi':{'path':str(Path(rec['picture']).parent/'missing.srt'),'sha256':'a'*64}}
    link.save(ref,rec)
    d=collector.film_delivery(tmp_path,'P','E',1,rec)
    assert d['primary']['path']==rec['picture'] and d['subtitles']=={}
    assert 'SUBTITLE_UNVERIFIED_VI' in d['notes']
