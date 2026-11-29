"""Real FFmpeg mix/burn with synthetic Muse final-media QC."""
import json
from pathlib import Path
import pytest
from app import hf15_auto as auto
from app.cp07_final_preview import finalize,load_verified,technical_match
from app.cp07_unified_router import RouteError
from app.media import file_sha256
from test_cp07_postproduction_bridge import picture,Media,endpoint

class Reviewer:
    def __init__(self,state='PASS',fail=False):self.calls=[];self.state=state;self.fail=fail
    def check(self):pass
    def run(self,path,prompt,mode,folder):
        self.calls.append((path,mode))
        if self.fail:raise TimeoutError()
        return json.dumps({'sha256':file_sha256(path),'status':self.state,
                           'issues':[] if self.state=='PASS' else [{'start_ms':900,'end_ms':1100,'observation':'Check voice'}]}),[]

def fixture(tmp_path,picture):
    rec,root=picture
    rec.update(project_id='P',episode='E',revision=1,editorial_engine='SCRIPT_FIRST_FINAL_EDITOR_V1',
               cp07_post_review={'picture_sha256':rec['sha256']},muse_review={'status':'PASS','issues':[]})
    rec['plan']={'clips':[{'shot_id':'S1','sha256':rec['sha256'],'in_ms':0,'out_ms':2000}]}
    rec['frame_qc']={'fps':'25','actual_frames':50,'expected_frames':50,
        'clips':[{'shot_id':'S1','sha256':rec['sha256'],'start_frame':0,'end_frame_exclusive':50,'source_frames':50}]}
    inv={'project_id':'P','episode':'E','revision':1,'shots':[{'shot_id':'S1','sha256':rec['sha256'],'duration_ms':2000}]}
    s=tmp_path/'en.srt';s.write_text('1\n00:00:00,200 --> 00:00:01,800\nFixture caption\n',encoding='utf-8')
    rec['subtitles']={'en':{'path':str(s),'sha256':file_sha256(s)}}
    calls=[];client=endpoint(tmp_path,calls);mix,cue=auto.mix_auto(rec,Media(),client,root)
    return rec,inv,mix,cue,client,calls

def test_real_burn_and_final_pass_cached(tmp_path,picture):
    rec,inv,mix,cue,client,calls=fixture(tmp_path,picture);m=Reviewer()
    out=finalize(tmp_path,'P','E',rec,mix,cue,client,m,inv,burn=True)
    assert out['final_qc']=='PASS' and out['approval']=='NOT_GRANTED'
    assert out['state']=='INTERNAL_PREVIEW_READY',out
    assert len(m.calls)==1 and m.calls[0]==(mix['path'],'ANALYSIS')
    assert len(calls)==2
    burn=out['burned_subtitles']['en'];assert burn['mix_sha256']==mix['sha256']
    assert technical_match(rec['picture'],burn['path'])['frames']==50
    assert finalize(tmp_path,'P','E',rec,mix,cue,client,m,inv,burn=True)==out
    assert load_verified(tmp_path,'P','E',rec,mix,cue,True)==out and len(m.calls)==1
    Path(burn['path']).write_bytes(b'changed')
    with pytest.raises(RouteError,match='ARTIFACT_HASH'):load_verified(tmp_path,'P','E',rec,mix,cue,True)

def test_unknown_qc_preserves_mix(tmp_path,picture):
    rec,inv,mix,cue,client,calls=fixture(tmp_path,picture);m=Reviewer(fail=True)
    out=finalize(tmp_path,'P','E',rec,mix,cue,client,m,inv)
    assert out['final_qc']=='NOT_COMPLETED' and out['state']=='INTERNAL_PREVIEW_WITH_NOTES'
    assert file_sha256(mix['path'])==mix['sha256'] and len(m.calls)==1
    assert finalize(tmp_path,'P','E',rec,mix,cue,client,m,inv)==out and len(m.calls)==1

def test_invalid_subtitle_no_qc_send(tmp_path,picture):
    rec,inv,mix,cue,client,calls=fixture(tmp_path,picture);m=Reviewer()
    Path(rec['subtitles']['en']['path']).write_text('changed',encoding='utf-8')
    with pytest.raises(RouteError,match='ARTIFACT_HASH'):finalize(tmp_path,'P','E',rec,mix,cue,client,m,inv)
    assert not m.calls

def test_unverified_rights_no_qc_send(tmp_path,picture):
    rec,inv,mix,cue,client,calls=fixture(tmp_path,picture);m=Reviewer()
    with pytest.raises(RouteError,match='PREVIEW_IDENTITY'):finalize(tmp_path,'P','E',rec,mix,dict(cue,rights_scope='RELEASE'),client,m,inv)
    assert not m.calls
