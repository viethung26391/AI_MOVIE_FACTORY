import json,shutil,subprocess,threading
from pathlib import Path
from types import SimpleNamespace
import pytest
from app import hf16_fix01j as j,hf15_render as fr,postproduction as pp,hf12_director as d,hf15_auto as a
from app.media import file_sha256,probe_media

def test_tolerance_uses_edit_distance_not_sequence_matcher():
    a='Ai sai ngươi hành thích trẫm? Khoan! Thần còn chưa biết mình mặc gì!'
    b='Ai sai người hành thức trẩm? Khoan, thần còn chưa biết mình mặc gì.'
    x=j.metrics(a,b);assert x['reference_units']==14 and x['edits']==3 and x['wer_percent']==pytest.approx(300/14)
    assert j.metrics('Hi, WORLD!','hi world')['wer_percent']==0
    assert j.metrics('No','No no no')['wer_percent']==200

def test_configuration_scoped_and_invalid_not_saved(tmp_path):
    assert j.settings(tmp_path,'P')['vi']==15 and not j.settings(tmp_path,'P')['enabled']
    j.configure(tmp_path,'P',{'enabled':True,'vi':25});assert j.settings(tmp_path,'P')['vi']==25
    with pytest.raises(ValueError):j.configure(tmp_path,'P',{'vi':51})
    assert j.settings(tmp_path,'P')['vi']==25 and j.settings(tmp_path,'Q')['vi']==15
    with pytest.raises(ValueError):j.root(tmp_path,'../bad')

def test_expansion_not_rounded_down_and_no_legacy_mutation(tmp_path):
    s=SimpleNamespace(path=tmp_path/'studio.db',project=lambda p:{'target_sec':31})
    d.configure(s,'P',100);assert d.planning_contract(s,'P')['source_seconds']==70
    j.configure(tmp_path,'P',{'enabled':True});c=d.planning_contract(s,'P')
    assert c['source_shot_count']==8 and c['source_seconds']==80 and c['final_range_seconds']==[31,62]
    plan={'scenes':[{'key':'C','episode_id':'E'}],'shots':[{'scene_key':'C','estimated_seconds':10} for _ in range(8)]};d.check_plan_budget(plan,c)
    with pytest.raises(ValueError):d.check_plan_budget(dict(plan,shots=plan['shots'][:-1]),c)

def fixture():
    line={'dialogue_id':'L','speaker_char_id':'A','language':'vi-VN','text':'ai sai ngươi hành thích trẫm','subtitle_vi':'Ai sai ngươi hành thích trẫm?','subtitle_en':'Who sent you?'}
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':10000}
    obj={'shot_id':'S','sha256':'a'*64,'visual_status':'PASS','speech_status':'VERIFIED','meaning_status':'PRESERVED','decision':'PASS','observations':[{'start_ms':0,'end_ms':10000,'observation':'test fixture','confidence':'high'}],'speech':[{'dialogue_id':'L','speaker_id':'A','text':line['text'],'text_status':'EXACT','start_ms':1000,'end_ms':3000}]}
    return line,sh,obj

def test_review_only_on_correct_identity_and_allowed_variant():
    line,sh,obj=fixture();cfg=j.DEFAULT.copy();r=j.validate_review(sh,[line],obj,cfg,{'flags':[]});assert r[0]['start_ms']==1000
    obj['speech'][0].update(text='ai sai ngươi hành thích trẩm',text_status='ACCEPTED_VARIANT')
    with pytest.raises(ValueError):j.validate_review(sh,[line],obj,cfg,{'flags':[]})
    cfg['vi']=20;out=j.validate_review(sh,[line],obj,cfg,{'flags':[]});assert out[0]['subtitle_vi'].endswith('trẩm') and 'subtitle_en' not in out[0]
    obj['speech'][0]['speaker_id']='B'
    with pytest.raises(ValueError):j.validate_review(sh,[line],obj,cfg,{'flags':[]})
    obj['speech'][0]['speaker_id']='A';obj['meaning_status']='CHANGED'
    with pytest.raises(ValueError):j.validate_review(sh,[line],obj,cfg,{'flags':[]})

def test_review_alignment_rejects_stale_media():
    line,sh,obj=fixture();rows=j.validate_review(sh,[line],obj,j.DEFAULT,{'flags':[]})
    r={'media_hash':'a','prompt_hash':'b','flags':['TRANSCRIPT_DIFF'],'fix01j_review':{'status':'PASS','media_hash':'a','prompt_hash':'b','aligned_dialogues':rows}}
    assert pp.align_dialogues([line],r,10)[0]['end_ms']==3000
    r['media_hash']='c'
    with pytest.raises(Exception):pp.align_dialogues([line],r,10)

