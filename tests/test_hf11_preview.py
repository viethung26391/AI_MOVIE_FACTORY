"""HF11 regression cases, temporary fixtures only. Run with Windows pytest."""
from contextlib import closing
from pathlib import Path
import json,zipfile
from app.hf11_qc import review_allowed
from app.hf11_view import readable_output
from app.hf11_skill import route
from app.hf11_repair import prepare_import
from app import production_control as c
from app.bridge import import_result
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup
from test_r8_engine import make

def test_qc_warning_disposition():
    assert review_allowed({'flags':['SHORT_SPEECH_ESTIMATE'],'asr_uncertain':True})
    assert review_allowed({'flags':['TRANSCRIPT_DIFF'],'asr_uncertain':True})
    assert not review_allowed({'flags':['TRANSCRIPT_DIFF'],'asr_uncertain':False})
    assert not review_allowed({'flags':['NO_AUDIO'],'asr_uncertain':True})
    assert not review_allowed({'flags':['DURATION_MISMATCH'],'asr_uncertain':True})
    assert not review_allowed({})

def test_readable_stream():
    assert 'chưa hoàn chỉnh' in readable_output('{"files":')
    raw=json.dumps({'files':{'result.json':{'characters':[{'key':'Linh','description':'Nhân vật chính'}]},'script/screenplay.md':'Cảnh đầu'}})
    result=readable_output(raw)
    assert 'NHÂN VẬT' in result and 'Linh' in result and 'Cảnh đầu' in result and 'CHƯA ĐƯỢC VALIDATOR' in result

def test_skill_router_does_not_claim_read():
    registry=[{'repo':'a/core','roles':['dialogue']},{'repo':'a/reels','roles':['reels']},{'repo':'a/examples','roles':['examples']}]
    key='context/github_sources.json';cache={key:[{'repo':'a/core','status':'ORIGINAL_TEXT_PARTIAL'}],'github_skills/a__core/SKILL.md':b'123','github_skills/a__reels/SKILL.md':b'456'}
    result=route(registry,cache,{'mode':'FULL_MOVIE'},budget=3)
    assert 'github_skills/a__core/SKILL.md' in result and 'github_skills/a__reels/SKILL.md' not in result
    assert {x['repo'] for x in result[key]}=={x['repo'] for x in registry}
    assert not any(x['status']=='READ_ORIGINAL' for x in result[key])

def test_recovered_import_uses_same_local_repair(tmp_path):
    db,pid,task,plan,docs=setup(tmp_path)
    with closing(db):
        for j in docs['production/image_jobs.json']['jobs']:
            if j['owner_type'] in ('storyboard','keyframe'):j['required_locked_asset_keys']=[]
        path=write_package(tmp_path/'broken.zip',plan,docs);old=path.read_bytes()
        fixed=Path(prepare_import(db,pid,path,'GPT2API',lambda *a,**k:None))
        assert fixed!=path and path.read_bytes()==old and fixed.exists()
        assert not db.proposals(pid) and db.project(pid)['revision']==task['base_revision']
        prop=import_result(db,fixed,'GPT2API',expected_pid=pid,repair_episode=True);db.apply_proposal(pid,prop)
        assert db.scenes(pid)

def test_muse_actual_account_field(tmp_path):
    db,pid=make(tmp_path)
    with closing(db):
        profile=db.add_login_profile('Muse', 'http://127.0.0.1:8001','test');db.set_login_status(profile,'OK','acct-1')
        jid=db.save_job(pid,'test','AUTO_POOL','image')
        c.bind_identity(db,jid,{'gateway_raw':{'account':'acct-1'}})
        assert c.identity(db,jid)['profile_id']==profile


def test_reliable_short_timing_is_not_a_hard_fail():
    from app.cinema_policy import qc_decision
    report={'text_similarity':1.0,'asr_uncertain':False,'expected':'Câu thoại','observed':'Câu thoại'}
    assert qc_decision(report,['SHORT_SPEECH_ESTIMATE'])=='TECHNICAL_PASS'
    assert qc_decision(dict(report,asr_uncertain=True),['SHORT_SPEECH_ESTIMATE'])=='REVIEW'
    assert qc_decision(report,['SHORT_SPEECH_ESTIMATE','NO_AUDIO'])=='CONTENT_FAIL'
