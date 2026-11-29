import json, shutil, subprocess
from types import SimpleNamespace
from pathlib import Path
import pytest
from app import hf16_fix01l_post as post,hf16_fix01l_preview as preview,hf16_fix01j as j,hf15_auto as a,hf16_fix01k_p1 as p,hf15_render as render
from app.gpt_gateway_link import save
from app.media import file_sha256
from test_hf16_fix01l_final_editor import mock_final


def fixture():
    lines=[{'dialogue_id':'D1','text':'Ai sai ngươi hành thích trẫm?','language':'vi-VN','subtitle_vi':'Ai sai ngươi hành thích trẫm?'},{'dialogue_id':'D2','text':'Khoan! Thần còn chưa biết mình mặc gì!','language':'vi-VN','subtitle_vi':'Khoan! Thần còn chưa biết mình mặc gì!'}]
    actual='ai sai người hành thức trẫm khoan thần còn chưa biết mình mặc gì'.split();report={'media_hash':'a'*64,'prompt_hash':post.dr.sha256(b'locked'),'flags':['TRANSCRIPT_DIFF']}
    reports=[]
    for n in (0,1):
        words=[]
        for i,w in enumerate(actual):
            start=.78+i*.31 if i<6 else (2.72 if n==0 else 5.06) if i==6 else 6.48+(i-7)*.23
            prob=.5 if i==6 and n==0 else .95
            words.append({'word':w,'start':start,'end':start+.2,'probability':prob})
        reports.append(dict(report,asr_model='model'+str(n),observed=' '.join(actual),segments=[{'words':words}]))
    report['asr_reports']=reports
    return lines,report


def test_draft_content_and_ambiguous_times():
    lines,report=fixture();ev=post.evidence(lines,report,10000)
    assert ev['complete_timing_candidates'] and ev['caption_rows'][0]['text']=='ai sai người hành thức trẫm'
    assert ev['caption_rows'][1]['start_ms']==5060 and (2720,2920) in ev['protected_intervals']
    assert not ev['caption_rows'][0]['timing_verified']
    confirmed=post.evidence(lines,report,10000,True)
    assert confirmed['caption_rows'][0]['text']==lines[0]['text'] and confirmed['caption_rows'][0]['evidence'].startswith('USER_ACCEPTED')
    assert confirmed['protected_intervals']==ev['protected_intervals']
    report['asr_reports'][1]['segments'][0]['words'][6]['probability']=.6
    assert not post.evidence(lines,report,10000)['complete_timing_candidates']


def test_unrelated_models_and_stale_evidence():
    lines,report=fixture();report['asr_reports'][1]['media_hash']='other'
    assert not post.evidence(lines,report,10000)['complete_timing_candidates']
    lines,report=fixture();report['asr_reports'][1]['segments'][0]['words'][0]['word']='other'
    assert not post.evidence(lines,report,10000)['complete_timing_candidates']
    lines,report=fixture();lines[0]['text']='Ai sai ngươi bỏ trẫm?'
    assert not post.evidence(lines,report,10000)['complete_timing_candidates']


def test_user_confirmation_bound_to_media(tmp_path):
    lines,report=fixture();src=tmp_path/'s.mp4';src.write_bytes(b'test');sh={'id':'S','media_path':str(src),'media_hash':file_sha256(src),'prompt':'locked'};store=SimpleNamespace(path=tmp_path/'db')
    assert not post.accepted_script(store,'P',sh,lines)
    assert post.accepted_script(store,'P',sh,lines,write=True)
    lines[0]['text']='different';assert not post.accepted_script(store,'P',sh,lines)
    src.write_bytes(b'changed')
    with pytest.raises(ValueError,match='Source changed'):post.accepted_script(store,'P',sh,lines)


