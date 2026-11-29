import json,shutil,subprocess
from pathlib import Path
import pytest
from app import hf14_policy as h, r8_engine as r, native,pro_master as pm
from app.media import file_sha256
from app import hf12_director as d
from test_r8_engine import FakeMuse,make,pump,approve
from test_hf12_director import sample,plan


def test_preferences_scope(tmp_path):
    url='http://127.0.0.1:18610';token='test-key-not-real'
    p=tmp_path/'policy.json';h.write(p,{'scope':h.muse_scope(url,token),'confirmed':True,'reference':True})
    assert token not in p.read_text();assert h.restore_muse(h.read(p),url,token)==(True,True)
    assert h.restore_muse(h.read(p),url,'changed')==(False,False)
    assert h.restore_muse(h.read(p),'http://127.0.0.1:9999',token)==(False,False)
    assert h.restore_muse({'confirmed':True},url,'')==(False,False)
    assert h.DEFAULT_MODEL=='gpt-6-astra' and h.DEFAULT_EFFORT=='high'


def test_screenplay_hash_bound(tmp_path):
    db,pid=make(tmp_path)
    row=next(x for x in db.proposals(pid) if x['status']=='APPLIED');prop=row['id']
    content,sha,status=h.screenplay(db,pid,prop);assert content and status=='APPLIED'
    assert not h.script_approval(db,pid)
    h.write(tmp_path/'hf14'/pid/'script_review.json',{'proposal':prop,'sha256':sha});assert h.script_approval(db,pid)
    h.write(tmp_path/'hf14'/pid/'script_review.json',{'proposal':prop,'sha256':'0'*64});assert not h.script_approval(db,pid)
    db.close()


def test_batch_only_selected_unlocked(tmp_path):
    db,pid=make(tmp_path);cl=FakeMuse()
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE';approve(db,pid)
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE'
    slots=[s for s in native.rows(db,pid) if pm.is_sheet(s)];ids=[s['slot_id'] for s in slots[:2]];before={s['slot_id']:len(pm.candidates(db,pid,s)) for s in slots}
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True,regen_owner=ids))[0]=='COMPLETE'
    for s in slots:assert len(pm.candidates(db,pid,s))==before[s['slot_id']]+int(s['slot_id'] in ids)
    assert len(cl.calls)==8
    for j in db.jobs(pid):assert (tmp_path/'hf14'/pid/'job_evidence'/(j['id']+'.json')).is_file()
    db.close()


def test_prompt_contract():
    x=h.sheet_prompt('pro_character_expression','original')
    assert x.startswith('original') and 'SIX' in x and '2-row by 3-column' in x
    assert h.sheet_prompt('master','original')=='original'


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_real_ffmpeg_40_to_30(tmp_path):
    inv=sample()
    for i,s in enumerate(inv['shots']):
        p=tmp_path/f'{i}.mp4';subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=160x240:rate=24','-f','lavfi','-i',f'sine=frequency={220+i*80}:sample_rate=48000','-t','10','-c:v','libx264','-threads','2','-c:a','aac',str(p)],check=True,timeout=45)
        s.update(path=str(p),sha256=file_sha256(p))
    clips,_,total=d.validate_edit(inv,plan(inv));assert total==30000
    out=tmp_path/'out.mp4';meta=d.pp.render_edit(clips,[],out,'9:16');assert abs(meta['duration_seconds']-30)<.2
    assert all(file_sha256(s['path'])==s['sha256'] for s in inv['shots'])


def test_draft_inventory(tmp_path):
    root=tmp_path/'hf12'/'P'/'drafts'/'E'/'abc';root.mkdir(parents=True);pic=root/'picture.mp4';pic.write_bytes(b'fake fixture only')
    h.write(root/'draft.json',dict(project_id='P',episode='E',schema='HF12_DRAFT_V1',picture=str(pic),sha256=file_sha256(pic),revision=1,duration_ms=30000))
    m=root/'music_1.mp4';m.write_bytes(b'fixture');h.write(m.with_suffix('.json'),dict(path=str(m),sha256=file_sha256(m),picture_sha256=file_sha256(pic),duration_ms=30000))
    assert len(h.draft_versions(tmp_path,'P','E'))==2
    assert not h.draft_versions(tmp_path,'P','OTHER')
