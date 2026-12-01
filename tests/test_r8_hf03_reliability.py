import json, shutil, subprocess, zipfile
from pathlib import Path
import pytest
from app import r8_engine as r, production_control as c, dialogue_r7 as d, diagnostics
from app.media import file_sha256, probe_media, render_clips, concat_scenes, burn_subtitles
from app.production import inspect_production_zip
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup
from test_r8_engine import FakeMuse, make, approve, pump


def test_budget_counts_across_fresh_engine(tmp_path):
    db,pid=make(tmp_path);cl=FakeMuse();e=r.Engine(db,tmp_path,pid,'','master',cl,budget=1)
    assert pump(e)[0]=='BLOCKED';assert len(cl.calls)==1
    e=r.Engine(db,tmp_path,pid,'','master',cl,budget=1)
    assert e.state['paid_submits']==1 and pump(e)[0]=='BLOCKED' and len(cl.calls)==1
    db.close()


def test_identity_conflict_preserves_remote_id_and_status(tmp_path):
    db,pid=make(tmp_path);p=db.add_login_profile('Muse A','http://127.0.0.1:8001','test');db.set_login_status(p,'OK','acct1')
    jid=db.save_job(pid,'test','AUTO_POOL','image');e=r.Engine(db,tmp_path,pid,'','master',FakeMuse())
    e.update_remote(jid,{'jobid':'remote_1','status':'running','gateway_raw':{'account_id':'acct1'}})
    e.update_remote(jid,{'jobid':'remote_1','status':'completed','gateway_raw':{'account_id':'acct2'},'result':{'assets':[{'type':'image','assetId':'/v1/media/remote_1'}]}})
    j=db.one('SELECT * FROM muse_jobs WHERE id=?',(jid,));assert j['provider_jobid']=='remote_1' and j['status']=='completed'
    assert 'MÂU THUẪN' in c.identity(db,jid)['profile_label'];assert not c.identity(db,jid)['profile_id'];db.close()


def test_original_zip_and_revision_diff(tmp_path):
    db,pid,task,plan,docs=setup(tmp_path);plan['shots'][0]['camera']='';bad=write_package(tmp_path/'bad.zip',plan,docs)
    rows=[]
    with pytest.raises(ValueError):inspect_production_zip(bad,audit=lambda m,p,j:rows.extend(c.audit_plan(db,pid,m,p,j)))
    report=c.report_zip(db,pid,rows,'REJECTED',file_sha256(bad),'bad camera',source_path=bad)
    with zipfile.ZipFile(report) as z:
        assert z.read('ORIGINAL_RESULT.zip')==Path(bad).read_bytes();assert z.read('ORIGINAL_REQUEST.zip')==(tmp_path/'req.zip').read_bytes()
    plan['shots'][0]['camera']={'shot_size':'medium'};good=write_package(tmp_path/'good.zip',plan,docs);rows=[]
    inspect_production_zip(good,audit=lambda m,p,j:rows.extend(c.audit_plan(db,pid,m,p,j)))
    report=c.report_zip(db,pid,rows,'APPLIED',file_sha256(good),source_path=good)
    with zipfile.ZipFile(report) as z:
        data=json.loads(z.read('IMPORT_REPORT.json'));assert '$.shots[0].camera' in data['revision_comparison']['changed_json_paths'];assert len(data['checklist'])==109
        assert 'F_camera' in data['revision_comparison']['no_longer_reported_failed']
    assert not db.proposals(pid);db.close()


