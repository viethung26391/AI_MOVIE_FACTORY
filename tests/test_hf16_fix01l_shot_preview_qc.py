"""Focused regressions; Muse responses below are test doubles, not live AI observations."""
import json, shutil, subprocess, threading
from pathlib import Path
from types import SimpleNamespace
import pytest
from app import hf16_fix01l as l,hf16_fix01l_preview as preview,hf16_fix01j as j,hf16_fix01k_p1 as p,hf15_auto as a,hf15_render as r
from app.media import file_sha256
from app.providers import ProviderError
from app.gpt_gateway_link import save


def lines():
    return [{'dialogue_id':'D1','text':'Ai sai ngươi hành thích trẫm?','language':'vi-VN','subtitle_vi':'Ai sai ngươi hành thích trẫm?'},
            {'dialogue_id':'D2','text':'Khoan! Thần còn chưa biết mình mặc gì!','language':'vi-VN','subtitle_vi':'Khoan! Thần còn chưa biết mình mặc gì!'}]

def speech():
    return [{'text':'Ai sai ngươi hành thích trẫm?','start_ms':1120,'end_ms':2700},
            {'text':'Khoan!','start_ms':5320,'end_ms':5620},
            {'text':'Thần còn chưa biết mình mặc gì!','start_ms':6520,'end_ms':8220}]


def test_grouped_observed_dialogue_no_guessed_boundaries():
    out=l.observed_alignment(lines(),speech(),10000)
    assert [(x['start_ms'],x['end_ms']) for x in out]==[(1120,2700),(5320,8220)]
    assert out[1]['subtitle_vi']==lines()[1]['subtitle_vi']
    changed=speech();changed[0]['text']='Ai sai người hành thức trẫm?'
    assert l.observed_alignment(lines(),changed,10000) is None
    bad=speech();bad[1]['start_ms']=2000
    assert l.observed_alignment(lines(),bad,10000) is None
    assert l.observed_alignment(lines(),speech()[:-1],10000) is None


def test_old_active_qc_never_starts_new_analysis(tmp_path,monkeypatch):
    sh={'id':'S','prompt':'locked'};h='a'*64;ph=l.dr.sha256(b'locked');att={'shot_id':'S','sha256':h,'path':'source','duration_ms':10000}
    store=SimpleNamespace(path=tmp_path/'db');monkeypatch.setattr(p,'context',lambda *args:(att,lines(),{}))
    root=j.root(tmp_path,'P')/'qc'/'S'/(h+'_'+ph[:16])/'p1';root.mkdir(parents=True)
    tid='b'*64;save(root/(tid+'.json'),{'id':tid,'state':'RUNNING','input_sha256':h})
    state={'id':tid,'state':'RUNNING','input_sha256':h};calls=[]
    def get(method,endpoint):calls.append((method,endpoint));return state
    muse=SimpleNamespace(client=SimpleNamespace(_request=get))
    monkeypatch.setattr(l,'review_fresh',lambda *a,**k:pytest.fail('New analysis must not run'))
    with pytest.raises(ProviderError,match='still active'):
        l.scoped_review(store,'P',sh,{'media_hash':h,'prompt_hash':ph},j.DEFAULT,muse,lambda _:None)
    assert calls==[('GET','/v1/hf15/tasks/'+tid)]


def test_exhausted_old_receipt_reuses_distinct_contract(tmp_path,monkeypatch):
    sh={'id':'S','prompt':'locked'};h='a'*64;ph=l.dr.sha256(b'locked');att={'shot_id':'S','sha256':h,'path':'source','duration_ms':10000};store=SimpleNamespace(path=tmp_path/'db')
    monkeypatch.setattr(p,'context',lambda *args:(att,lines(),{}))
    root=j.root(tmp_path,'P')/'qc'/'S'/(h+'_'+ph[:16])/'p1';root.mkdir(parents=True)
    tid='b'*64;state={'id':tid,'state':'UNKNOWN','input_sha256':h,'stop_visible':False,'recovery_attempts':1,'error':'ANALYSIS_RESPONSE_TIMEOUT'};save(root/(tid+'.json'),state)
    muse=SimpleNamespace(client=SimpleNamespace(_request=lambda *_:state));seen=[]
    def fresh(*args,**kw):seen.append((args[-1],kw));return {'ok':True}
    monkeypatch.setattr(l,'review_fresh',fresh)
    report={'media_hash':h,'prompt_hash':ph,'fix01k_p1':{'decision':'PASS_WITH_NOTE'}}
    assert l.scoped_review(store,'P',sh,report,j.DEFAULT,muse,lambda _:None)=={'ok':True}
    assert seen==[(root.parent/'scoped_v2',{'scoped':True})]
    assert json.loads((root.parent/'scoped_v2'/'previous_audio_report.json').read_text())==report
    assert (root/(tid+'.json')).exists()