def edl_fixture(path='fixture.mp4',sha='a'*64):
    row={'shot_id':'S','sha256':sha,'duration_ms':10000,'path':str(path),'scene_id':'C','uncertain_audio':False,'locked_dialogue':[{'dialogue_id':'L1'},{'dialogue_id':'L2'}], 'aligned_dialogue':[{'dialogue_id':'L1','start_ms':1250,'end_ms':2750,'subtitle_vi':'Một câu'},{'dialogue_id':'L2','start_ms':5500,'end_ms':7250,'subtitle_vi':'Câu hai'}]}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':5000,'aspect':'9:16','subtitles':'VI','shots':[row]}
    kinds=[(0,1000,'EXCESS_SILENCE'),(1000,3000,'SPEECH'),(3000,4500,'UNSCRIPTED_DEAD_AIR'),(4500,5000,'SCRIPTED_SILENCE'),(5000,7500,'SPEECH'),(7500,8500,'EXCESS_ACTION'),(8500,9500,'ACTION'),(9500,10000,'EXCESS_SILENCE')]
    obj={'shot_id':'S','sha256':sha,'timeline':[{'start_ms':x,'end_ms':y,'kind':k,'reason':k} for x,y,k in kinds]}
    plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':j.partition(row,obj)}
    return inv,plan,obj

def test_multicut_keeps_scripted_silence_and_maps_subtitles():
    inv,plan,obj=edl_fixture();assert [(x['in_ms'],x['out_ms']) for x in plan['clips']]==[(1000,3000),(4500,7500),(8500,9500)]
    _,subs,total=j.validate_edit(inv,plan);assert total==6000 and [(x['start_ms'],x['end_ms']) for x in subs]==[(250,1750),(3000,4750)]
    plan['clips'][0]['out_ms']=2000
    with pytest.raises(ValueError):j.validate_edit(inv,plan)
    obj['timeline'][0]['end_ms']=999
    with pytest.raises(ValueError):j.partition(inv['shots'][0],obj)

def test_internal_pause_only_with_word_evidence():
    inv,plan,_=edl_fixture();row=inv['shots'][0];row['locked_dialogue']=[{'dialogue_id':'L'}];row['aligned_dialogue']=[{'dialogue_id':'L','start_ms':1250,'end_ms':7250,'subtitle_vi':'Một câu dài'}]
    with pytest.raises(ValueError):j.validate_edit(inv,plan)
    row['aligned_dialogue'][0]['protected_words']=[{'start_ms':1250,'end_ms':2750},{'start_ms':5500,'end_ms':7250}]
    _,subs,_=j.validate_edit(inv,plan);assert subs[0]['start_ms']==250 and subs[0]['end_ms']==4750
    row['uncertain_audio']=True
    with pytest.raises(ValueError):j.validate_edit(inv,plan)

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_real_ffmpeg_multisegment_subtitle_render(tmp_path):
    path=tmp_path/'s.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x128:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','10','-c:v','libx264','-threads','1','-c:a','aac',str(path)],check=True,timeout=30)
    digest=file_sha256(path);inv,plan,_=edl_fixture(path,digest)
    rec=fr.render(SimpleNamespace(path=tmp_path/'studio.db'),inv,plan,mode='RANGE');assert rec['frame_qc']['actual_frames']==144 and abs(rec['duration_ms']-6000)<=50
    text=Path(rec['subtitles']['vi']['path']).read_text(encoding='utf-8-sig');assert '00:00:00,250 --> 00:00:01,750' in text and '00:00:03,000 --> 00:00:04,750' in text
    assert all(Path(x['path']).is_file() for x in rec['subtitles']['vi']['formats'].values())
    assert file_sha256(path)==digest

def test_pre_qc_mp4_test_does_not_need_inventory(tmp_path,monkeypatch):
    p=tmp_path/'x.mp4';p.write_bytes(b'fixture');h=file_sha256(p);monkeypatch.setattr(j,'probe_media',lambda _:dict(duration_seconds=10))
    class Muse:
        def check(self):pass
        def run(self,path,prompt,mode,folder):
            assert path==str(p) and mode=='ANALYSIS';return json.dumps({'shot_id':'LAB_MP4','sha256':h,'visual_status':'PASS','speech_status':'VERIFIED','observations':[{'start_ms':0,'end_ms':10000,'observation':'fixture','confidence':'high'}],'speech':[]}),[]
    out=j.analyze_attachment(Muse(),p,tmp_path/'lab');assert out['sha256']==h and (tmp_path/'lab'/'independent.json').is_file()

def test_safe_stop_no_new_media_request(tmp_path):
    p=tmp_path/'s.mp4';p.write_bytes(b'x');stop=threading.Event();stop.set();m=a.MuseTransport(None,'P',stop=stop)
    with pytest.raises(ValueError,match='Safe stop'):m.run(p,'test','ANALYSIS',tmp_path/'receipt')
    assert not list((tmp_path/'receipt').glob('*.json'))