def test_corrupt_original_is_not_embedded(tmp_path):
    db,pid=make(tmp_path);bad=tmp_path/'bad.zip';bad.write_bytes(b'not archive')
    rep=c.report_zip(db,pid,[],'REJECTED',file_sha256(bad),source_path=bad)
    with zipfile.ZipFile(rep) as z:assert 'ORIGINAL_RESULT.zip' not in z.namelist()
    db.close()


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_source_resolution_concat_and_burn(tmp_path):
    src=tmp_path/'clip.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=1920x1080:r=30','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-threads','2','-c:a','aac',str(src)],check=True)
    sc=tmp_path/'scene.mp4';m=render_clips([src],sc,'16:9');assert (m['width'],m['height'],m['fps'])==(1920,1080,'30/1')
    film=tmp_path/'film.mp4';ds=[];logs=[];m=concat_scenes([sc,sc],film,'16:9',lambda *a:logs.append(a),ds)
    assert any('không mã hóa lại' in a[0] for a in logs);assert abs(m['duration_seconds']-sum(ds))<.15
    srt=tmp_path/'vi.srt';srt.write_text('1\n00:00:00,100 --> 00:00:00,800\nKhoan đã!\n',encoding='utf-8');h=file_sha256(film)
    # libass is optional on real systems; this test exercises it when present.
    filters=subprocess.run(['ffmpeg','-filters'],capture_output=True,text=True).stdout
    if ' subtitles ' in filters:
        burn=burn_subtitles(film,srt,'vi');assert probe_media(burn)['has_audio'] and file_sha256(film)==h


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_repair_missing_derivatives_without_muse_or_rerender(tmp_path,monkeypatch):
    db,pid=make(tmp_path);clip=tmp_path/'fixture.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=144x256:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','8','-c:v','libx264','-threads','1','-c:a','aac',str(clip)],check=True)
    cl=FakeMuse(clip);assert pump(r.Engine(db,tmp_path,pid,'','master',cl))[0]=='COMPLETE';approve(db,pid)
    def asr(sh,model):
        rr=d.compare(d.locked(sh),[{'start':.5,'end':7.5,'text':d.locked(sh)[0]['text']}],8,'vi',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()));return rr
    monkeypatch.setattr(d,'analyze_video',asr)
    assert pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True))[0]=='COMPLETE'
    rec=r.verify_film(db,tmp_path,pid,'S01E01');digest=rec['sha256'];calls=len(cl.calls);Path(rec['subtitles']['vi']['path']).unlink();Path(rec['editing_tracks']['audio']['path']).unlink()
    assert r.verify_film(db,tmp_path,pid,'S01E01')['warnings']
    assert pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True))[0]=='COMPLETE'
    new=r.verify_film(db,tmp_path,pid,'S01E01');assert new['sha256']==digest and new['path']==rec['path'] and not new['warnings'] and len(cl.calls)==calls;db.close()


def test_profile_filtered_diagnostic(tmp_path):
    db,pid=make(tmp_path)
    a=db.add_login_profile('=Muse A','http://127.0.0.1:8001','test');db.set_login_status(a,'OK','a')
    b=db.add_login_profile('Muse B','http://127.0.0.1:8002','test');db.set_login_status(b,'OK','b')
    for p in ('a','b'):
        j=db.save_job(pid,p,'AUTO_POOL','image');c.bind_identity(db,j,{'gateway_raw':{'account_id':p}});c.event(db,pid,'run','MUSE_STATUS',p,j)
    out=diagnostics.export(db,pid,tmp_path/'report.zip',profile_id=a)
    with zipfile.ZipFile(out) as z:
        assert len(json.loads(z.read('jobs.json')))==1;assert len(json.loads(z.read('production_timeline.json')))==1;assert "'=Muse A" in z.read('muse_jobs.csv').decode('utf-8-sig')
    db.close()


def test_asr_worker_process_failure_then_restarts(tmp_path):
    from app.asr_worker import ASRWorker
    worker=ASRWorker(timeout=10)
    try:
        for _ in range(2):
            worker.start()  # must truly launch, not accept a spawn failure as PASS
            assert worker.process.pid is not None
            with pytest.raises(RuntimeError):worker.analyze({'media_path':str(tmp_path/'nonexistent.mp4')},'')
            assert worker.process is None and worker.conn is None
    finally:worker.close()


