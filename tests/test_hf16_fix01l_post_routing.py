"""CP04->CP05 regression through Engine.step, real DB, real render, mocked Muse only."""
import json, shutil, subprocess
from pathlib import Path
import pytest
from app import r8_engine as r, dialogue_r7 as d, hf16_fix01j as j, hf16_fix01k_p1 as p, hf16_fix01l_post as post, hf15_auto as a
from app.gpt_gateway_link import save
from app.media import file_sha256
from test_r8_engine import make, FakeMuse, pump, approve
from test_hf16_fix01f import AI
from test_hf16_fix01l_final_editor import mock_final


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
@pytest.mark.parametrize('case',['valid','reedit','bad_identity','active_receipt','no_permission','no_refresh'])
def test_existing_cp03_qc_reaches_post_and_render(tmp_path,monkeypatch,case):
    db,pid=make(tmp_path);sid=db.shots(pid)[0]['id'];clip=tmp_path/'fixture.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x224:r=25','-f','lavfi','-i','sine=frequency=155:sample_rate=24000','-t','8','-c:v','libx264','-threads','1','-c:a','aac',str(clip)],check=True,timeout=30)
    client=FakeMuse(clip);g=AI()
    try:
        assert pump(r.Engine(db,tmp_path,pid,'','master',client))[0]=='COMPLETE';approve(db,pid)
        def asr(sh,model):
            lines=d.locked(sh);text=lines[0]['text'];words=[{'word':w,'start':1+i*.28,'end':1+i*.28+.20,'probability':.98} for i,w in enumerate(d.tokens(text))]
            seg=[{'start':words[0]['start'],'end':words[-1]['end'],'text':text,'words':words}]
            rr=d.compare(lines,seg,8,'vi',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()),segments=seg);return rr
        # Build the genuine old QC_PASS/media state with the normal production coordinator.
        monkeypatch.setattr(d,'analyze_video',asr)
        e=r.Engine(db,tmp_path,pid,'','film',client,allow_refs=True,direction_gpt=g,shot_ids=[sid]);state,errs=pump(e,150);assert state=='COMPLETE',errs
        sh=db.shot(pid,sid);assert sh['status']=='QC_PASS';sha=sh['media_hash'];n=len(client.calls)
        m1=tmp_path/'model1';m2=tmp_path/'model2'
        for m in (m1,m2):m.mkdir();(m/'model.bin').write_bytes(b'fixture')
        cfg=j.configure(tmp_path,pid,{'enabled':True,'vi_model':str(m1),'cross_model':str(m2)})
        report=asr(sh,'');report.update(fix01j_asr=True,asr_model_paths=list(j.select_models(sh,'',cfg)),asr_reports=[dict(report,asr_model='model1'),dict(report,asr_model='model2')],flags=['TRANSCRIPT_DIFF'])
        att,lines,ctx=p.context(db,pid,sh);base=post.folder_for(db,pid,sh).parent;old=base/'scoped_v2';old.mkdir(parents=True)
        ident={'shot_id':sid,'sha256':sha,'prompt_hash':report['prompt_hash'],'context_hash':a.hash_obj(ctx),'mode':cfg['qc_mode'],'contract':'FIX01L_SCOPED_QC_V2'}
        video={'shot_id':sid,'sha256':sha,'visual_status':'REPAIR','speech_status':'UNCERTAIN','observations':[{'start_ms':0,'end_ms':8000,'observation':'Synthetic fixture','confidence':'high'}],'timeline':[{'start_ms':0,'end_ms':8000,'kind':'ACTION','reason':'Prior CP03 fixture'}]}
        wav,wh=p.extract_wav(att['path'],old,sha);audio={'sha256':wh,'speech_status':'UNCERTAIN'}
        prior=dict(ident,version=p.VERSION,thresholds={k:cfg[k] for k in ('vi','en')},media_hash=sha,decision='PASS_WITH_NOTE',video_report=video,audio_report=audio,issues=['WAV UNCERTAIN'],aligned_dialogue=None)
        for name,value in [('fix01l_contract',ident),('decision',prior),('audio',audio),('video',video)]:save(old/(name+'.json'),value)
        report['fix01k_p1']=prior;d.record(db,pid,sid,report)
        if case=='bad_identity':save(old/'fix01l_contract.json',dict(ident,context_hash='wrong'))
        if case=='active_receipt':save(old/('b'*64+'.json'),{'id':'b'*64,'state':'RUNNING'})
        # No new ASR or source generation allowed. Only one new editorial transport call.
        monkeypatch.setattr(r.Engine,'analyze',lambda *args:pytest.fail('ASR should be reused'))
        calls=[]
        def run(self,path,prompt,mode,folder):
            calls.append(prompt);ctx=json.loads(prompt.rsplit('\n',1)[-1])
            if 'reedit_rounds_remaining' in ctx:
                reedit=case=='reedit' and ctx['reedit_rounds_remaining']==1
                replacement=mock_final(dict(ctx,attachment_sha256=sha,duration_ms=ctx['source_duration_ms']),cut=False) if reedit else None
                return json.dumps(dict(shot_id=sid,sha256=ctx['attachment_sha256'],source_sha256=sha,policy_version='SCRIPT_FIRST_FINAL_EDITOR_V1',review_decision='REEDIT' if reedit else 'ACCEPT',notes=[],replacement_edl=replacement,visual_status='PASS',speech_status='UNCERTAIN',observations=[dict(start_ms=0,end_ms=ctx['duration_ms'],observation='Synthetic review fixture',confidence='high')])),[]
            assert Path(path)==Path(sh['media_path']);assert 'local_actual_timing' in prompt and 'prior_video_qc' in prompt
            return json.dumps(mock_final(ctx)),[]
        monkeypatch.setattr(a.MuseTransport,'check',lambda self:None);monkeypatch.setattr(a.MuseTransport,'run',run)
        # Keep real pitch extraction. It may be optional on a clean Windows test environment.
        for _ in range(2):
            e=r.Engine(db,tmp_path,pid,'','film',client,allow_refs=case!='no_permission',direction_gpt=AI(),shot_ids=[sid],refresh_qc=case!='no_refresh');state,errs=pump(e,150);assert state=='COMPLETE',errs
            qc=d.report_for(db,pid,db.shot(pid,sid))['fix01k_p1'];rec=e.state['shot_previews']['S01E01'];assert file_sha256(sh['media_path'])==sha and Path(rec['path']).is_file() and len(client.calls)==n
            route=e.state.get('scoped_post_route',{}).get(sid,{})
            if case in ('valid','reedit'):
                assert route['status']=='SMART_POST_EDL_READY' and qc['contract']==post.CONTRACT and qc['editor_evidence']['complete_timing_candidates']
                assert qc['pitch']['status'] in ('MEASURED','UNCERTAIN','UNAVAILABLE') and route['editor_request_key']
                
                assert len(calls)==(3 if case=='reedit' else 2) and qc['audio_report']==audio and qc['video_report']==video
                assert rec['editor_review']['status']=='AI_ACCEPT'
                assert (j.probe_media(rec['path'])['duration_seconds']>=7.99 if case=='reedit' else j.probe_media(rec['path'])['duration_seconds']<8)
            elif case in ('bad_identity','active_receipt'):assert route['status']=='QC_ONLY_OR_FALLBACK' and not calls and qc['contract']=='FIX01L_SCOPED_QC_V2'
            elif case=='no_permission':assert route['status']=='SKIPPED_SETTINGS_OR_PERMISSION' and not calls
            else:assert not route and not calls
        assert not r.film_record(tmp_path,pid,'S01E01')
    finally:db.close()