def fixture_plan(source):
    h=file_sha256(source);aligned=l.observed_alignment(lines(),speech(),10000)
    sh={'shot_id':'S','scene_id':'C','sha256':h,'path':str(source),'duration_ms':10000,'locked_dialogue':lines(),'aligned_dialogue':aligned,'uncertain_audio':False}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':10000,'aspect':'9:16','subtitles':'VI','shots':[sh],'p1_best_effort':True}
    timeline=[{'start_ms':0,'end_ms':800,'kind':'EXCESS_SILENCE','reason':'fixture'}, {'start_ms':800,'end_ms':3000,'kind':'SPEECH','reason':'fixture'}, {'start_ms':3000,'end_ms':5000,'kind':'EXCESS_SILENCE','reason':'fixture'}, {'start_ms':5000,'end_ms':8600,'kind':'SPEECH','reason':'fixture'}, {'start_ms':8600,'end_ms':10000,'kind':'EXCESS_SILENCE','reason':'fixture'}]
    video={'shot_id':'S','sha256':h,'speech_status':'VERIFIED','visual_status':'PASS','observations':[{'start_ms':0,'end_ms':10000,'confidence':'high','observation':'test fixture only'}],'timeline':timeline}
    report={'prompt_hash':'test','fix01k_p1':{'contract':'FIX01L_SCOPED_QC_V2','media_hash':h,'prompt_hash':'test','video_report':video}}
    return inv,report


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_scoped_cut_render_full_subtitles_and_safe_fallback(tmp_path):
    source=tmp_path/'source.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x160:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','10','-c:v','libx264','-threads','1','-c:a','aac',str(source)],check=True,timeout=30)
    inv,report=fixture_plan(source);sha=file_sha256(source)
    plan,notes=preview.scoped_plan(inv,{'S':report});assert len(plan['clips'])==2 and not notes
    rec=r.render(SimpleNamespace(path=tmp_path/'db'),inv,plan,mode='RANGE')
    assert rec['frame_qc']['actual_frames']==145 and rec['accepted_duration_ms']==5800
    srt=Path(rec['subtitles']['vi']['path']).read_text(encoding='utf-8-sig');assert 'Ai sai ngươi hành thích trẫm?' in srt and 'Khoan! Thần còn chưa biết mình mặc gì!' in srt
    assert '00:00:00,320' in srt and '00:00:02,520' in srt
    assert file_sha256(source)==sha
    inv['shots'][0]['uncertain_audio']=True
    plan,notes=preview.scoped_plan(inv,{'S':report});assert len(plan['clips'])==1 and plan['clips'][0]['out_ms']==10000 and notes
    inv['shots'][0]['uncertain_audio']=False
    report['fix01k_p1']['video_report']['timeline'][0]['end_ms']=1400
    report['fix01k_p1']['video_report']['timeline'][1]['start_ms']=1400
    plan,notes=preview.scoped_plan(inv,{'S':report});assert len(plan['clips'])==2 and plan['clips'][0]['in_ms']==0 and notes
    # The first cut is unsafe; other AI-approved cuts still run.
    assert plan['clips'][1]['in_ms']==5000 and plan['clips'][1]['out_ms']==8600


def test_scoped_review_blind_parallel_timeline(tmp_path,monkeypatch):
    source=tmp_path/'s.mp4';source.write_bytes(b'fixture');wav=tmp_path/'s.wav';wav.write_bytes(b'wav');sha=file_sha256(source);wh=file_sha256(wav)
    sh={'id':'S','prompt':'locked','media_hash':sha,'media_path':str(source),'duration_sec':10,'scene_id':'C'};att={'shot_id':'S','sha256':sha,'path':str(source),'duration_ms':10000};report={'media_hash':sha,'prompt_hash':l.dr.sha256(b'locked'),'flags':['TRANSCRIPT_DIFF'],'observed':'wrong','segments':[]}
    class Client:
        def fork(self):return Client()
        session=SimpleNamespace(close=lambda:None)
    barrier=threading.Barrier(2);seen=[]
    def run(self,path,prompt,mode,folder):
        c=json.loads(prompt.splitlines()[-1]);is_audio=Path(path).suffix=='.wav';seen.append(is_audio);barrier.wait(timeout=5)
        obj={'shot_id':'S','sha256':c.get('sha256',c.get('attachment_sha256')),'speech_status':'VERIFIED','observations':[{'start_ms':0,'end_ms':10000,'observation':'fixture','confidence':'high'}]}
        if is_audio:
            assert 'Ai sai' not in prompt
            obj.update(audio_status='PASS',speech_evidence='OBSERVED_AUDIO',meaning_status='UNCERTAIN',speech=speech())
        else:
            assert 'timeline' in prompt
            obj.update(visual_status='PASS',timeline=fixture_plan(source)[1]['fix01k_p1']['video_report']['timeline'])
        return json.dumps(obj),[]
    monkeypatch.setattr(a.MuseTransport,'run',run);monkeypatch.setattr(a.MuseTransport,'check',lambda _:None)
    monkeypatch.setattr(p,'extract_wav',lambda *a:(wav,wh));monkeypatch.setattr('app.media.probe_media',lambda _:dict(has_audio=True));monkeypatch.setattr(l,'voice_targets',lambda *a:{});monkeypatch.setattr(l,'pitch_evidence',lambda *a:{'status':'UNCERTAIN','rows':[]})
    out=l.review_fresh(SimpleNamespace(path=tmp_path/'db'),'P',sh,report,j.DEFAULT,a.MuseTransport(Client()),lambda _:None,att,lines(),{'locked_dialogue':lines()},tmp_path/'qc',scoped=True)['fix01k_p1']
    assert sorted(seen)==[False,True] and out['decision']=='PASS_WITH_NOTE' and out['contract']=='FIX01L_SCOPED_QC_V2'
    assert out['audio_check']=='PASS' and len(out['aligned_dialogue'])==2 and out['video_report']['timeline']
