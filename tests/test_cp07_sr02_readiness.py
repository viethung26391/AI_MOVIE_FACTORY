"""No provider I/O; unit tests of bounded readiness gate."""
import pytest
from app.cp07_sr02_readiness import AFFECTED,classify_session,readiness

class Fake:
    def __init__(self,answers=None,states=None):
        self.calls=[];self.answers=answers or {};self.states=states or {}
    def accounts(self):return []
    def pool_health(self):return {}
    def observe(self,*a):
        return {'busy':0,'accounts':[{'account_id':aid,'state':self.states.get(aid,'SESSION_OK_RECORDED')} for aid in AFFECTED]}
    def account_test(self,aid):
        self.calls.append(aid);v=self.answers.get(aid,{'ok':True})
        if isinstance(v,Exception):raise v
        return v

def test_no_authorization_no_calls():
    c=Fake()
    assert readiness(c,c.observe)['state']=='AUTHORIZATION_REQUIRED'
    assert c.calls==[]

def test_two_affected_accounts_checked_once():
    c=Fake();history=[]
    assert readiness(c,c.observe,authorized=True,save=history.append)['state']=='AFFECTED_PAGES_READY'
    assert c.calls==list(AFFECTED) and len(history)==2

def test_page_failure_never_ready():
    c=Fake({AFFECTED[0]:{'ok':False,'message':'muse.ai 页面加载超时 secret'}})
    r=readiness(c,c.observe,authorized=True)
    assert r['state']=='PAGE_READINESS_NOT_VERIFIED'
    assert r['accounts'][0]['state']=='COMPOSER_NOT_READY'
    assert 'secret' not in str(r)

def test_no_transport_repeat_or_second_probe():
    c=Fake({AFFECTED[0]:TimeoutError()})
    r=readiness(c,c.observe,authorized=True)
    assert r['state']=='PAGE_READINESS_NOT_VERIFIED'
    assert c.calls==[AFFECTED[0]]

def test_no_test_on_restricted_account():
    c=Fake(states={AFFECTED[0]:'QUOTA_EXHAUSTED'})
    r=readiness(c,c.observe,authorized=True)
    assert r['state']=='PAGE_READINESS_NOT_VERIFIED'
    assert AFFECTED[0] not in c.calls

def test_busy_pool_not_tested():
    c=Fake()
    assert readiness(c,lambda *a:{'busy':1},authorized=True)['state']=='POOL_UNVERIFIED_OR_BUSY'
    assert c.calls==[]

@pytest.mark.parametrize('data,expected',[
    ({'ok':False,'message':'页面网关连接超时 (Connecting...)'},'CONNECTING_TIMEOUT'),
    ({'ok':False,'message':'会话已被登出'},'SESSION_REVIEW_REQUIRED'),
    ({'ok':False,'message':'账号代理浏览器连接失败'},'PROXY_CONNECTION_FAILED'),
    ({'ok':False,'message':'rate limit'},'LIMIT_REVIEW_REQUIRED'),
    ({'ok':'true'},'UNVERIFIED_RESPONSE'),
    ({'ok':False,'message':'private raw message'},'PAGE_TEST_FAILED_UNCLASSIFIED')])
def test_bounded_error_categories(data,expected):
    assert classify_session(data)==expected
