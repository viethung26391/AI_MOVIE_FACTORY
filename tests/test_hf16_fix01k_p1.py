import json,shutil,subprocess
from pathlib import Path
from types import SimpleNamespace
import pytest
from app import hf16_fix01k_p1 as p, hf16_fix01j as j, hf12_director as d, hf15_render as fr
from app.media import file_sha256


def data(tmp):
    path=tmp/'source.mp4';path.write_bytes(b'fixture video');sha=file_sha256(path)
    sh={'id':'S','media_path':str(path),'media_hash':sha,'prompt':'locked','duration_sec':10,'scene_id':'C'}
    line={'dialogue_id':'D','speaker_char_id':'A','language':'vi-VN','text':'xin chao','subtitle_vi':'xin chao','subtitle_en':'hello'}
    asr={'media_hash':sha,'prompt_hash':p.dr.sha256(b'locked'),'expected':'xin chao','observed':'xin chao','flags':[],'segments':[{'text':'xin chao','start':1,'end':2}],'asr_uncertain':False}
    store=SimpleNamespace(path=tmp/'studio.db');att={'path':str(path),'sha256':sha,'shot_id':'S','duration_ms':10000}
    return store,sh,line,asr,att

class Muse:
    def __init__(self, audio='PASS', video='PASS', bad=False):self.calls=[];self.audio=audio;self.video=video;self.bad=bad
    def check(self):pass
    def run(self,path,prompt,mode,folder):
        self.calls.append((Path(path).suffix,prompt.splitlines()[0]));ctx=json.loads(prompt.splitlines()[-1]);audio=Path(path).suffix=='.wav';sha=ctx['sha256'] if audio else ctx['attachment_sha256']
        obj={'shot_id':'S','sha256':('bad' if self.bad else sha),'observations':[{'start_ms':0,'end_ms':10000,'observation':'fixture','confidence':'high'}],'speech_status':'VERIFIED','reason':'fixture'}
        if audio:obj.update(audio_status=self.audio,meaning_status='PRESERVED',speech_evidence='OBSERVED_AUDIO',speech=[{'dialogue_id':'D','speaker_id':'A','text':'xin chao','text_status':'EXACT','start_ms':1000,'end_ms':2000}])
        else:obj.update(visual_status=self.video)
        return json.dumps(obj),[]

def setup(tmp_path,monkeypatch):
    store,sh,line,asr,att=data(tmp_path)
    monkeypatch.setattr(p,'context',lambda *args:(att,[line],{'shot_id':'S','direction':{}}));monkeypatch.setattr(p,'probe_media',lambda _:dict(has_audio=True));wav=tmp_path/'source.wav';wav.write_bytes(b'wav fixture');monkeypatch.setattr(p,'extract_wav',lambda *args:(wav,file_sha256(wav)))
    return store,sh,asr

def test_default_smart_modes_and_invalid_settings(tmp_path):
    assert j.settings(tmp_path,'P')['qc_mode']=='DOUBLE';assert j.settings(tmp_path,'P')['unattended']
    j.configure(tmp_path,'P',{'qc_mode':'SMART'});assert j.settings(tmp_path,'P')['qc_mode']=='SMART'
    with pytest.raises(ValueError):j.configure(tmp_path,'P',{'qc_mode':'INVALID'})

def test_smart_pass_skips_wav_not_video(tmp_path,monkeypatch):
    store,sh,asr=setup(tmp_path,monkeypatch);m=Muse();r=p.review(store,'P',sh,asr,j.DEFAULT|{'qc_mode':'SMART'},m)
    assert m.calls==[('.mp4','FIX01K_P1_VIDEO_V1')];assert r['fix01k_p1']['decision']=='PASS'

def test_smart_fail_muse_pass_note(tmp_path,monkeypatch):
    store,sh,asr=setup(tmp_path,monkeypatch);asr.update(observed='xin chau',flags=['TRANSCRIPT_DIFF']);m=Muse();r=p.review(store,'P',sh,asr,j.DEFAULT|{'qc_mode':'SMART'},m)
    assert [x[0] for x in m.calls]==['.wav','.mp4'];assert r['fix01k_p1']['decision']==p.NOTE;assert r['fix01k_p1']['aligned_dialogue'][0]['start_ms']==1000

def test_double_always_wav_and_video(tmp_path,monkeypatch):
    store,sh,asr=setup(tmp_path,monkeypatch);m=Muse();r=p.review(store,'P',sh,asr,j.DEFAULT,m)
    assert [x[0] for x in m.calls]==['.wav','.mp4'];assert r['fix01k_p1']['decision']=='PASS'

def test_double_dispute_and_visual_fail_keeps_note(tmp_path,monkeypatch):
    store,sh,asr=setup(tmp_path,monkeypatch);asr.update(observed='wrong',flags=['TRANSCRIPT_DIFF']);m=Muse('REPAIR','REPAIR');r=p.review(store,'P',sh,asr,j.DEFAULT,m)
    assert [x[0] for x in m.calls]==['.wav','.wav','.mp4'];assert r['fix01k_p1']['decision']==p.NOTE;assert r['fix01k_p1']['aligned_dialogue'] is None
    with pytest.raises(ValueError):j.review_alignment([{'dialogue_id':'D'}],r,10)

def test_invalid_media_identity_never_waived(tmp_path,monkeypatch):
    store,sh,asr=setup(tmp_path,monkeypatch)
    with pytest.raises(ValueError,match='identity mismatch'):p.review(store,'P',sh,asr,j.DEFAULT,Muse(bad=True))

