import json,zipfile,copy
from pathlib import Path
import pytest
from app.storage import Store
from app import native,dialogue_r7 as d,github_docs
from app.bridge import import_result
from app.contracts import ContractError,make_zip,sha256
from app.media import file_sha256
from examples.create_demo_native_package import write_package
from examples.create_demo_r7_package import demo_r7
from hf09_registry_fixture import EXPECTED_PRODUCTION, assert_registry_rows

def setup(tmp,lang='vi-VN'):
    db=Store(tmp/'studio.db')
    try:
        pid=db.create_project('R7','Test',language=lang)
        req=tmp/'req.zip';native.export_request(db,pid,req,workflow='V7')
        with zipfile.ZipFile(req) as z:
            t=json.loads(z.read('task.json'))
            assert t['workflow_version']=='7.0' and t['dialogue_policy']['language']==lang
            assert 'context/voice_bible.json' in z.namelist()
            assert not any(x.startswith('workflow/skills/') for x in z.namelist())
            assert {x['repo'] for x in json.loads(z.read('context/github_sources.json'))}=={x['repo'] for x in github_docs.registry()}
            assert_registry_rows(github_docs.registry(),EXPECTED_PRODUCTION)
        p,docs=demo_r7(t)
        return db,pid,t,p,docs
    except BaseException:
        db.close()
        raise

@pytest.mark.parametrize('lang',['vi-VN','en-US','none'])
def test_full_import(tmp_path,lang):
    db,pid,t,p,docs=setup(tmp_path,lang)
    prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    sh=db.shots(pid)[0];assert d.strict(sh)
    assert len(d.locked(sh))==(0 if lang=='none' else 1)
    assert 'DIALOGUE LOCK' in d.prompt_for(sh)
    if lang!='none':assert d.voice_profiles(db,pid)
    db.close()

@pytest.mark.parametrize('mut',['rate','timing','missing_line','language','missing_review','policy','old_workflow','fake_sub','overlap','no_voice'])
def test_invalid(tmp_path,mut):
    db,pid,t,p,docs=setup(tmp_path);line=p['scenes'][0]['dialogues'][0]
    if mut=='rate':line['units_per_second']=100
    if mut=='timing':line['shot_end_ms']=500
    if mut=='missing_line':p['shots'][0]['prompt']='Unrelated prompt'
    if mut=='language':line['language']='en-US'
    if mut=='missing_review':p.pop('dialogue_review')
    if mut=='policy':p['dialogue_policy']={'language':'en-US'}
    if mut=='old_workflow':p.pop('workflow_version')
    if mut=='fake_sub':line['start_ms']=0
    if mut=='overlap':
        other=copy.deepcopy(line);other['dialogue_id']='D002';p['scenes'][0]['dialogues'].append(other);p['shots'][0]['audio']['dialogue_ids'].append('D002')
    if mut=='no_voice':p['characters'][0].pop('voice_profile')
    with pytest.raises(ContractError):import_result(db,write_package(tmp_path/'result.zip',p,docs))
    assert not db.proposals(pid);db.close()

def test_qc_estimates():
    l=[{'text':'Wait for me.','language':'en-US','shot_start_ms':500,'shot_end_ms':6500,'pause_ms':0}]
    r=d.compare(l,[{'start':1,'end':2,'text':'Wait'}],8,'en');assert 'TRANSCRIPT_DIFF' in r['flags'] and 'SHORT_SPEECH_ESTIMATE' in r['flags']
    r=d.compare(l,[{'start':.5,'end':6.5,'text':'Wait for me!'}],8,'en');assert not r['flags'] and r['status']=='TEXT_MATCH_REVIEW_REQUIRED'
    assert d.compare([], [{'start':0,'end':1,'text':'Hello'}],8,'en')['flags']==['TRANSCRIPT_DIFF','UNEXPECTED_SPEECH']

def test_repair_preserves_media_and_dialogue(tmp_path,monkeypatch):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    sh=db.shots(pid)[0];sid=sh['id'];video=tmp_path/'old.mp4';video.write_bytes(b'unit test placeholder; not a real video');db.set_shot_media(pid,sid,video,file_sha256(video));db.mark_shot_qc(pid,sid,False,'missing dialogue')
    j=db.save_job(pid,sid,'AUTO_POOL');db.update_job(j,'DOWNLOADED',media_path=str(video))
    monkeypatch.setattr(d.shutil,'which',lambda _:None)
    req=tmp_path/'repair_req.zip';rid=d.export_repair(db,pid,sid,req,'Test only')
    with zipfile.ZipFile(req) as z:task=json.loads(z.read('task.json'))
    result=task|{'new_prompt':sh['prompt']+' Prioritize speech.','reason':'Reduce competing action'}
    out=tmp_path/'repair.zip';make_zip(out,task|{'package_type':'REPAIR_RESULT'},{'repair.json':result})
    d.apply_repair(db,pid,out);new=db.shot(pid,sid);assert video.exists() and new['status']=='PLANNED' and new['media_path']=='' and d.locked(new)==d.locked(sh)
    assert db.one('SELECT status FROM muse_jobs WHERE id=?',(j,))['status']=='ARCHIVED_REPAIR'
    assert db.one('SELECT old_media FROM r7_repairs WHERE request_id=?',(rid,))['old_media']==str(video)
    with pytest.raises(ContractError):d.apply_repair(db,pid,out)
    db.close()

def test_cached_docs_link_only(tmp_path):
    f=github_docs.cached_docs(tmp_path);assert list(f)==['context/github_sources.json'];assert all(x['status']=='LINK_ONLY' for x in f['context/github_sources.json'])

def test_cache_original_hash_verification(tmp_path):
    entry=github_docs.registry()[0];repo=entry['repo'];commit='a'*40;parent=tmp_path/repo.replace('/','__');root=parent/commit;root.mkdir(parents=True)
    (parent/'current.txt').write_text(commit)
    a=b'Example test documentation';lic=b'Test license fixture, not upstream';(root/'SKILL.md').write_bytes(a);(root/'LICENSE.txt').write_bytes(lic)
    (root/'SOURCE.json').write_text(json.dumps({'repo':repo,'commit':commit,'license':'MIT','files':{'SKILL.md':sha256(a),'LICENSE.txt':sha256(lic)},'status':'ORIGINAL_TEXT_PARTIAL'}))
    f=github_docs.cached_docs(tmp_path);assert f['github_skills/'+repo.replace('/','__')+'/SKILL.md']==a
    (root/'SKILL.md').write_bytes(b'tamper');f=github_docs.cached_docs(tmp_path);assert 'github_skills/'+repo.replace('/','__')+'/SKILL.md' not in f

def test_real_silent_video_no_audio(tmp_path):
    import subprocess,shutil
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):pytest.skip('FFmpeg not installed')
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop)
    sh=db.shots(pid)[0];f=tmp_path/'silence.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=size=96x96:rate=10:duration=1','-c:v','libx264','-threads','1',str(f)],check=True,timeout=20)
    db.set_shot_media(pid,sh['id'],f,file_sha256(f));sh=db.shot(pid,sh['id']);r=d.analyze_video(sh,'');assert 'NO_AUDIO' in r['flags'] and r['status']=='NEEDS_REVIEW'
    d.record(db,pid,sh['id'],r);assert d.report_for(db,pid,sh)==r
    db.close()