def test_ffmpeg_watchdog_kills_stalled_owned_process(monkeypatch):
    import sys, time, subprocess
    from app.media import _run_render, MediaError
    actual=subprocess.Popen;children=[]
    def launch(args,*a,**kw):
        child=actual([sys.executable,'-c','import time; time.sleep(30)'],*a,**kw);children.append(child);return child
    monkeypatch.setattr(subprocess,'Popen',launch)
    t=time.monotonic()
    with pytest.raises(MediaError,match='không có tiến triển'):_run_render(['unused'],1,stall_seconds=.2,wall_seconds=2)
    assert time.monotonic()-t<5 and children[0].poll() is not None


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_two_scene_four_shot_full_pipeline(tmp_path,monkeypatch):
    import copy
    from app.bridge import import_result
    db,pid,task,plan,docs=setup(tmp_path)
    scene=copy.deepcopy(plan['scenes'][0]);shot=copy.deepcopy(plan['shots'][0]);slotlist=copy.deepcopy(plan['asset_slots']);jobs=copy.deepcopy(docs['production/image_jobs.json']['jobs']);board=copy.deepcopy(docs['production/storyboard_plan.json']['scenes'][0])
    for scene_ix in range(2):
        if scene_ix:
            sc=copy.deepcopy(scene);sc['key']='scene_two';sc['storyboard_asset_key']='board_two';sc['dialogues']=[];sc['title']='Second scene';plan['scenes'].append(sc)
            b=copy.deepcopy(board);b.update(scene_key='scene_two',storyboard_asset_key='board_two',panels=[]);docs['production/storyboard_plan.json']['scenes'].append(b)
            sl=next(copy.deepcopy(x) for x in slotlist if x['role']=='storyboard');sl.update(asset_key='board_two',owner_key='scene_two');plan['asset_slots'].append(sl)
            jo=next(copy.deepcopy(x) for x in jobs if x['role']=='storyboard');jo.update(job_key='job_board_two',output_asset_key='board_two',owner_key='scene_two');docs['production/image_jobs.json']['jobs'].append(jo)
        sc=plan['scenes'][scene_ix];b=docs['production/storyboard_plan.json']['scenes'][scene_ix];sc['estimated_seconds']=16
        for shot_ix in range(2):
            if scene_ix==0 and shot_ix==0:continue
            key=f'shot_{scene_ix}_{shot_ix}';frame=f'frame_{scene_ix}_{shot_ix}';did=f'D{scene_ix}{shot_ix}2'
            sh=copy.deepcopy(shot);sh.update(key=key,scene_key=sc['key'],first_keyframe_asset_key=frame,reference_asset_keys=[frame,'mai_master','shop_master']);sh['audio']['dialogue_ids']=[did];plan['shots'].append(sh)
            line=copy.deepcopy(scene['dialogues'][0]);line['dialogue_id']=did;sc['dialogues'].append(line)
            sl=next(copy.deepcopy(x) for x in slotlist if x['role']=='first_keyframe');sl.update(asset_key=frame,owner_key=key);plan['asset_slots'].append(sl)
            jo=next(copy.deepcopy(x) for x in jobs if x['role']=='first_keyframe');jo.update(job_key='job_'+frame,output_asset_key=frame,owner_key=key);docs['production/image_jobs.json']['jobs'].append(jo)
            panel=copy.deepcopy(board['panels'][0]);panel.update(shot_key=key,first_keyframe_asset_key=frame);b['panels'].append(panel)
    db.apply_proposal(pid,import_result(db,write_package(tmp_path/'four.zip',plan,docs)))
    clip=tmp_path/'clip.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=144x256:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','8','-c:v','libx264','-threads','1','-c:a','aac',str(clip)],check=True)
    cl=FakeMuse(clip);assert pump(r.Engine(db,tmp_path,pid,'','master',cl))[0]=='COMPLETE';approve(db,pid)
    def asr(sh,model):
        rr=d.compare(d.locked(sh),[{'start':.5,'end':7.5,'text':d.locked(sh)[0]['text']}],8,'vi',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()));return rr
    monkeypatch.setattr(d,'analyze_video',asr)
    state,errors=pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True),limit=150);assert state=='COMPLETE',errors
    rec=r.verify_film(db,tmp_path,pid,'S01E01');assert not rec['warnings'];assert len(rec['signature'])==2;assert abs(probe_media(rec['path'])['duration_seconds']-32)<.4
    assert len(cl.calls)==12
    for v in rec['subtitles'].values():assert Path(v['path']).read_text(encoding='utf-8-sig').count('-->')==4
    db.close()


def test_asr_failed_spawn_preserves_cause_and_closes_pipes(monkeypatch):
    from app import asr_worker as a
    import multiprocessing as mp
    ctx=mp.get_context("spawn")
    real=ctx.Process
    processes=[]
    def factory(*args,**kw):
        p=real(*args,**kw)
        processes.append(p)
        def fail():
            raise FileNotFoundError("synthetic CreateProcess failure")
        p.start=fail
        return p
    monkeypatch.setattr(ctx,"Process",factory)
    monkeypatch.setattr(a.mp,"get_context",lambda _:ctx)
    worker=a.ASRWorker()
    for _ in range(2):
        with pytest.raises(RuntimeError,match="ASR_WORKER_START_FAILED") as err:
            worker.analyze({}, "")
        assert isinstance(err.value.__cause__,FileNotFoundError)
        assert worker.conn is None and worker.process is None
    assert len(processes)==2
    worker.close()
