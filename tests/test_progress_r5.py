"""R5 progress: durable, measurable, scoped and never invent Muse percentages."""
from __future__ import annotations
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.progress import units_percent, remote_percent, project_milestones
from app.storage import Store
from app.production import inspect_production_zip
from test_production_v4 import new_project, make_pkg


def test_percent_is_only_from_measured_data():
    assert units_percent(3,12)==25
    assert units_percent(0,12)==0
    assert units_percent(12,12)==100
    for a,b in ((1,0),(13,12),(-1,5),(1,None),(float('nan'),100)):
        assert units_percent(a,b) is None
    assert remote_percent({'status':'processing'}) is None
    assert remote_percent({'status':'processing','progress':0.42}) is None  # ambiguous field; never guess
    assert remote_percent({'status':'processing','gateway_raw':{'progress_percent':'41%'}})==41
    assert remote_percent({'percentage':125}) is None


def test_progress_persists_and_restart_does_not_claim_running(tmp_path):
    db=tmp_path/'studio.db'
    store=Store(db)
    pid=store.create_project('Xuyen khong','Concept story')
    running=store.start_progress(pid,'ZIP_IMPORT','Import ZIP','request_01')
    waiting=store.start_progress(pid,'MUSE_SUBMIT','Muse video','shot_01')
    store.set_progress(running,'Kiểm tra 5/10 file',state='RUNNING',done=5,total=10)
    store.set_progress(waiting,'Đang tạo video, Muse chưa trả %',state='WAITING_REMOTE',clear_percent=True)
    assert store.one('SELECT percent FROM workflow_progress WHERE work_id=?',(running,))['percent']==50
    assert store.one('SELECT percent FROM workflow_progress WHERE work_id=?',(waiting,))['percent'] is None
    store.close()
    store=Store(db)
    r=store.one('SELECT * FROM workflow_progress WHERE work_id=?',(running,))
    assert r['state']=='INTERRUPTED' and r['percent'] is None
    assert store.one('SELECT state FROM workflow_progress WHERE work_id=?',(waiting,))['state']=='WAITING_REMOTE'
    store.close()


def test_stage_change_clears_old_percentage(tmp_path):
    store=Store(tmp_path/'db.sqlite')
    pid=store.create_project('T','Long concept')
    work=store.start_progress(pid,'MUSE_DOWNLOAD','Tải video','shot')
    store.set_progress(work,'Tải video',state='RUNNING',done=500,total=1000)
    assert store.one('SELECT percent FROM workflow_progress WHERE work_id=?',(work,))['percent']==50
    store.set_progress(work,'Muse tạo video, đang chờ phản hồi',state='WAITING_REMOTE',clear_percent=True)
    assert store.one('SELECT percent FROM workflow_progress WHERE work_id=?',(work,))['percent'] is None
    store.set_progress(work,'Đã tải thành công',state='DONE')
    assert store.one('SELECT percent FROM workflow_progress WHERE work_id=?',(work,))['percent']==100
    store.close()


def test_milestones_count_approvals_not_fake_runtime(tmp_path):
    store=Store(tmp_path/'studio.db')
    pid=store.create_project('A','Idea for the movie')
    assert project_milestones(store,pid)['percent'] is None
    cid=store.add_character(pid,'Hero','Description')
    assert project_milestones(store,pid)=={'done':0,'total':1,'percent':0,
        'detail':'0/1 mốc đã duyệt/QC (không phải % thời gian thực)'}
    store.close()


def test_zip_validator_reports_counted_files_and_images(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        z,_=make_pkg(tmp_path,pid,rid,0)
        updates=[]
        manifest,plan=inspect_production_zip(z,progress=lambda stage,done,total,detail: updates.append((stage,done,total)))
        file_updates=[u for u in updates if u[0]=='Kiểm tra ZIP và SHA-256']
        image_updates=[u for u in updates if u[0]=='Xác minh ảnh tham chiếu']
        assert len(file_updates)==len(manifest['files'])+1
        assert file_updates[-1][1]==file_updates[-1][2]
        assert len(image_updates)==len(plan['assets'])
        assert image_updates[-1][1]==image_updates[-1][2]
    finally:store.close()


def test_import_reports_saved_file_counts(tmp_path):
    from app.bridge import import_result
    store,pid,rid=new_project(tmp_path)
    z,_=make_pkg(tmp_path,pid,rid,0)
    updates=[]
    prop=import_result(store,z,progress=lambda stage,done,total,detail:updates.append((stage,done,total)))
    assert prop.startswith('PROP_')
    extract=[u for u in updates if u[0]=='Trích xuất ảnh/tài liệu']
    assert extract and extract[-1][1]==extract[-1][2]
    store.close()


def test_progress_does_not_cross_project(tmp_path):
    store=Store(tmp_path/'database.db')
    a=store.create_project('Project A','Some story A')
    b=store.create_project('Project B','Some story B')
    wid=store.start_progress(a,'MUSE_IMAGE','Image','character_1',account_id='MUSE_01')
    store.set_progress(wid,'Gateway accepted',state='WAITING_REMOTE',detail='No percent available')
    assert store.progress_rows(b)==[]
    assert store.progress_rows(a)[0]['account_id']=='MUSE_01'
    result=store.delete_project(a,tmp_path/'backups')
    assert Path(result['database_backup']).is_file()
    assert not store.one('SELECT * FROM workflow_progress WHERE work_id=?',(wid,))
    assert store.project(b)
    store.close()


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='Need local FFmpeg')
def test_render_reports_per_clip_progress_without_predicting_duration(tmp_path):
    from app.media import render_clips
    a=tmp_path/'in.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=160x90:r=25:d=1',
                    '-c:v','libx264','-pix_fmt','yuv420p',str(a)],check=True,timeout=30)
    steps=[]
    out=tmp_path/'out.mp4'
    info=render_clips([str(a)],out,aspect='16:9',progress=lambda step,done,total,detail:steps.append((step,done,total)))
    assert info['duration_seconds']>0
    assert steps[0][1:]==(1,2)
    assert steps[-1][1:]==(2,2)
    assert out.exists()


def test_progress_log_redacts_credentials(tmp_path):
    store=Store(tmp_path/'studio.db')
    pid=store.create_project('Film','Log example')
    wid=store.start_progress(pid,'MUSE_LOGIN','Login','profile')
    store.set_progress(wid,stage='Proxy checking',state='FAILED',
                       detail='password=long-secret-123 token=abcDEF1234 http://joe:pwfoo@proxy.example:8000')
    data=store.one('SELECT detail FROM workflow_progress WHERE work_id=?',(wid,))['detail']
    assert 'long-secret' not in data and 'abcDEF1234' not in data and 'pwfoo' not in data
    assert '[REDACTED]' in data
    store.close()
