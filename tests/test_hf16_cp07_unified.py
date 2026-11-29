"""CP07: real SQLite/FFmpeg, synthetic AI replies; never remote requests."""
import json, shutil, subprocess
import pytest
from app import r8_engine as r, native, dialogue_r7 as d, hf16_fix01j as j, hf16_fix01k_p1 as p, hf16_fix01l_post as post, hf15_auto as a
from app import hf16_cp07 as u, hf16_fix01l_editor as ed
from app.gpt_gateway_link import save
from app.media import file_sha256
from test_hf16_fix01f import two,AI
from test_r8_engine import FakeMuse,pump,approve


def run_steps(e,limit):
    for _ in range(limit):
        e.poll_at.clear();state,err=e.step()
        if state in ('COMPLETE','BLOCKED','REVIEW'):return state,err
    raise AssertionError('did not finish')

def decision(c):
    end=c['duration_ms']; start=1000
    assert any(w['start_ms']==0 and w['end_ms']==end for w in c['technical']['technical_windows'])
    return dict(shot_id=c['shot_id'],sha256=c['attachment_sha256'],policy_version=ed.POLICY,phase='FINAL_EDL',visual_status='PASS',speech_status='UNCERTAIN',observations=[dict(start_ms=0,end_ms=end,observation='Synthetic no-audio fixture',confidence='high')],notes=[],evidence_requests=[],timeline=[dict(start_ms=0,end_ms=start,kind='EXCESS_ACTION',decision='REMOVE',removal_impact='NO_CHANGE',script_requirement_ids=[],evidence_ids=['SOURCE_VIDEO'],reason='Fixture extra action'),dict(start_ms=start,end_ms=end,kind='ACTION',decision='KEEP',removal_impact='CONTENT_LOSS',script_requirement_ids=['SHOT_DIRECTION'],evidence_ids=['SOURCE_VIDEO'],reason='Fixture action')])

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_three_shots_and_episode_use_same_editor(tmp_path,monkeypatch):
    db,pid,s1,s2,key=two(tmp_path);sh=db.shot(pid,s2);s3=db.add_shot(pid,sh['scene_id'],sh['prompt'],sh['duration_sec']);prod=json.loads(sh['production_json']);slot=next(s for s in native.rows(db,pid) if s['slot_id']==key);k3='SLOT_CP07_THIRD';prod['native_reference_slots']=[k3 if x==key else x for x in prod['native_reference_slots']]
    with db.transaction():
        db.db.execute('UPDATE shots SET production_json=? WHERE project_id=? AND id=?',(json.dumps(prod),pid,s3));db.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',(k3,pid,slot['request_id'],'frame_three','keyframe',s3,slot['role'],slot['spec'],''))
    ids=[s1,s2,s3];clip=tmp_path/'fixture.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x224:r=25','-t','8','-c:v','libx264','-threads','1',str(clip)],check=True,timeout=30);client=FakeMuse(clip)
    try:
        assert pump(r.Engine(db,tmp_path,pid,'','master',client))[0]=='COMPLETE';approve(db,pid)
        def asr(sh,model):
            rr=d.compare([],[],8,'none',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()),fix01j_asr=True,asr_model_paths=[]);return rr
        monkeypatch.setattr(d,'analyze_video',asr)
        e=r.Engine(db,tmp_path,pid,'','film',client,allow_refs=True,direction_gpt=AI(),shot_ids=ids);status,err=run_steps(e,180);assert status=='COMPLETE',err
        n=len(client.calls);cfg=j.configure(tmp_path,pid,{'enabled':True});sources={}
        for sid in ids:
            sh=db.shot(pid,sid);sha=sh['media_hash'];sources[sid]=sha;report=asr(sh,'');att,lines,ctx=p.context(db,pid,sh);old=post.folder_for(db,pid,sh).parent/'scoped_v2';old.mkdir(parents=True)
            ident={'shot_id':sid,'sha256':sha,'prompt_hash':report['prompt_hash'],'context_hash':a.hash_obj(ctx),'mode':cfg['qc_mode'],'contract':'FIX01L_SCOPED_QC_V2'}
            video={'shot_id':sid,'sha256':sha,'visual_status':'PASS','speech_status':'UNCERTAIN','observations':[{'start_ms':0,'end_ms':8000,'observation':'Fixture','confidence':'high'}]}
            prior=dict(ident,version=p.VERSION,thresholds={k:cfg[k] for k in ('vi','en')},media_hash=sha,decision='PASS_WITH_NOTE',duration_ms=8000,video_report=video,audio_report=None,issues=[],aligned_dialogue=[])
            for name,val in [('fix01l_contract',ident),('decision',prior),('video',video)]:save(old/(name+'.json'),val)
            report['fix01k_p1']=prior;d.record(db,pid,sid,report)
        calls=[]
        def run(self,path,prompt,mode,folder):
            c=json.loads(prompt.rsplit('\n',1)[-1]);calls.append(c)
            if 'reedit_rounds_remaining' in c:
                return json.dumps(dict(shot_id=c['shot_id'],sha256=c['attachment_sha256'],source_sha256=c['source_sha256'],policy_version=ed.POLICY,review_decision='ACCEPT',notes=[],replacement_edl=None,visual_status='PASS',speech_status='UNCERTAIN',observations=[dict(start_ms=0,end_ms=c['duration_ms'],observation='Synthetic review',confidence='high')])),[]
            if 'rounds_remaining' in c:return json.dumps(decision(c)),[]
            assert 'expected_dialogue' in c,'Legacy per-shot edit must not run'
            return json.dumps({'sha256':c['attachment_sha256'],'status':'PASS','issues':[]}),[]
        monkeypatch.setattr(a.MuseTransport,'check',lambda self:None);monkeypatch.setattr(a.MuseTransport,'run',run)
        e=r.Engine(db,tmp_path,pid,'','film',client,allow_refs=True,direction_gpt=AI(),shot_ids=ids,refresh_qc=True);status,err=run_steps(e,180);assert status=='COMPLETE',err
        assert len(calls)==6 and all(x['status']=='AI_ACCEPT' for x in e.state['shot_editor_reviews'].values());assert set(e.state['shot_editor_reviews'])==set(ids)
        rec=e.state['shot_previews']['S01E01'];assert j.probe_media(rec['path'])['duration_seconds']==pytest.approx(21,abs=.05)
        e=r.Engine(db,tmp_path,pid,'','film',client,allow_refs=True,direction_gpt=AI());status,err=run_steps(e,180);assert status=='COMPLETE',err
        rec=e.state['fix01j_drafts']['S01E01'];assert j.probe_media(rec['path'])['duration_seconds']==pytest.approx(21,abs=.05);assert set(e.state['shot_editor_reviews'])==set(ids)
        assert len(calls)==7 and len(client.calls)==n
        assert all(file_sha256(db.shot(pid,s)['media_path'])==sources[s] for s in ids)
    finally:db.close()


def test_voice_summary_does_not_infer_identity(monkeypatch):
    class Store:
        def shot(self,pid,sid):return {'id':sid,'media_hash':sid}
    def report(store,pid,sh):
        if sh['id']=='missing':return None
        return {'fix01k_p1':{'media_hash':sh['id'],'pitch':{'status':'MEASURED','rows':[{'speaker_char_id':'C','median_hz':100 if sh['id']=='A' else 200}]}}}
    monkeypatch.setattr(d,'report_for',report)
    out=u.voice_summary(Store(),'P',['A','B','missing']);assert out['characters']['C']['median_of_turn_medians_hz']==150;assert out['characters']['C']['attribution']=='SCRIPT_ALIGNED_NOT_VERIFIED_IDENTITY';assert out['unmeasured_shots']==['missing']
