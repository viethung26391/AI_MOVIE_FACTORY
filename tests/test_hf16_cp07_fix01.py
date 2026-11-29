import json,errno
import pytest
from app import hf16_cp07_recovery as rec, r8_engine, gpt_gateway_link

def denied():
    e=PermissionError('simulated sharing violation');e.winerror=5;return e

@pytest.mark.parametrize('writer',[r8_engine.atomic_json,gpt_gateway_link.save])
def test_retry_windows_commit(tmp_path,monkeypatch,writer):
    p=tmp_path/'run.json';p.write_text('{"old":true}');real=rec.os.replace;attempts=[]
    def flaky(a,b):
        attempts.append(1)
        if len(attempts)<3:
            assert json.loads(p.read_text())=={'old':True};raise denied()
        real(a,b)
    monkeypatch.setattr(rec.os,'replace',flaky);monkeypatch.setattr(rec.time,'sleep',lambda _:None)
    writer(p,{'new':True});assert len(attempts)==3;assert json.loads(p.read_text())=={'new':True}

@pytest.mark.parametrize('writer',[r8_engine.atomic_json,gpt_gateway_link.save])
def test_permanent_denial_preserves_previous(tmp_path,monkeypatch,writer):
    p=tmp_path/'run.json';p.write_text('{"old":true}');attempts=[]
    def fail(a,b):attempts.append(1);raise denied()
    monkeypatch.setattr(rec.os,'replace',fail);monkeypatch.setattr(rec.time,'sleep',lambda _:None)
    with pytest.raises(PermissionError):writer(p,{'new':True})
    assert len(attempts)==7 and json.loads(p.read_text())=={'old':True}
    assert list(tmp_path.iterdir())==[p]

def test_other_io_errors_no_retry(tmp_path,monkeypatch):
    attempts=[]
    def fail(a,b):attempts.append(1);raise OSError(errno.ENOSPC,'full')
    monkeypatch.setattr(rec.os,'replace',fail)
    with pytest.raises(OSError):rec.replace_file('a','b')
    assert len(attempts)==1

def test_resume_matching_hash_only():
    old={'last_qc':{'shot_id':'2','media_hash':'h2'},'scoped_post_route':{'2':{'status':'REQUESTED'},'1':{'status':'SMART_POST_EDL_READY'}}}
    shots=[{'id':'1','status':'QC_PASS','media_hash':'h1'},{'id':'2','status':'QC_PASS','media_hash':'h2'},{'id':'3','status':'EMPTY','media_hash':''}]
    assert rec.pending_post(old,shots)==['2'];shots[1]['media_hash']='changed';assert rec.pending_post(old,shots)==[]


def test_pending_post_rejects_changed_shot_or_prompt_identity():
    old={'scoped_post_route':{'2':{'shot_id':'other','status':'REQUESTED','media_hash':'h2','prompt_hash':'p2'}}}
    shots=[{'id':'2','status':'QC_PASS','media_hash':'h2'}]
    assert rec.pending_post(old,shots,lambda sh:'p2')==[]
    old['scoped_post_route']['2']['shot_id']='2';assert rec.pending_post(old,shots,lambda sh:'changed')==[]

def test_partial_prefix_no_gap_or_pending():
    shots=[{'id':x,'status':'QC_PASS'} for x in '1234'];shots[2]['status']='EMPTY'
    assert rec.ready_prefix(shots,{},lambda _:False)==['1','2'];assert rec.ready_prefix(shots,{},lambda x:x=='2')==['1'];assert rec.ready_prefix(shots,{'1':'error'},lambda _:False)==[]


def test_route_recovery_requires_matching_identity_and_result():
    shot={'id':'s1','media_hash':'m1'}
    route={'shot_id':'s1','media_hash':'m1','prompt_hash':'p1','contract':'C','policy':'P','status':'REQUESTED','editor_request_key':'k1'}
    assert rec.classify_route(route,shot,'p1','C','P')['status']=='RECOVERABLE_REQUESTED'
    assert rec.classify_route(route,dict(shot,media_hash='changed'),'p1','C','P')['status']=='STALE_IDENTITY'
    assert rec.classify_route(route,shot,'changed','C','P')['status']=='STALE_IDENTITY'
    done=dict(route,status='SMART_POST_EDL_READY')
    assert rec.classify_route(done,shot,'p1','C','P')['status']=='NOT_RECOVERABLE'
    result={'editor_request_key':'k1','source_sha256':'m1'}
    assert rec.classify_route(done,shot,'p1','C','P',editor_result=result)['status']=='RECOVERABLE_EDITOR_RESULT'


def test_route_recovery_blocks_unresolved_receipt():
    shot={'id':'s1','media_hash':'m1'}
    route={'shot_id':'s1','media_hash':'m1','prompt_hash':'p1','status':'EDITOR_RUNNING','editor_request_key':'k1'}
    assert rec.classify_route(route,shot,'p1',receipt={'state':'RUNNING'})['status']=='UNRESOLVED_RECEIPT'


def test_checkpoint_status_exposes_next_action():
    shots=[{'id':'1','status':'QC_PASS','media_hash':'a'},{'id':'2','status':'QC_PASS','media_hash':'b'},{'id':'3','status':'EMPTY','media_hash':''}]
    old={'project_id':'p','errors':[],'scoped_post_route':{'2':{'status':'REQUESTED','media_hash':'b'}}}
    status=rec.checkpoint_status(old,shots,lambda sid:sid=='2')
    assert status['action']=='RECONCILE_PENDING_POST'
    assert status['pending_post_ids']==['2']
    assert status['ready_prefix']==['1']
