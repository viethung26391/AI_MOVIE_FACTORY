import json, pytest
from app import hf16_fix01k as k,hf16_fix01j as j
from app.gpt_gateway_link import save

def example():
    a={'dialogue_id':'L1','speaker_char_id':'A','language':'vi-VN','text':'Ai sai ngươi hành thích trẫm?','subtitle_vi':'Ai sai ngươi hành thích trẫm?'}
    b={'dialogue_id':'L2','speaker_char_id':'B','language':'vi-VN','text':'Khoan thần còn chưa biết mình mặc gì','subtitle_vi':'Khoan thần còn chưa biết mình mặc gì'}
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':10000}
    obj=dict(sh,visual_status='PASS',speech_status='VERIFIED',meaning_status='PRESERVED',decision='PASS',speech_evidence='LOCAL_ASR_AGREEMENT',observations=[dict(start_ms=0,end_ms=10000,observation='Fixture',confidence='high')],speech=[dict(dialogue_id='L1',speaker_id='A',text='Ai sai người hành thức trẫm?',text_status='ACCEPTED_VARIANT',start_ms=1000,end_ms=2700),dict(dialogue_id='L2',speaker_id='B',text=b['text'],text_status='EXACT',start_ms=5300,end_ms=8200)])
    actual=' '.join(x['text'] for x in obj['speech']);asr={'observed':actual,'flags':['TRANSCRIPT_DIFF'],'asr_reports':[{'observed':actual,'asr_model':m} for m in ('pho','large-v3')]}
    return [a,b],sh,obj,asr

def test_aggregate_tolerance_and_evidence():
    lines,sh,obj,asr=example();out=j.validate_review(sh,lines,obj,j.DEFAULT,asr);assert out[0]['text']==obj['speech'][0]['text'];k.corroborate(lines,obj,asr)
    with pytest.raises(ValueError):j.validate_review(sh,lines,obj,j.DEFAULT|{'vi':14},asr)
    obj['meaning_status']='CHANGED'
    with pytest.raises(ValueError):j.validate_review(sh,lines,obj,j.DEFAULT,asr)
    obj['meaning_status']='PRESERVED';obj['speech'].pop()
    with pytest.raises(ValueError):j.validate_review(sh,lines,obj,j.DEFAULT,asr)

def test_no_script_echo_or_single_model_agreement():
    lines,sh,obj,asr=example();asr['asr_reports'].pop()
    with pytest.raises(ValueError):k.corroborate(lines,obj,asr)
    obj['speech_evidence']='OBSERVED_AND_CORROBORATED';k.corroborate(lines,obj,asr)
    obj['speech'][0]['text']=lines[0]['text']
    with pytest.raises(ValueError):k.corroborate(lines,obj,asr)

def test_context_contains_locked_prop_and_no_remote_download():
    ctx={'approved_direction':{'props':[{'id':'PROP_PHONE_A','description':'smartphone in right hand'}]}}
    p=k.contextual_prompt(ctx);assert p.startswith(k.VERSION);assert 'Do not install or download' in p;assert json.loads(p.splitlines()[-1])==ctx

def test_live_status_separates_local_remote(tmp_path):
    p=tmp_path/'r8/P/run.json';p.parent.mkdir(parents=True);save(p,{'status':'RUNNING','updated_at':90,'activity':{'stage':'MUSE_CINEMA_QC','target':'S','detail':'WAITING_USER_APPROVAL','started_at':70}})
    assert 'checkpoint 10s' in k.live_status(tmp_path,'P',True,False,100)
    assert 'ĐANG DỪNG AN TOÀN' in k.live_status(tmp_path,'P',True,True,100)
    assert 'Gateway có thể còn Job' in k.live_status(tmp_path,'P',False,False,100)
