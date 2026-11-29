"""CP06 contract, safety windows, correction/evidence limits and real media grid."""
import json, shutil, subprocess
from types import SimpleNamespace
import pytest
from app import hf16_fix01l_editor as ed, hf16_fix01j as j
from app.media import file_sha256


def mock_final(ctx, *, cut=True):
    """Synthetic AI response for the transport fixture, not a production decision."""
    d=ctx['duration_ms'];ws=ctx['technical']['technical_windows'];cuts=[]
    # For tests, remove the first available window >= 500 ms, keep every other window explicitly.
    if cut:
        cuts=[(w['start_ms'],w['end_ms']) for w in ws if w['end_ms']-w['start_ms']>=500][:1]
    bounds=sorted({0,d,*[v for w in ws for v in (w['start_ms'],w['end_ms'])]});rows=[]
    for s,e in zip(bounds,bounds[1:]):
        remove=(s,e) in cuts
        rows.append(dict(start_ms=s,end_ms=e,kind='EXCESS_SILENCE' if remove else 'ACTION',decision='REMOVE' if remove else 'KEEP',removal_impact='NO_CHANGE' if remove else 'CONTENT_LOSS',script_requirement_ids=[] if remove else ['SHOT_DIRECTION'],evidence_ids=['SOURCE_VIDEO'],reason='Synthetic test fixture decision'))
    return dict(shot_id=ctx['shot_id'],sha256=ctx['attachment_sha256'],policy_version=ed.POLICY,phase='FINAL_EDL',visual_status='PASS',speech_status='UNCERTAIN',observations=[dict(start_ms=0,end_ms=d,observation='Synthetic test fixture only',confidence='high')],notes=[],evidence_requests=[],timeline=rows)


def context():
    att={'shot_id':'S','sha256':'a'*64,'path':'fixture.mp4','duration_ms':10000};tech={'fps':'25','frame_count':250,'frame_boundaries_ms':list(range(0,10001,40)),'technical_windows':[{'start_ms':3120,'end_ms':4920}]};ctx={'shot_id':'S','attachment_sha256':att['sha256'],'duration_ms':10000,'technical':tech,'locked_dialogue':[]}
    return att,tech,ctx


def test_final_rejects_legacy_keep_all_and_unsafe():
    att,tech,ctx=context();obj=mock_final(ctx);ed.validate(att,obj,tech,['SHOT_DIRECTION'],['SOURCE_VIDEO']);assert len(j.partition(att,obj))==2
    bad=dict(obj,policy_version='old');
    with pytest.raises(ValueError,match='policy'):ed.validate(att,bad,tech,['SHOT_DIRECTION'],['SOURCE_VIDEO'])
    bad=dict(obj,timeline=[dict(obj['timeline'][0],end_ms=10000)]);
    with pytest.raises(ValueError,match='window'):ed.validate(att,bad,tech,['SHOT_DIRECTION'],['SOURCE_VIDEO'])
    bad=json.loads(json.dumps(obj));bad['timeline'][0]['end_ms']=3080;bad['timeline'][1]['start_ms']=3080
    with pytest.raises(ValueError,match='Unsafe REMOVE'):ed.validate(att,bad,tech,['SHOT_DIRECTION'],['SOURCE_VIDEO'])
    bad=dict(obj,phase='EVIDENCE_REQUEST',evidence_requests=[{'start_ms':100,'end_ms':200,'reason':'test'}]);
    with pytest.raises(ValueError,match='budget'):ed.validate(att,bad,tech,['SHOT_DIRECTION'],['SOURCE_VIDEO'])


def test_evidence_round_and_cache(tmp_path,monkeypatch):
    att,tech,ctx=context();calls=[];measure=[]
    monkeypatch.setattr(ed,'frame_evidence',lambda *args:measure.append(1) or [{'status':'MEASURED'}])
    def run(path,prompt,mode,folder):
        c=json.loads(prompt.rsplit('\n',1)[-1]);calls.append(c);o=mock_final(c)
        if len(calls)==1:o.update(phase='EVIDENCE_REQUEST',evidence_requests=[{'start_ms':3200,'end_ms':3600,'reason':'check action'}])
        else:assert c['additional_measurements'] and c['rounds_remaining']==1
        return json.dumps(o),[]
    transport=SimpleNamespace(run=run,check=lambda:None)
    for _ in range(2):assert ed.decide(att,ctx,tmp_path,transport,lambda _:None,tech,'fixture',[])['phase']=='FINAL_EDL'
    assert len(calls)==2 and len(measure)==1


def test_invalid_round_budget_and_no_pending(tmp_path):
    att,tech,ctx=context();calls=[]
    def run(path,prompt,mode,folder):
        c=json.loads(prompt.rsplit('\n',1)[-1]);calls.append(c);return json.dumps(dict(mock_final(c),phase='EVIDENCE_REQUEST',evidence_requests=[])),[]
    with pytest.raises(ValueError,match='invalid'):ed.decide(att,ctx,tmp_path,SimpleNamespace(run=run,check=lambda:None),lambda _:None,tech,'fixture',[])
    assert len(calls)==3 and calls[-1]['rounds_remaining']==0


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_real_frame_windows_and_measurement(tmp_path):
    src=tmp_path/'test.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x160:rate=24','-t','10','-c:v','libx264','-threads','1',str(src)],check=True,timeout=30)
    att={'shot_id':'S','sha256':file_sha256(src),'path':str(src),'duration_ms':10000};ev={'complete_timing_candidates':True,'protected_intervals':[(780,2980),(5060,8160)]}
    tech=ed.technical(att,ev,[]);assert {'start_ms':3125,'end_ms':4917} in tech['technical_windows'];rows=ed.frame_evidence(att,[{'start_ms':3200,'end_ms':3500,'reason':'motion'}],tech,[])
    assert rows[0]['status']=='MEASURED' and len(rows[0]['frames'])==9 and rows[0]['frames'][0]['frame']==76 and rows[0]['frames'][-1]['frame']==84