def test_unresolved_audio_can_only_use_full_source(tmp_path):
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':10000,'path':'src','scene_id':'C','locked_dialogue':[{'dialogue_id':'D'}],'aligned_dialogue':[],'uncertain_audio':True}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':4000,'shots':[sh],'p1_best_effort':True};plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':[p.full_clip(sh,'note')]}
    assert j.validate_edit(inv,plan)[2]==10000
    plan['clips'][0]['in_ms']=100
    with pytest.raises(ValueError):j.validate_edit(inv,plan)

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_real_wav_keeps_source(tmp_path):
    path=tmp_path/'test.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=size=96x128:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=24000','-t','1','-c:v','libx264','-threads','1','-c:a','aac',str(path)],check=True,timeout=30)
    h=file_sha256(path);wav,wh=p.extract_wav(path,tmp_path/'audio',h);assert wav.read_bytes()[:4]==b'RIFF';assert p.extract_wav(path,tmp_path/'audio',h)==(wav,wh);assert file_sha256(path)==h


def test_sync_only_explicit_and_batches_ready(tmp_path,monkeypatch):
    from copy import deepcopy
    base=[];staged={};shots={}
    for sid in ('S1','S2'):
        path=tmp_path/(sid+'.mp4');path.write_bytes(sid.encode());h=file_sha256(path);cand=tmp_path/(sid+'new.mp4');cand.write_bytes((sid+'new').encode());ch=file_sha256(cand)
        shots[sid]={'id':sid,'media_hash':h,'prompt':'locked','media_path':str(path)}
        base.append({'shot_id':sid,'sha256':h,'path':str(path),'duration_ms':10000,'scene_id':'C','locked_dialogue':[],'aligned_dialogue':[],'uncertain_audio':False})
        staged[sid]={'state':'READY','key':'J_'+sid,'identity':{'source_sha256':h,'prompt_hash':p.dr.sha256(b'locked')},'path':str(cand),'sha256':ch,'qc':{'aligned_dialogue':[]}}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':15000,'shots':base,'subtitles':'NONE','aspect':'9:16'}
    store=SimpleNamespace(path=tmp_path/'db',shot=lambda pid,sid:shots[sid]);monkeypatch.setattr(d,'inventory',lambda *args:deepcopy(inv));monkeypatch.setattr(p,'stage_state',lambda s,pid,sh:staged[sh['id']]);monkeypatch.setattr(p,'probe_media',lambda _:dict(duration_seconds=10))
    calls=[]
    def render(s,i,plan,mode):
        calls.append(plan);f=tmp_path/'newfilm.mp4';f.write_bytes(b'mocked render');return {'picture':str(f),'sha256':file_sha256(f),'warnings':[],'plan':plan,'subtitles':{}}
    monkeypatch.setattr(fr,'render',render);assert not calls;assert p.active_sync(store,'P','E') is None
    rec=p.sync_ready(store,'P','E');assert len(calls)==1 and len(rec['applied_keys'])==2;assert all(x['sha256']==staged[x['shot_id']]['sha256'] for x in calls[0]['clips']);assert all(file_sha256(x['path'])==x['sha256'] for x in base)
    assert p.sync_journal(store,'P','E')['state']=='COMMITTED'
    assert p.sync_status(store,'P','E')['action']=='OPEN_ACTIVE_VERSION'
    with pytest.raises(ValueError,match='Không có Shot mới'):p.sync_ready(store,'P','E')
    tx=p.sync_journal(store,'P','E');tx['state']='PREPARED';p.save(j.root(store.path.parent,'P')/'p1_sync'/'E'/'transaction.json',tx)
    with pytest.raises(ValueError,match='Đồng bộ trước chưa hoàn tất'):p.sync_ready(store,'P','E')
    tx=p.sync_journal(store,'P','E');tx['state']='RENDERED';tx['record']=rec;p.save(j.root(store.path.parent,'P')/'p1_sync'/'E'/'transaction.json',tx)
    recovered=p.recover_sync(store,'P','E');assert recovered['film']['sha256']==rec['film']['sha256'];assert p.sync_journal(store,'P','E')['state']=='COMMITTED'


def test_rank_ready_takes_is_hash_bound_and_non_mutating(tmp_path):
    source=tmp_path/'source.mp4';source.write_bytes(b'source');source_hash=file_sha256(source);prompt_hash=p.dr.sha256(b'locked')
    paths=[];candidates=[]
    for key,decision,video,audio,issues in [('J_B','PASS_WITH_NOTE','PASS','UNCERTAIN',['note']),('J_A','PASS','PASS','PASS',[])]:
        path=tmp_path/(key+'.mp4');path.write_bytes(key.encode());paths.append(path)
        candidates.append({'key':key,'state':'READY','identity':{'source_sha256':source_hash,'prompt_hash':prompt_hash},'path':str(path),'sha256':file_sha256(path),'qc':{'decision':decision,'video_check':video,'audio_check':audio,'issues':issues}})
    candidates.append({'key':'J_STALE','state':'READY','identity':{'source_sha256':'x','prompt_hash':prompt_hash},'path':str(paths[0]),'sha256':file_sha256(paths[0]),'qc':{'decision':'PASS','video_check':'PASS','audio_check':'PASS','issues':[]}})
    before=[dict(x) for x in candidates]
    result=p.rank_ready_takes(candidates,source_hash,prompt_hash)
    assert [x['key'] for x in result['candidates']]==['J_A','J_B']
    assert any(x['key']=='J_STALE' for x in result['rejected'])
    assert candidates==before and result['selection']=='USER_DECISION_REQUIRED'
