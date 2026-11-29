import base64, io, json, shutil, subprocess, threading
from pathlib import Path
import pytest
from PIL import Image
from app import r8_engine as r, native, dialogue_r7 as d, providers
from app.storage import Store
from app.bridge import import_result
from app.media import file_sha256
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

class FakeMuse:
    """A deterministic test double. No HTTP. Actual generated test image & MP4 fixture only."""
    def __init__(self,clip=None):self.calls=[];self.clip=clip;self.n=0
    def _result(self,kind,kwargs):
        self.n+=1;self.calls.append((kind,kwargs));t='task_mock_'+str(self.n)
        return {'jobid':t,'status':'completed','result':{'assets':[{'type':kind,'assetId':'/v1/media/'+t}]}}
    def image(self,prompt,**kwargs):return self._result('image',kwargs)
    def video(self,prompt,**kwargs):return self._result('video',kwargs)
    def download(self,url,path,kind):
        if kind=='image':Image.new('RGB',(160,240),(int(url.rsplit('_',1)[-1])%255,100,190)).save(path)
        else:shutil.copyfile(self.clip,path)
        return str(path)
    def job(self,*a):raise AssertionError('No pending mock jobs')

def make(tmp,lang='vi-VN'):
    db,pid,t,p,docs=setup(tmp,lang);db.apply_proposal(pid,import_result(db,write_package(tmp/'res.zip',p,docs)));return db,pid

def pump(e,limit=100):
    for _ in range(limit):
        e.poll_at.clear();state,err=e.step()
        if state in ('COMPLETE','BLOCKED'):return state,err
    raise AssertionError('did not finish')

def approve(db,pid):
    for slot in native.rows(db,pid):
        if slot['role']=='master' and not native.get_slot(db,pid,slot['slot_id'])['selected_asset_id']:
            cand=db.one('SELECT asset_id FROM native_attempts WHERE slot_id=?',(slot['slot_id'],));native.select_candidate(db,pid,slot['slot_id'],cand['asset_id'])

def test_master_only_reuse(tmp_path):
    db,pid=make(tmp_path);client=FakeMuse();e=r.Engine(db,tmp_path,pid,'','master',client)
    assert pump(e)[0]=='COMPLETE';assert len(client.calls)==2;assert all(s['role']=='master' or not s['selected_asset_id'] for s in native.rows(db,pid));assert all(x['status']!='APPROVED' for x in db.characters(pid)+db.environments(pid))
    approve(db,pid);hashes=[(s['slot_id'],s['selected_asset_id']) for s in native.rows(db,pid) if s['role']=='master']
    e=r.Engine(db,tmp_path,pid,'','master',client);assert pump(e)[0]=='COMPLETE';assert len(client.calls)==2;assert hashes==[(s['slot_id'],s['selected_asset_id']) for s in native.rows(db,pid) if s['role']=='master'];db.close()

def test_unknown_never_retry_and_local_error_recover(tmp_path):
    db,pid=make(tmp_path);slots=[s for s in native.rows(db,pid) if s['role']=='master'];s=slots[0];j=db.save_job(pid,s['slot_id'],'AUTO_POOL','image');db.update_job(j,'UNKNOWN',error='timeout')
    with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(j,pid,s['slot_id'],'{}',''))
    cl=FakeMuse();e=r.Engine(db,tmp_path,pid,'','master',cl,capacity=2);state,errs=pump(e);assert state=='BLOCKED';assert len(cl.calls)==1;assert db.one('SELECT status FROM muse_jobs WHERE id=?',(j,))['status']=='UNKNOWN';assert len(e.jobs(s['slot_id']))==1
    db.update_job(j,'UNKNOWN',error='Reference phải là JPG, PNG hoặc WEBP');e=r.Engine(db,tmp_path,pid,'','master',cl,capacity=2);assert pump(e)[0]=='COMPLETE';assert len(cl.calls)==2;assert db.one('SELECT status FROM muse_jobs WHERE id=?',(j,))['status']=='failed';db.close()

def test_pause_and_budget(tmp_path):
    db,pid=make(tmp_path);cl=FakeMuse();stop=threading.Event();stop.set();e=r.Engine(db,tmp_path,pid,'','master',cl,stop=stop,budget=2);assert e.run()['status']=='PAUSED';assert not cl.calls
    e=r.Engine(db,tmp_path,pid,'','master',cl,budget=1);state,errs=pump(e);assert state=='BLOCKED';assert len(cl.calls)==1;assert e.state['paid_submits']==1;assert 'ngân sách' in ' '.join(errs);db.close()

def test_ref_real_format_and_corrupt_never_sent(tmp_path,monkeypatch):
    p=tmp_path/'photo.unknown';Image.new('RGB',(128,128),'red').save(p,format='BMP');digest=file_sha256(p);uri=providers._inline_image(p);head,body=uri.split(',');assert head=='data:image/jpeg;base64';assert Image.open(io.BytesIO(base64.b64decode(body))).format=='JPEG';assert file_sha256(p)==digest
    q=tmp_path/'wrong.jpg';Image.new('RGB',(128,128),'green').save(q,format='PNG');assert providers._inline_image(q).startswith('data:image/png;');calls=[];monkeypatch.setattr('requests.Session.request',lambda *a,**kw:calls.append(a));q.write_bytes(b'bad data');
    with pytest.raises(providers.ReferenceErrorBeforeSend):providers.MuseClient('test').image('test',references=[q])
    assert not calls

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
@pytest.mark.parametrize('professional',[False,True])
def test_full_pipeline_actual_ffmpeg_mock_muse(tmp_path,monkeypatch,professional):
    db,pid=make(tmp_path);clip=tmp_path/'fixture.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x224:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','8','-c:v','libx264','-threads','1','-c:a','aac',str(clip)],check=True)
    cl=FakeMuse(clip);assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=professional))[0]=='COMPLETE';approve(db,pid)
    if professional:
        from app import pro_master
        assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE'
        for s in native.rows(db,pid):
            if pro_master.is_sheet(s):pro_master.approve(db,pid,s['slot_id'],pro_master.candidates(db,pid,s)[0]['asset_id'])
    def asr(sh,model):
        lines=d.locked(sh);seg=[{'start':.5,'end':7.5,'text':lines[0]['text']}];rr=d.compare(lines,seg,8,'vi',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()));return rr
    monkeypatch.setattr(d,'analyze_video',asr)
    e=r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,professional=professional);state,errors=pump(e);assert state=='COMPLETE',errors
    record=r.verify_film(db,tmp_path,pid,'S01E01');assert record and not record['approved'];assert not record['warnings'],record['warnings'];assert record['subtitles'];assert len(cl.calls)==(9 if professional else 5)
    assert pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,professional=professional))[0]=='COMPLETE';assert len(cl.calls)==(9 if professional else 5)
    assert db.shots(pid)[0]['qc_note'].startswith('R8 kỹ thuật tự động');db.close()
