import json,zipfile,shutil,subprocess
from pathlib import Path
import pytest
from app import native,package_guard,canvas_model,postproduction,diagnostics
from app.bridge import import_result
from app.contracts import ContractError
from app.media import file_sha256,probe_media,MediaError
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

def test_import_fix_explicit(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);p['scenes'][0]['episode_id']='EP01';out=write_package(tmp_path/'bad.zip',p,docs);h=file_sha256(out)
    with pytest.raises(ContractError,match='episode_id'):import_result(db,out)
    assert not db.proposals(pid)
    with pytest.raises(ContractError,match='dự án'):import_result(db,out,expected_pid='OTHER',repair_episode=True)
    prop=import_result(db,out,expected_pid=pid,repair_episode=True);assert file_sha256(out)==h
    db.apply_proposal(pid,prop);assert db.scenes(pid)[0]['episode_id']=='S01E01'
    assert any(e['kind']=='EPISODE_REPAIR' for e in db.events(pid));db.close()

def test_already_staged_repair(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs))
    row=db.one('SELECT data FROM proposals WHERE id=?',(prop,));data=json.loads(row['data']);data['scenes'][0]['episode_id']='EP01'
    with db.transaction():db.db.execute('UPDATE proposals SET data=? WHERE id=?',(json.dumps(data),prop))
    assert package_guard.repair_staged(db,pid,prop)[0]['new']=='S01E01'
    assert json.loads(db.one('SELECT data FROM proposals WHERE id=?',(prop,))['data'])['scenes'][0]['episode_id']=='EP01'
    package_guard.repair_staged(db,pid,prop,True);db.apply_proposal(pid,prop);assert db.scenes(pid)[0]['episode_id']=='S01E01';db.close()

def test_bad_episode_and_duration(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);p['scenes'][0]['episode_id']='EP02'
    with pytest.raises(ContractError):import_result(db,write_package(tmp_path/'x.zip',p,docs),repair_episode=True)
    p['scenes'][0]['episode_id']='S01E01';p['scenes'][0]['estimated_seconds']+=1
    with pytest.raises(ContractError,match='thời lượng'):import_result(db,write_package(tmp_path/'x.zip',p,docs))
    db.close()

def test_canvas_levels_and_edges(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    sc=db.scenes(pid)[0];sh=db.shots(pid)[0]
    for args in [(),('S01E01',),('S01E01',sc['id']),('S01E01',sc['id'],sh['id'])]:
        ns,es=canvas_model.graph(db,pid,*args);ids={x['id'] for x in ns};assert ids and all(a in ids and b in ids for a,b in es);assert set(canvas_model.layout(ns))==ids
    assert any(x['kind']=='slot' for x in ns);assert not canvas_model.ready_images(db,pid,10)
    db.approve(pid,sc['id'],'A','approved');assert canvas_model.ready_images(db,pid,1);db.close()

def test_subtitle_alignment():
    lines=[{'text':'Xin chào','subtitle_vi':'Xin chào'},{'text':'Tạm biệt','subtitle_vi':'Tạm biệt'}];report={'segments':[{'text':'Xin chào Tạm biệt','start':0,'end':3,'words':[{'word':w,'start':i*.5,'end':i*.5+.45} for i,w in enumerate(['Xin','chào','Tạm','biệt'])]}],'flags':[]}
    a=postproduction.align_dialogues(lines,report,3);assert a[0]['end_ms']==950 and a[1]['start_ms']==1000
    report['flags']=['TRANSCRIPT_DIFF'];assert pytest.raises(MediaError,postproduction.align_dialogues,lines,report,3)

def test_diagnostic_no_secrets(tmp_path):
    db,pid,t,p,docs=setup(tmp_path)
    with db.transaction():db._event(pid,'ERROR','HTTP 503 cookie=SECRET123')
    dest=diagnostics.export(db,pid,tmp_path/'diag.zip')
    with zipfile.ZipFile(dest) as z:
        assert b'SECRET123' not in z.read('events.json');assert b'HTTP_503' in z.read('events.json')
    db.close()

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg unavailable')
def test_real_media_frames_trim_mix(tmp_path):
    src=tmp_path/'video.mp4';audio=tmp_path/'audio.wav'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=size=96x96:rate=25:duration=1.2','-c:v','libx264','-threads','1',str(src)],check=True,timeout=20)
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=440:duration=0.5',str(audio)],check=True,timeout=20)
    frames=postproduction.frames(src,tmp_path/'frames');assert Path(frames['first']).is_file() and Path(frames['last']).is_file()
    out=tmp_path/'edit.mp4';r=postproduction.render_edit([{'path':str(src),'in':0,'out':.8}],[{'path':str(audio),'offset':.1,'volume':.3}],out,'1:1');assert r['has_audio'] and .7<r['duration_seconds']<1.0
    standard=tmp_path/'std.mp4';postproduction.standard_scene([{'id':'S','media_path':str(src),'media_hash':file_sha256(src)}],standard,'1:1');assert Path(str(standard)+'.timing.json').exists()
