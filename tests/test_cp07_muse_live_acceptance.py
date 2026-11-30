"""Synthetic loopback GET contract, no provider submissions."""
import json
import pytest
from app.providers import MuseClient
from app.cp07_muse_live_acceptance import inspect_gateway

class Fake(MuseClient):
    def __init__(self,states,fail=None):
        super().__init__('private-client-fixture',admin_key='private-admin-fixture')
        self.states=states;self.fail=fail;self.calls=[]
    def _request(self,method,path,**kw):
        assert method=='GET'
        self.calls.append(path)
        if path==self.fail:raise RuntimeError('private-error-fixture')
        if path=='/v1/models':return {'data':[{'id':'private-model-fixture'}]}
        if path=='/v1/hf16/text/capabilities':return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':999999,'safe_retry_v1':True}
        if path=='/v1/hf15/capabilities':return {'protocol':'HF15_MEDIA_V1','collector':'FIX02'}
        if path=='/admin/accounts':return {'accounts':[{'id':'M'+str(i),'enabled':True,'ok':True,'cookie_count':2,'cookie':'private-cookie-fixture','proxy':'private-proxy-fixture'} for i in range(len(self.states))]}
        if path=='/v1/hf16/pool/health':return {'protocol':'HF16_POOL_HEALTH_V1','media_protocol':'HF16_MEDIA_RECOVERY_V1','accounts':[{'account_id':'M'+str(i),'state':state,'busy':state=='BUSY','media_health':{}} for i,state in enumerate(self.states)]}
        pytest.fail('Unexpected GET')

def test_read_only_pass_counts_no_secrets():
    c=Fake(['SESSION_OK_RECORDED']*7+['BUSY','PROXY_COOLDOWN','UNVERIFIED'])
    r=inspect_gateway(c,configured_limit=5,expected_accounts=10)
    assert r['state']=='READ_ONLY_PASS'
    assert r['pool_observation']['total']==10
    assert r['pool_observation']['free']=={'image':7,'video':7,'text':7}
    assert r['observed_free_upper_bound_by_kind']=={'image':5,'video':5,'text':5}
    assert r['text_effective_max_prompt_bytes']==512000
    assert r['paid_jobs_submitted']==0 and not r['production_verified'] and not r['shared_atomic_capacity_verified']
    assert 'private-' not in json.dumps(r) and len(c.calls)==5
    c.session.close()

def test_all_busy_waiting_not_pass():
    c=Fake(['BUSY']*10)
    r=inspect_gateway(c,expected_accounts=10)
    assert r['state']=='WAITING_OBSERVED_CAPACITY' and r['observed_free_upper_bound_by_kind']['video']==0
    c.session.close()

@pytest.mark.parametrize('path',['/admin/accounts','/v1/hf16/pool/health','/v1/hf16/text/capabilities','/v1/hf15/capabilities','/v1/models'])
def test_unavailable_not_accepted(path):
    c=Fake(['SESSION_OK_RECORDED']*10,path)
    r=inspect_gateway(c,expected_accounts=10)
    assert r['state']=='REVIEW_REQUIRED' and 'private-' not in json.dumps(r)
    c.session.close()

def test_count_mismatch():
    c=Fake(['SESSION_OK_RECORDED']*9)
    r=inspect_gateway(c,expected_accounts=10)
    assert r['state']=='REVIEW_REQUIRED' and r['checks']['expected_account_count']=='COUNT_MISMATCH'
    c.session.close()