def obj(sha):
    return {'shot_id':'S','sha256':sha,'visual_status':'REPAIR','speech_status':'UNCERTAIN','observations':[{'start_ms':0,'end_ms':10000,'observation':'TEST ONLY','confidence':'high'}],'timeline':[{'start_ms':x,'end_ms':y,'kind':k,'reason':'test fixture only'} for x,y,k in [(0,500,'EXCESS_ACTION'),(500,3200,'SPEECH'),(3200,4700,'EXCESS_SILENCE'),(4700,8500,'SPEECH'),(8500,10000,'EXCESS_ACTION')]]}


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_actual_render_uncertain_content_safe_intervals(tmp_path):
    src=tmp_path/'s.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x160:rate=25','-f','lavfi','-i','sine=frequency=155:sample_rate=48000','-t','10','-c:v','libx264','-threads','1','-c:a','aac',str(src)],check=True,timeout=30)
    lines,report=fixture();sha=file_sha256(src);ev=post.evidence(lines,report,10000,True)
    sh={'shot_id':'S','scene_id':'C','sha256':sha,'path':str(src),'duration_ms':10000,'locked_dialogue':lines,'aligned_dialogue':ev['caption_rows'],'uncertain_audio':True,'editorial_protection':{'contract':post.CONTRACT,'sha256':sha,'protected_intervals':ev['protected_intervals']}}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':10000,'aspect':'9:16','subtitles':'VI','shots':[sh],'p1_best_effort':True}
    report['fix01k_p1']={'contract':post.CONTRACT,'media_hash':sha,'prompt_hash':report['prompt_hash'],'editor_report':obj(sha)}
    plan,notes=preview.scoped_plan(inv,{'S':report});assert len(plan['clips'])==2,notes
    rec=render.render(SimpleNamespace(path=tmp_path/'db'),inv,plan,mode='RANGE');assert rec['duration_ms']<10000
    text=Path(rec['subtitles']['vi']['path']).read_text(encoding='utf-8-sig');assert all(x['text'] in text for x in lines);assert file_sha256(src)==sha
    unsafe=dict(plan,clips=[dict(plan['clips'][0],out_ms=2800),plan['clips'][1]])
    with pytest.raises(ValueError,match='protected ASR'):j.validate_edit(inv,unsafe)
    sh.pop('editorial_protection');plan,notes=preview.scoped_plan(inv,{'S':report});assert len(plan['clips'])==1 and plan['clips'][0]['out_ms']==10000


def test_reuse_completed_qc_one_editor_request_and_cache(tmp_path,monkeypatch):
    src=tmp_path/'s.mp4';src.write_bytes(b'mp4');wav=tmp_path/'s.wav';wav.write_bytes(b'wav');sha=file_sha256(src);wh=file_sha256(wav);lines,report=fixture();report['media_hash']=sha
    for rr in report['asr_reports']:rr['media_hash']=sha
    sh={'id':'S','media_path':str(src),'media_hash':sha,'prompt':'locked'};att={'shot_id':'S','sha256':sha,'path':str(src),'duration_ms':10000};ctx={'locked_dialogue':lines,'shot_id':'S','duration_ms':10000};store=SimpleNamespace(path=tmp_path/'db');base=post.folder_for(store,'P',sh).parent;old=base/'scoped_v2';old.mkdir(parents=True)
    ident={'shot_id':'S','sha256':sha,'prompt_hash':report['prompt_hash'],'context_hash':a.hash_obj(ctx),'mode':j.DEFAULT['qc_mode'],'contract':'FIX01L_SCOPED_QC_V2'};video=obj(sha);audio={'sha256':wh,'speech_status':'UNCERTAIN'}
    prior=dict(ident,media_hash=sha,video_report=video,audio_report=audio,issues=['WAV UNCERTAIN'],aligned_dialogue=None)
    for name,value in [('fix01l_contract',ident),('decision',prior),('audio',audio),('video',video)]:save(old/(name+'.json'),value)
    monkeypatch.setattr(p,'extract_wav',lambda *args:(wav,wh));monkeypatch.setattr(post.l,'voice_targets',lambda *args:{});monkeypatch.setattr(post.l,'pitch_evidence',lambda *args:{'status':'MEASURED','rows':[]})
    monkeypatch.setattr(post.final_editor.render,'probe_frames',lambda path:(__import__('fractions').Fraction(25),250,96,160))
    calls=[]
    def run(path,prompt,mode,folder):
        calls.append(prompt);assert path==str(src) and 'local_actual_timing' in prompt and 'prior_video_qc' in prompt
        return json.dumps(mock_final(json.loads(prompt.rsplit('\n',1)[-1]))),[]
    muse=SimpleNamespace(run=run,check=lambda:None,stop=None)
    for _ in range(2):
        qc=post.reuse(store,'P',sh,report,j.DEFAULT,muse,lambda _:None,att,lines,ctx,base)['fix01k_p1']
        assert qc['decision']=='PASS_WITH_NOTE' and qc['audio_report']==audio and qc['video_report']==video and qc['editor_evidence']['complete_timing_candidates']
    assert len(calls)==1
    rid='b'*64;save(old/(rid+'.json'),{'id':rid,'state':'RUNNING'})
    with pytest.raises(post.ProviderError):post.reuse(store,'P',sh,report,j.DEFAULT,muse,lambda _:None,att,lines,ctx,base)
    assert len(calls)==1
