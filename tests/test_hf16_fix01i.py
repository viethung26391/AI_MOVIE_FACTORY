"""Autonomous wait/reconcile tests; actual SQLite, fake Muse only."""
import json, time, threading
import pytest
from app import hf16_autonomous as a, hf16_legacy_recovery as legacy, r8_engine as r, native
from test_r8_engine import make,FakeMuse
from test_hf16_fix01h import fixture
from test_hf16_fix01f import AI

class PoolMuse(FakeMuse):
    def __init__(self):super().__init__();self.n_accounts=0
    def accounts(self):return {'accounts':[{'id':str(i),'enabled':True,'cookie_count':2,'ok':True} for i in range(self.n_accounts)]}
    def pool_health(self):return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':str(i),'state':'SESSION_OK_RECORDED','busy':False,'media_health':{}} for i in range(self.n_accounts)]}

def view(n=1):
    cl=PoolMuse();cl.n_accounts=n;return a.pool_view(cl.accounts(),cl.pool_health())

def test_pool_wait_hot_swap_and_resume_same_run(tmp_path):
    db,pid=make(tmp_path,'none');cl=PoolMuse();history=[];e=None
    class Stop:
        def is_set(self):return False
        def wait(self,seconds):
            # Simulate a user adding just one account. No manual resume and no timer delay.
            assert e.state['status']=='WAITING_MUSE_ACCOUNT'
            assert not cl.calls
            cl.n_accounts=1;e.pool_checked=-1e20
            return False
    try:
        e=r.Engine(db,tmp_path,pid,'','master',cl,stop=Stop(),autonomous=True,wait_limit=0,notify=lambda x:history.append(dict(x)))
        result=e.run();assert result['status']=='COMPLETE';assert len(cl.calls)==2
        assert any(x['status']=='WAITING_MUSE_ACCOUNT' for x in history)
        assert len({x['run_id'] for x in history})==1
        assert result['pool_view']['eligible']['image']==1
    finally:db.close()

@pytest.mark.parametrize('status',['WAITING_MUSE_ACCOUNT','WAITING_GATEWAY','WAITING_RESOURCE','RECONCILING','REVIEW_REQUIRED'])
def test_wait_states_resumable(status):assert status in a.RESUMABLE

def test_busy_not_no_account_and_per_kind():
    ac=[{'id':'a','ok':True,'cookie_count':2},{'id':'b','ok':False,'cookie_count':2},{'id':'c','ok':True,'cookie_count':2}]
    h={'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':'a','state':'BUSY','busy':True,'media_health':{'image':{'state':'COOLDOWN'}}},{'account_id':'b','state':'SESSION_REVIEW'},{'account_id':'c','state':'PROXY_COOLDOWN'}]}
    v=a.pool_view(ac,h);assert v=={'eligible':{'image':0,'video':1,'text':1},'busy':1,'total':3}
    assert a.waiting_state(v,True,False)=='WAITING_RESOURCE';assert a.waiting_state(v,False,False,True)=='WAITING_MUSE_ACCOUNT'
    assert a.pool_view(ac,{}) is None;assert a.waiting_state(None,False,False)=='WAITING_GATEWAY'

def test_unknown_does_not_occupy_every_slot_or_resend(tmp_path):
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=1
    e=r.Engine(db,tmp_path,pid,'','master',cl,capacity=1,autonomous=True);e.pool_view=view()
    try:
        targets=[s['slot_id'] for s in native.rows(db,pid) if s['role']=='master'];jid=db.save_job(pid,targets[0],'AUTO_POOL','image');db.update_job(jid,'UNKNOWN',error='no receipt')
        assert not e.can_submit(targets[0])[0];assert e.can_submit(targets[1])[0]
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()

def test_legacy_background_exact_id_and_no_paid_resend(tmp_path):
    db,pid,sid,jid,resp=fixture(tmp_path);cl=PoolMuse();cl.n_accounts=1
    # Gateway reconciliation has verified a stored result, not a guessed thread/image.
    cl.job=lambda *args:{'jobid':resp['jobid'],'status':'completed','result':{'assets':[{'type':'video','assetId':'/v1/media/fixture.mp4'}]}}
    e=r.Engine(db,tmp_path,pid,'','film',cl,direction_gpt=AI(),shot_ids=[sid],autonomous=True);e.pool_view=view()
    try:
        assert not e.can_submit(sid)[0]
        e.reconcile_background({sid})
        for _,f in e.recovery_futures.values():f.result(timeout=2)
        moved,_=e.reconcile_background({sid});assert moved
        assert db.one('SELECT status FROM muse_jobs WHERE id=?',(jid,))['status']=='completed'
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()

@pytest.mark.parametrize('code,history,allowed',[
 ('POOL_WAIT',[{'stage':'ACCOUNT_WAIT','account_id':None,'attempt':0,'error_code':'POOL_WAIT','send_boundary':False}],True),
 ('POOL_WAIT',[{'stage':'ACCOUNT_WAIT','account_id':None,'attempt':0,'error_code':'POOL_WAIT','send_boundary':True}],False),
 ('MuseAuthError',[{'stage':'SESSION_RENEW','account_id':'a','attempt':1,'send_boundary':False},{'stage':'FAILED','account_id':'a','attempt':1,'send_boundary':False,'error_code':'SESSION_AUTH_ERROR'}],True),
 ('MuseAuthError',[{'stage':'BROWSER_PREPARE','account_id':'a','attempt':1,'send_boundary':False},{'stage':'FAILED','account_id':'a','attempt':1,'send_boundary':False,'error_code':'SESSION_AUTH_ERROR'}],False),
 ('REFUSED',[{'stage':'FAILED','error_code':'REFUSED','send_boundary':False}],False),
])
def test_retry_receipt_requires_exact_pre_send(tmp_path,code,history,allowed):
    db,pid,sid,jid,resp=fixture(tmp_path)
    try:
        raw=resp['gateway_raw'];raw.update(error=code,media_recovery={'protocol':'HF16_MEDIA_RECOVERY_V1','send_boundary':False,'history':history});assert legacy.pre_send(db.jobs(pid)[0],resp)==allowed
    finally:db.close()


def test_legacy_confirmed_completed_rejected_has_distinct_audit(tmp_path):
    db,pid,sid,jid,resp=fixture(tmp_path)
    try:
        job=db.jobs(pid)[0]
        with pytest.raises(ValueError):legacy.approve(tmp_path,pid,job,resp,completed_rejected=True,reason='')
        legacy.approve(tmp_path,pid,job,resp,completed_rejected=True,reason='AI confirmed incorrect hand pose and blocking')
        record=json.loads(legacy.approval_path(tmp_path,pid,jid).read_text(encoding='utf8'))
        assert record['decision']=='USER_REVIEWED_COMPLETED_REJECTED_NEW_TAKE'
        assert record['evidence_origin']=='USER_ATTESTATION_NOT_PROVIDER_RECEIPT'
        assert legacy.permit(tmp_path,pid,job)
        assert legacy.check_inputs(tmp_path,pid,job,'video','fixture',[],'9:16',10)
        assert not legacy.check_inputs(tmp_path,pid,job,'video','changed',[],'9:16',10)
    finally:db.close()
