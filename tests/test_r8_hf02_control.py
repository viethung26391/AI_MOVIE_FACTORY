import json, zipfile, shutil, subprocess
from pathlib import Path
import pytest
from app import production_control as c, r8_engine as r, native
from app.production import inspect_production_zip
from app.checklist_registry import CATALOG
from app.media import export_editing_tracks,file_sha256,probe_media
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup
from test_r8_engine import make,FakeMuse


def test_identity_exact_and_historical_label(tmp_path):
    db,pid=make(tmp_path)
    a=db.add_login_profile('Muse Anh','http://127.0.0.1:8001','test')
    db.set_login_status(a,'OK','acct-1')
    j=db.save_job(pid,'test','AUTO_POOL','image')
    c.bind_identity(db,j,{'gateway_raw':{'email':'not-evidence'}})
    assert not c.identity(db,j)['profile_id']
    c.bind_identity(db,j,{'gateway_raw':{'account_id':'acct-1'}})
    assert c.identity(db,j)['profile_label']=='Muse Anh'
    with db.transaction():db.db.execute('UPDATE muse_login_profiles SET label=? WHERE id=?',('Muse new',a))
    assert c.identity(db,j)['current_label']=='Muse new'
    assert c.identity(db,j)['profile_label']=='Muse Anh'
    with pytest.raises(ValueError):c.bind_identity(db,j,{'gateway_raw':{'accountId':'acct-2'}})
    db.close()


def test_import_collects_multiple_faults_without_mutation(tmp_path):
    db,pid,task,plan,docs=setup(tmp_path)
    plan['shots'][0]['estimated_seconds']=7;plan['shots'][0]['camera']='';plan['shots'][0]['lighting']=''
    path=write_package(tmp_path/'bad.zip',plan,docs);rows=[]
    with pytest.raises(ValueError):inspect_production_zip(path,audit=lambda m,p,j:rows.extend(c.audit_plan(db,pid,m,p,j)))
    failed={x['code'] for x in rows if x['status']=='FAIL'}
    assert {'F04','F05','F_camera','F_lighting'}<=failed
    assert not db.proposals(pid) and not db.scenes(pid)
    out=c.report_zip(db,pid,rows,'REJECTED',file_sha256(path),'validation failed')
    with zipfile.ZipFile(out) as z:
        report=json.loads(z.read('IMPORT_REPORT.json'))
        assert len(CATALOG)==len(report['checklist'])==109
        assert next(x for x in report['checklist'] if x['code']=='C01')['status']=='NOT_VERIFIED'
    db.close()


def test_import_valid_independent_checks(tmp_path):
    db,pid,task,plan,docs=setup(tmp_path);path=write_package(tmp_path/'good.zip',plan,docs);rows=[]
    inspect_production_zip(path,audit=lambda m,p,j:rows.extend(c.audit_plan(db,pid,m,p,j)))
    assert not [x for x in rows if x['status']=='FAIL'],rows
    db.close()


def test_offscope_known_job_download_no_resubmit(tmp_path):
    db,pid=make(tmp_path);other=db.create_project('other','other')
    oid=db.add_character(other,'Old','description');jid=db.save_job(other,oid,'AUTO_POOL','image')
    db.update_job(jid,'completed',provider_jobid='task_mock_9',asset_id='/v1/media/task_mock_9')
    client=FakeMuse();engine=r.Engine(db,tmp_path,pid,'','master',client,capacity=1)
    moved,waiting,errs=engine.collect(set())
    assert moved and db.one('SELECT status FROM muse_jobs WHERE id=?',(jid,))['status']=='DOWNLOADED'
    assert not client.calls and db.assets(other,'character',oid)
    assert not db.assets(pid,'character',oid)
    db.close()


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='requires FFmpeg')
def test_separate_tracks_real_ffmpeg(tmp_path):
    src=tmp_path/'film.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x128:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','2','-c:v','libx264','-threads','1','-c:a','aac',str(src)],check=True)
    digest=file_sha256(src);out=export_editing_tracks(src)
    assert set(out)=={'video','audio'} and not probe_media(out['video']['path'])['has_audio']
    assert file_sha256(src)==digest
    assert all(abs(x['duration_seconds']-2)<.15 for x in out.values())
    assert export_editing_tracks(src)==out
