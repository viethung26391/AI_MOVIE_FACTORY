import json, pathlib, shutil, subprocess, threading, time
from types import SimpleNamespace
import pytest
from app import hf16_fix01l as l, hf16_fix01j as j, hf16_fix01k_p1 as p, hf15_auto as a
from app.media import file_sha256

def test_partial_two_models_same_identity():
    rows=[{'dialogue_id':'D1','text':'Ai sai ngươi hành thích trẫm','language':'vi-VN'}, {'dialogue_id':'D2','text':'Khoan! Thần còn chưa biết mình mặc gì!','language':'vi-VN'}]
    actual='ai sai người hành thức trẫm khoan thần còn chưa biết mình mặc gì'.split()
    def model(name,shift):
        words=[]
        for i,w in enumerate(actual):
            start=i*.3 if i<6 else (5.1+shift if i==6 else 6.5+(i-7)*.2)
            words.append({'word':w,'start':start,'end':start+.15,'probability':.99})
        return {'media_hash':'hash','prompt_hash':'prompt','asr_model':name,'segments':[{'words':words}],'flags':['TRANSCRIPT_DIFF']}
    r={'media_hash':'hash','prompt_hash':'prompt','asr_reports':[model('a',-2.3),model('b',0)]}
    result=l.partial_alignment(rows,r,10)
    assert len(result)==1 and result[0]['dialogue_id']=='D2' and result[0]['text']=='Thần còn chưa biết mình mặc gì' and result[0]['subtitle_en']==''
    r['asr_reports'][1]['media_hash']='different';assert l.partial_alignment(rows,r,10)==[]

def test_partial_subtitle_cannot_authorize_cut():
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':10000,'path':'src','scene_id':'C','locked_dialogue':[{'dialogue_id':'D1'},{'dialogue_id':'D2'}],'aligned_dialogue':[{'dialogue_id':'D2','start_ms':5000,'end_ms':8000,'evidence':'LOCAL_CROSS_ASR_DRAFT','subtitle_vi':'x'}],'uncertain_audio':True}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':4000,'shots':[sh],'p1_best_effort':True}
    plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':[p.full_clip(sh,'note')]}
    assert j.validate_edit(inv,plan)[1][0]['start_ms']==5000
    plan['clips'][0]['in_ms']=100
    with pytest.raises(ValueError):j.validate_edit(inv,plan)

def test_parallel_blind_audio_and_video(tmp_path,monkeypatch):
    path=tmp_path/'video.mp4';path.write_bytes(b'fixture');sha=file_sha256(path);wav=tmp_path/'source.wav';wav.write_bytes(b'fixture wav');wh=file_sha256(wav)
    sh={'id':'S','media_path':str(path),'media_hash':sha,'prompt':'locked','duration_sec':10,'scene_id':'C'};att={'shot_id':'S','sha256':sha,'path':str(path),'duration_ms':10000};line={'dialogue_id':'D','text':'hello world','speaker_char_id':'A','language':'en-US'}
    report={'media_hash':sha,'prompt_hash':p.dr.sha256(b'locked'),'observed':'hello world','segments':[{'text':'hello world','start':1,'end':2}],'flags':[]};ctx={'shot_id':'S','duration_ms':10000,'locked_dialogue':[line],'direction':{}}
    class Client:
        def fork(self):return Client()
        session=SimpleNamespace(close=lambda:None)
    barrier=threading.Barrier(2);seen=[]
    def fake(self,path,prompt,mode,folder):
        c=json.loads(prompt.splitlines()[-1]);audio=pathlib.Path(path).suffix=='.wav';seen.append(c);barrier.wait(timeout=3)
        obj={'shot_id':'S','sha256':c.get('sha256',c.get('attachment_sha256')),'observations':[{'start_ms':0,'end_ms':10000,'observation':'fixture','confidence':'high'}],'speech_status':'VERIFIED'}
        if audio:
            assert 'locked_dialogue' not in c and 'hello world' not in prompt
            obj.update(audio_status='PASS',meaning_status='UNCERTAIN',speech_evidence='OBSERVED_AUDIO',speech=[{'text':'hello world','start_ms':1000,'end_ms':2000}])
        else:obj['visual_status']='PASS'
        return json.dumps(obj),[]
    monkeypatch.setattr(a.MuseTransport,'run',fake);monkeypatch.setattr(a.MuseTransport,'check',lambda self:None)
    monkeypatch.setattr(p,'extract_wav',lambda *args:(wav,wh));monkeypatch.setattr('app.media.probe_media',lambda _:dict(has_audio=True));monkeypatch.setattr(l,'voice_targets',lambda *args:{});monkeypatch.setattr(l,'pitch_evidence',lambda *args:{'status':'UNCERTAIN','rows':[]})
    store=SimpleNamespace(path=tmp_path/'db');r=l.review_fresh(store,'P',sh,report,j.DEFAULT,a.MuseTransport(Client()),lambda x:None,att,[line],ctx,tmp_path/'qc')
    assert len(seen)==2 and r['fix01k_p1']['decision']=='PASS'

def test_pitch_real_sine(tmp_path):
    pytest.importorskip('parselmouth');import wave,struct,math
    path=tmp_path/'tone.wav';rate=16000
    with wave.open(str(path),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(rate);f.writeframes(b''.join(struct.pack('<h',round(12000*math.sin(2*math.pi*155*i/rate))) for i in range(rate)))
    result=l.pitch_evidence(path,[{'dialogue_id':'D','speaker_char_id':'A','start_ms':100,'end_ms':900}],{'A':{'f0_target_hz':155,'f0_range_hz':[115,225]}})
    assert result['status']=='MEASURED' and abs(result['rows'][0]['median_hz']-155)<2
