"""Offline legacy compatibility, strict receipt validation, adoption preview."""
import pytest
from app import gpt_gateway_link as link
from app.hf15_auto import hash_obj
from app.hf16_ai_router import Router
from app.cp07_legacy_receipts import route_path, adoption_preview

def locate(home,episode=None):
    return route_path(home,'P','SCREENPLAY',{'idea':'x'},'Write JSON',episode=episode)

def preview(home,mode='GPT + MUSE',episode=None):
    return adoption_preview(home,'P','SCREENPLAY',{'idea':'x'},'Write JSON',mode=mode,episode=episode)

def complete(provider='GPT'):
    value={'script':'Tiếng Việt'}
    return {'provider':provider,'state':'COMPLETED','result':value,'result_sha256':hash_obj(value)}

@pytest.mark.parametrize('episode',[None,'EP01'])
def test_exact_scope_verified_result(tmp_path,episode):
    p=locate(tmp_path,episode)
    link.save(p,complete())
    original=p.read_bytes()
    r=preview(tmp_path,episode=episode)
    assert r['status']=='VERIFIED_LEGACY_RESULT'
    assert r['result']=={'script':'Tiếng Việt'}
    assert r['send_authorized'] is False
    assert p.read_bytes()==original
    other=preview(tmp_path,episode='EP02')
    assert other['status']=='NO_RECEIPT_NOT_PROOF_OF_NO_SEND'

@pytest.mark.parametrize('provider',['GPT','MUSE'])
def test_pending_requires_original_reconciliation(tmp_path,provider):
    link.save(locate(tmp_path),{'provider':provider,'state':provider+'_PENDING'})
    r=preview(tmp_path,mode='MUSE ONLY')
    assert r['status']=='RECONCILE_ORIGINAL_PROVIDER'
    assert r['provider']==provider and r['send_authorized'] is False

def test_missing_is_not_permission(tmp_path):
    assert preview(tmp_path)['status']=='NO_RECEIPT_NOT_PROOF_OF_NO_SEND'
    assert preview(tmp_path)['send_authorized'] is False

def test_excluded_result_not_returned(tmp_path):
    link.save(locate(tmp_path),complete())
    r=preview(tmp_path,mode='MUSE ONLY')
    assert r['status']=='CACHED_PROVIDER_NOT_ALLOWED' and 'result' not in r

def test_refusal_never_reinterpreted(tmp_path):
    link.save(locate(tmp_path),{'provider':'MUSE','state':'REFUSED','job_id':'job','response':'declined'})
    r=preview(tmp_path)
    assert r['status']=='REFUSED_NO_RESEND' and 'result' not in r

@pytest.mark.parametrize('raw',['{','[]','{}','{"provider":"GPT","state":"UNKNOWN"}','{"provider":"GPT","state":"MUSE_PENDING"}','{"provider":"MUSE","state":"REFUSED"}','{"provider":"GPT","state":"COMPLETED"}'])
def test_corrupt_legacy_router_no_send(tmp_path,raw):
    p=locate(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text(raw,encoding='utf-8')
    calls=[]
    class Endpoint:
        pid='P'
        folder=p.parent
        def run(self,*a):
            calls.append(a)
            return {}
    with pytest.raises(ValueError):
        Router(Endpoint(),Endpoint(),'GPT + MUSE').run('SCREENPLAY',{'idea':'x'},'Write JSON')
    assert calls==[] and p.read_text(encoding='utf-8')==raw

def test_wrong_hash_never_adopted(tmp_path):
    rec=complete()
    rec['result']['script']='changed'
    link.save(locate(tmp_path),rec)
    with pytest.raises(ValueError,match='ROUTE_RESULT_HASH'):
        preview(tmp_path)

def test_scope_traversal_rejected(tmp_path):
    with pytest.raises(ValueError,match='INVALID_EPISODE'):
        locate(tmp_path,'../outside')

def test_legacy_completed_still_reused(tmp_path):
    p=locate(tmp_path)
    link.save(p,complete())
    class Endpoint:
        pid='P'
        folder=p.parent
        def run(self,*a):
            raise AssertionError('Unexpected send')
    assert Router(Endpoint(),Endpoint(),'GPT + MUSE').run('SCREENPLAY',{'idea':'x'},'Write JSON')=={'script':'Tiếng Việt'}
