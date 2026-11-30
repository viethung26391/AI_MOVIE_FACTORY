"""Registry persistence and exact local receipt validation; synthetic I/O only."""
import pytest
from app.cp07_model_registry import ModelRegistry
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint,RouteError
from app.cp07_production_policy import normalize
from app import gpt_gateway_link as link

NOW=3000000
POLICY=normalize('CLAUDE + MUSE')
MODELS={'CLAUDE':[dict(provider='CLAUDE',model_id='claude-test',connection_id='C1')],'MUSE':[]}

def complete(home,pid='P1',tid='T1'):
    ep=TextEndpoint('CLAUDE','C1','claude-test',lambda:True,lambda *x:{'ok':True})
    return UnifiedTextRouter(home,pid,{'CLAUDE':ep}).run(tid,'SCREENPLAY',{},'write',mode='CLAUDE + MUSE')

def registry(home,clock=lambda:NOW):
    return ModelRegistry(home,clock=clock)

def review(r,*,pid='P1',tid='T1',revision=0,**kw):
    proof=r.inspect_completion(pid,tid)
    args=dict(expected_revision=revision,expected_receipt_sha256=proof['receipt_sha256'],
              expected_result_sha256=proof['result_sha256'],source='OFFLINE_FIXTURE',
              observed_at=NOW-60,input_bytes=50000,output_budget_tokens=1000,requested_reasoning='high',
              applied_reasoning='high',transport_evidence_sha256='a'*64,task_accepted=True)|kw
    return r.register_review(pid,tid,**args)

def av():
    return [dict(MODELS['CLAUDE'][0],state='READY',observed_at=NOW,local_capacity=True)]

def choose(r,**kw):
    return r.recommend(POLICY,'SCREENPLAY',MODELS,av(),input_bytes=1000,output_budget_tokens=500,**kw)

def test_persist_offline_never_promoted(tmp_path):
    instruction='FIXTURE_PRIVATE_INSTRUCTION_7C39'
    context={'idea':'FIXTURE_PRIVATE_CONTEXT_8E21'}
    result={'ok':True,'screenplay':'FIXTURE_PRIVATE_RESULT_9B42'}
    ep=TextEndpoint('CLAUDE','C1','claude-test',lambda:True,lambda *x:result)
    assert UnifiedTextRouter(tmp_path,'P1',{'CLAUDE':ep}).run(
        'T1','SCREENPLAY',context,instruction,mode='CLAUDE + MUSE')==result
    r=registry(tmp_path);a=review(r)
    q=registry(tmp_path);s=q.snapshot()
    assert s['revision']==1 and s['records'][0]['state']=='OFFLINE_ONLY'
    assert s['records'][0]['acceptance']==a['acceptance']
    assert choose(q,accept_operator_attestations=True)['selected'] is None
    # Check the metadata-only contract and distinctive payload markers.
    # Searching for 'ok' as a substring falsely matches 'tokens'.
    raw=q.path.read_text(encoding='utf-8')
    assert all(marker not in raw for marker in (instruction,context['idea'],result['screenplay']))
    stored=link.load(q.path)
    assert set(stored)=={'schema','revision','records','revoked','sha256'}
    assert len(stored['records'])==1 and stored['revoked']=={}
    row=stored['records'][a['record_id']]
    assert set(row)=={'project_id','task_id','receipt_sha256','result_sha256','acceptance',
                     'reviewed_at','transport_evidence_sha256','review_basis'}
    assert set(row['acceptance'])=={'provider','model_id','connection_id','task','source',
                                    'observed_at','input_bytes','output_budget_tokens',
                                    'requested_reasoning','applied_reasoning'}
    proof=q.inspect_completion('P1','T1')
    assert row['receipt_sha256']==proof['receipt_sha256']
    assert row['result_sha256']==proof['result_sha256']

def test_explicit_live_attestation_is_opt_in(tmp_path):
    complete(tmp_path);r=registry(tmp_path)
    with pytest.raises(RouteError,match='LIVE_ATTESTATION'):
        review(r,source='LIVE_TASK_ACCEPTANCE')
    review(r,source='LIVE_TASK_ACCEPTANCE',live_confirmed=True)
    assert r.snapshot()['records'][0]['state']=='LIVE_ATTESTED'
    assert choose(r)['selected'] is None
    assert choose(r,accept_operator_attestations=True)['selected']['connection_id']=='C1'

def test_revision_and_immutable_review(tmp_path):
    complete(tmp_path);r=registry(tmp_path);a=review(r)
    with pytest.raises(RouteError,match='REVISION_CONFLICT'):review(r)
    b=review(r,revision=1);assert a==b
    with pytest.raises(RouteError,match='IMMUTABLE_REVIEW'):
        review(r,revision=1,observed_at=NOW)
    assert r.snapshot()['revision']==1

def test_source_changed_after_review_excluded(tmp_path):
    complete(tmp_path);r=registry(tmp_path);review(r,source='LIVE_TASK_ACCEPTANCE',live_confirmed=True)
    path=tmp_path/'hf16'/'P1'/'unified_text_v1'/'T1.result.json'
    link.save(path,{'ok':False})
    assert r.snapshot()['records'][0]['state']=='SOURCE_UNAVAILABLE'
    assert choose(r,accept_operator_attestations=True)['selected'] is None

def test_receipt_changed_even_if_result_intact(tmp_path):
    complete(tmp_path);r=registry(tmp_path);review(r)
    path=tmp_path/'hf16'/'P1'/'unified_text_v1'/'T1.json'
    rec=link.load(path);rec['decisions'].append({'provider':'CLAUDE','reason':'fixture'})
    link.save(path,rec)
    assert r.snapshot()['records'][0]['state']=='SOURCE_CHANGED'

def test_review_requires_exact_source_and_completion(tmp_path):
    complete(tmp_path);r=registry(tmp_path)
    with pytest.raises(RouteError,match='SOURCE_CHANGED'):review(r,expected_receipt_sha256='b'*64)
    with pytest.raises(RouteError,match='REVIEW_REQUIRED'):review(r,task_accepted=False)
    with pytest.raises(RouteError,match='HEALTH_NOT_ACCEPTANCE'):r.inspect_completion('CP07_API_HEALTH','T1')
    with pytest.raises(RouteError,match='SOURCE_MISSING'):r.inspect_completion('P2','T1')
    assert not r.path.exists()

def test_revocation_and_no_renewal(tmp_path):
    complete(tmp_path);r=registry(tmp_path);a=review(r,source='LIVE_TASK_ACCEPTANCE',live_confirmed=True)
    assert r.revoke(a['record_id'],expected_revision=1)==2
    assert r.snapshot()['records'][0]['state']=='REVOKED'
    assert choose(r,accept_operator_attestations=True)['selected'] is None
    with pytest.raises(RouteError,match='REVOKED'):review(r,revision=2)

def test_expired_and_future_observation(tmp_path):
    complete(tmp_path);r=registry(tmp_path)
    with pytest.raises(RouteError,match='OBSERVED_TIME'):review(r,observed_at=NOW+1)
    review(r)
    q=registry(tmp_path,lambda:NOW+31*86400)
    assert q.snapshot()['records'][0]['state']=='STALE_OR_FUTURE'

def test_corrupt_registry_fails_closed(tmp_path):
    complete(tmp_path);r=registry(tmp_path);review(r)
    d=link.load(r.path);d['revision']=9;link.save(r.path,d)
    with pytest.raises(RouteError,match='INTEGRITY'):r.snapshot()
    with pytest.raises(RouteError,match='INTEGRITY'):review(r,revision=9)
    assert link.load(r.path)['revision']==9
