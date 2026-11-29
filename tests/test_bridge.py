from pathlib import Path
import sys
import json
import zipfile
import io
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.storage import Store
from app.bridge import export_request,import_result,create_result_zip
from app.contracts import load_zip,ContractError,make_zip
from app.media import render_clips,probe_media,MediaError
import subprocess
import shutil

@pytest.fixture
def db(tmp_path):
    s=Store(tmp_path/'test.sqlite')
    yield s
    s.close()

def make_valid_result(pid,req,rev,task):
    return {'project_id':pid,'request_id':req,'base_revision':rev,'task_type':task,
        'characters':[{'key':'kid','name':'Cậu bé','description':'Nhân vật 5 tuổi'}],
        'environments':[{'key':'home','name':'Sân nhà','description':'Sân vườn sáng'}],
        'scenes':[{'key':'sc1','episode_id':'S01E01','title':'Mở đầu','script':'Cậu bé gặp chú chó.',
                   'estimated_seconds':30,'character_keys':['kid'],'environment_key':'home',
                   'dialogues':[{'speaker_key':'kid','text':'Xin chào!','language':'vi-VN'}]}],
        'shots':[{'key':'sh1','scene_key':'sc1','prompt':'Cinematic 9:16 close-up of child from image_1. Use location image_2.',
                  'estimated_seconds':10,'character_keys':['kid'],'environment_key':'home'}]}

def test_zip_bridge_and_gate_rules(db,tmp_path):
    pid=db.create_project('Phim demo','Cậu bé và chú chó')
    req_zip=tmp_path/'REQUEST.zip'
    req=export_request(db,pid,'STORY_PACKAGE',req_zip)
    man,files=load_zip(req_zip,'REQUEST')
    assert man['request_id']==req
    result=make_valid_result(pid,req,man['base_revision'],'STORY_PACKAGE')
    target=tmp_path/'RESULT.zip'
    create_result_zip(target,result)
    prop=import_result(db,target)
    with pytest.raises(ContractError):import_result(db,target)
    assert db.scenes(pid)==[]
    applied=db.apply_proposal(pid,prop)
    assert applied=={'characters':1,'environments':1,'scenes':1,'shots':1}
    s=db.scenes(pid)[0];sh=db.shots(pid)[0]
    assert s['id']=='S01E01_SC001' and sh['id']=='S01E01_SC001_SH001'
    with pytest.raises(ValueError):db.approve(pid,s['id'],'B','not ready')
    db.approve(pid,s['id'],'A','approved script')
    with pytest.raises(ValueError):db.approve(pid,s['id'],'B','no Master')
    ch=db.characters(pid)[0];en=db.environments(pid)[0]
    ch_ref=tmp_path/'child.png'; ch_ref.write_bytes(b'test master reference')
    env_ref=tmp_path/'environment.png';env_ref.write_bytes(b'test environment reference')
    db.approve_master(pid,'characters',ch['id'],ch_ref)
    db.approve_master(pid,'environments',en['id'],env_ref)
    sb=tmp_path/'storyboard.pdf';sb.write_bytes(b'fake pdf storyboard in test')
    db.set_storyboard(pid,s['id'],sb)
    db.approve(pid,s['id'],'B','approved storyboard')
    assert db.gates(db.scene(pid,s['id']))['B']
    with pytest.raises(ValueError):db.approve(pid,s['id'],'C','missing rendered media')


def test_zip_rejects_traversal_and_checksum(db,tmp_path):
    z=tmp_path/'evil.zip'
    with zipfile.ZipFile(z,'w') as f:
        f.writestr('../evil.txt','bad');f.writestr('manifest.json','{}')
    with pytest.raises(ContractError):load_zip(z)
    pid=db.create_project('Demo','Idea')
    req=export_request(db,pid,'STORY_PACKAGE',tmp_path/'request.zip')
    package=tmp_path/'result.zip'
    create_result_zip(package,make_valid_result(pid,req,0,'STORY_PACKAGE'))
    with zipfile.ZipFile(package) as z:
        content={n:z.read(n) for n in z.namelist()}
    content['result.json']=b'{"evil":true}'
    bad=tmp_path/'corrupt.zip'
    with zipfile.ZipFile(bad,'w') as z:
        for n,c in content.items():z.writestr(n,c)
    with pytest.raises(ContractError):import_result(db,bad)


def test_stale_revision_block(db,tmp_path):
    pid=db.create_project('Demo','Idea')
    req=export_request(db,pid,'STORY_PACKAGE',tmp_path/'req.zip')
    result=make_valid_result(pid,req,0,'STORY_PACKAGE')
    file=tmp_path/'res.zip';create_result_zip(file,result)
    db.add_character(pid,'Another','')
    with pytest.raises(ContractError):import_result(db,file)


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')),reason='FFmpeg missing')
def test_media_render(tmp_path):
    src=tmp_path/'clip.mp4'
    subprocess.run(['ffmpeg','-loglevel','error','-y','-f','lavfi','-i','color=c=black:s=160x90:d=0.6',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True,timeout=30)
    out=tmp_path/'scene.mp4'
    m=render_clips([src,src],out,'9:16')
    assert m['height']>m['width'] and m['has_audio']
    assert m['duration_seconds']>1.0

@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')),reason='FFmpeg missing')
def test_full_manual_workflow_to_scene_c(db,tmp_path):
    """No live API: real ZIP / SQLite / approvals / ffmpeg through Gate C."""
    pid=db.create_project('Series offline','Kid and dog',mode='ANIMATED_REELS',aspect='9:16',target_sec=20)
    request=tmp_path/'REQUEST.zip';req=export_request(db,pid,'STORY_PACKAGE',request)
    result=make_valid_result(pid,req,0,'STORY_PACKAGE')
    response=tmp_path/'RESULT.zip';create_result_zip(response,result)
    prop=import_result(db,response);db.apply_proposal(pid,prop)
    s=db.scenes(pid)[0];shot=db.shots(pid)[0]
    db.approve(pid,s['id'],'A','I read the scene script')
    for table in ('characters','environments'):
        rec=(db.characters(pid) if table=='characters' else db.environments(pid))[0]
        ref=tmp_path/(rec['id']+'.png');ref.write_bytes(b'placeholder for reference asset')
        db.approve_master(pid,table,rec['id'],ref)
    board=tmp_path/'storyboard.png';board.write_bytes(b'test storyboard asset')
    db.set_storyboard(pid,s['id'],board)
    db.approve(pid,s['id'],'B','I reviewed the storyboard and reference')
    src=tmp_path/'shot.mp4'
    subprocess.run(['ffmpeg','-loglevel','error','-y','-f','lavfi','-i','color=c=blue:s=160x90:d=0.5',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True,timeout=30)
    db.set_shot_media(pid,shot['id'],src)
    db.mark_shot_qc(pid,shot['id'],True,'Manual QC reviewed offline test clip')
    dest=tmp_path/'scene.mp4'
    render_clips([src],dest,'9:16')
    db.set_scene_video(pid,s['id'],dest)
    db.approve(pid,s['id'],'C','I watched and heard the assembled scene')
    assert db.gates(db.scene(pid,s['id']))=={'A':True,'B':True,'C':True}
    db.revise_scene(pid,s['id'],'New version','Changed line',31)
    assert db.gates(db.scene(pid,s['id']))=={'A':False,'B':False,'C':False}
