"""Real immutable snapshot review boundary, synthetic AI responses only."""
import pytest
from app import hf16_screenplay_review as review, hf14_policy as policy
from app.cp07_script_doctor_bridge import ScriptDoctorEndpoint
from app.cp07_unified_router import RouteError, TextEndpoint
from test_r8_engine import make
from test_hf16_p322 import FakeGPT


def endpoint(home,pid,calls,mode='MUSE ONLY',failure=None):
    provider='GPT' if mode=='GPT + MUSE' else 'MUSE'
    def invoke(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        if failure:raise failure
        return FakeGPT().run(task,ctx,instruction)
    return ScriptDoctorEndpoint(home,pid,{provider:TextEndpoint(provider,'T1','test',lambda:True,invoke)},mode=mode)


def test_actual_snapshot_advisory_and_approval_preserved(tmp_path):
    db,pid=make(tmp_path)
    try:
        prop=db.proposals(pid)[0]['id']
        _,sha,_=policy.screenplay(db,pid,prop)
        approval=tmp_path/'hf14'/pid/'script_review.json'
        policy.write(approval,{'proposal':prop,'sha256':sha})
        before=approval.read_bytes()
        row=db.one('SELECT * FROM proposals WHERE id=?',(prop,))
        snap=review.snapshot(db,pid,prop);calls=[]
        result=review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)
        assert result['status']=='ADVISORY_NOT_APPROVAL' and result['review_provider']=='MUSE'
        assert calls[0][1]['screenplay']==snap['screenplay'] and calls[0][1]['plan']==snap['plan']
        assert 'Do not modify any script or locked dialogue' in calls[0][2]
        assert review.doctor(snap,None,tmp_path)==result and len(calls)==1
        assert approval.read_bytes()==before and policy.script_approval(db,pid)
        assert db.one('SELECT * FROM proposals WHERE id=?',(prop,))==row
        assert db.project(pid)['revision']==snap['identity']['current_revision']
    finally:db.close()


def test_unknown_review_never_switches_or_resends(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);calls=[]
        with pytest.raises(TimeoutError):
            review.doctor(snap,endpoint(tmp_path,pid,calls,failure=TimeoutError()),tmp_path)
        with pytest.raises(RouteError,match='NO_RESEND'):
            review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)
        legacy=FakeGPT()
        with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
            review.doctor(snap,legacy,tmp_path)
        with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
            review.doctor(snap,endpoint(tmp_path,pid,calls,mode='GPT + MUSE'),tmp_path)
        assert len(calls)==1 and legacy.calls==[]
    finally:db.close()


def test_legacy_failure_cannot_be_taken_over(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);calls=[]
        class Bad:
            def run(self,*a):raise TimeoutError()
        with pytest.raises(TimeoutError):
            review.doctor(snap,Bad(),tmp_path)
        with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
            review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)
        assert calls==[]
    finally:db.close()


def test_review_report_can_recover_from_completed_core(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);calls=[]
        first=review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)
        review.v86_report_path(tmp_path,snap).unlink()
        assert review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)==first
        assert len(calls)==1
    finally:db.close()


def test_wrong_project_never_calls_ai(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);calls=[]
        with pytest.raises(RouteError,match='PROJECT_MISMATCH'):
            review.doctor(snap,endpoint(tmp_path,'OTHER',calls),tmp_path)
        assert calls==[]
    finally:db.close()


def test_changed_script_hash_never_calls_ai(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);snap['screenplay']+=' tampered';calls=[]
        with pytest.raises(RouteError,match='SCRIPT_HASH_MISMATCH'):
            review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)
        assert calls==[]
    finally:db.close()


def test_old_report_display_remains_advisory(tmp_path):
    db,pid=make(tmp_path)
    try:
        snap=review.snapshot(db,pid,db.proposals(pid)[0]['id']);calls=[]
        legacy=FakeGPT()
        first=review.doctor(snap,legacy,tmp_path)
        assert review.doctor(snap,endpoint(tmp_path,pid,calls),tmp_path)==first
        assert calls==[] and len(legacy.calls)==1
        assert first['status']=='ADVISORY_NOT_APPROVAL' and 'review_provider' not in first
    finally:db.close()
