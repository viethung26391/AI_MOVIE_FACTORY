import json,shutil,subprocess
from pathlib import Path
import pytest
from app import hf12_director as d
from app.media import file_sha256,probe_media


def sample():
    rows=[]
    for i in range(4):
        rows.append(dict(shot_id=str(i),scene_id='SC',sha256=str(i)*64,path=f'{i}.mp4',duration_ms=10000,locked_dialogue=[],aligned_dialogue=[],uncertain_audio=False))
    return dict(schema='HF12_EDIT_V1',project_id='P',episode='E',revision=4,target_ms=30000,aspect='9:16',subtitles='NONE',shots=rows)

def plan(inv):
    p=d.director_request(inv)['example']
    for c,b in zip(p['clips'],(8000,7000,8000,7000)):c.update(out_ms=b,reason='coverage')
    return p

def test_buffer_and_budget():
    assert d.duration_plan(30)['source_seconds']==40
    assert d.duration_plan(90)['source_seconds']==120
    assert d.duration_plan(60)['reserve_seconds']==20
    c=d.duration_plan(30);p={'scenes':[dict(key='s',episode_id='E')],'shots':[dict(scene_key='s',estimated_seconds=10)]*4}
    d.check_plan_budget(p,c)
    with pytest.raises(ValueError):d.check_plan_budget(dict(p,shots=p['shots']*2),c)

def test_edit_identity_and_timecode():
    inv=sample();p=plan(inv);clips,subs,total=d.validate_edit(inv,p);assert total==30000 and len(clips)==4
    p['clips'][0]['sha256']='changed'
    with pytest.raises(ValueError):d.validate_edit(inv,p)
    p=plan(inv);p['clips'][0]['out_ms']=5000
    with pytest.raises(ValueError):d.validate_edit(inv,p)

def test_dialogue_protection_and_uncertainty():
    inv=sample();inv['shots'][1].update(locked_dialogue=[{}],aligned_dialogue=[{'start_ms':800,'end_ms':6500,'subtitle_vi':'Chào','subtitle_en':'Hello'}]);p=plan(inv)
    _,subs,_=d.validate_edit(inv,p);assert subs[0]['start_ms']==8800
    inv['shots'][1]['aligned_dialogue'][0]['end_ms']=6950
    with pytest.raises(ValueError,match='thoại'):d.validate_edit(inv,p)
    inv['shots'][1]['uncertain_audio']=True
    with pytest.raises(ValueError,match='ASR'):d.validate_edit(inv,p)

def test_text_request_no_paths():
    req=d.director_request(sample());assert all('path' not in s for s in req['context']['shots']);assert 'do not' in req['instructions'].lower()

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_actual_proxy_trim_music(tmp_path):
    v=tmp_path/'source.mp4';m=tmp_path/'music.wav'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=160x240:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','3','-c:v','libx264','-threads','2','-c:a','aac',str(v)],check=True,timeout=30)
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=220:sample_rate=48000','-t','2',str(m)],check=True,timeout=30)
    sha=file_sha256(v);p=d.proxy(v,tmp_path/'proxy',max_bytes=1_000_000);assert p['source_sha256']==sha and p['chunks'][0]['bytes']<=1_000_000
    out=tmp_path/'trim.mp4';meta=d.pp.render_edit([{'path':str(v),'in':.5,'out':2.5}],[],out,'9:16');assert abs(meta['duration_seconds']-2)<.12
    rec=dict(picture=str(out),sha256=file_sha256(out),duration_ms=round(meta['duration_seconds']*1000));mixed=tmp_path/'mixed.mp4'
    r=d.mix_cues(rec,[dict(path=str(m),start_ms=200,end_ms=1500,volume=.2,rights_confirmed=True)],mixed)
    assert probe_media(mixed)['has_audio'] and abs(r['duration_ms']-rec['duration_ms'])<=120 and file_sha256(v)==sha
