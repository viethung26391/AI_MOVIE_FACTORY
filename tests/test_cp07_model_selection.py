"""Pure evidence/authorization routing tests. All records are synthetic."""
import pytest
from app.cp07_model_selection import recommend,EVIDENCE_MAX_AGE,AVAILABILITY_MAX_AGE
from app.cp07_production_policy import normalize
from app.cp07_unified_router import RouteError,digest

NOW=3000000
def candidate(p,model=None,cid=None):
    return dict(provider=p,model_id=model or p.lower()+'-model',connection_id=cid or p+'_1')
def evidence(c,**kw):
    # Synthetic fixture representing the expected schema of a reviewed live
    # record; no real provider capability is asserted by this test.
    return dict(c,task='SCREENPLAY',source='LIVE_TASK_ACCEPTANCE',observed_at=NOW-60,
                input_bytes=50000,output_budget_tokens=1000,requested_reasoning='high',
                applied_reasoning='high',evidence_sha256='a'*64)|kw
def ready(c,**kw):
    return dict(c,state='READY',observed_at=NOW,local_capacity=True)|kw
def run(approved,ev,av,**kw):
    policy=kw.pop('policy',normalize('FULL MULTI-AI',priority=['GPT','CLAUDE','GEMINI','MUSE']))
    args=dict(now=NOW,input_bytes=10000,output_budget_tokens=500)|kw
    return recommend(policy,args.pop('task','SCREENPLAY'),approved,ev,av,**args)
def all_models():
    return {p:[candidate(p)] for p in ('GPT','CLAUDE','GEMINI','MUSE')}
def first(d,p):return d[p][0]

def test_priority_and_exact_approved_model():
    a=all_models();c=[x[0] for x in a.values()]
    out=run(a,[evidence(x) for x in c],[ready(x) for x in c])
    assert out['selected']['provider']=='GPT'
    assert out['selected']['model_id']=='gpt-model' and not out['dispatch_authorized']
    assert out['sha256']==digest({k:v for k,v in out.items() if k!='sha256'})

def test_next_approved_model_only_when_capacity_or_evidence_missing():
    a=all_models();g=candidate('GPT','gpt-second','GPT_2');a['GPT'].append(g)
    x=first(a,'GPT');c=first(a,'CLAUDE')
    out=run(a,[evidence(x),evidence(g),evidence(c)],[ready(x,local_capacity=False),ready(g),ready(c)])
    assert out['selected']['model_id']=='gpt-second'
    assert out['candidates'][0]['state']=='NOT_READY_OR_NO_LOCAL_CAPACITY'

@pytest.mark.parametrize('source',['OFFLINE_FIXTURE','HEALTH_ONLY','DOCUMENTED_ONLY'])
def test_health_or_documentation_not_task_evidence(source):
    a=all_models();x=first(a,'GPT')
    out=run(a,[evidence(x,source=source)],[ready(x)])
    assert out['selected'] is None
    assert out['candidates'][0]['state']=='TASK_EVIDENCE_MISSING_OR_STALE'

def test_exact_task_and_connection_scope():
    a=all_models();x=first(a,'GPT')
    out=run(a,[evidence(x,task='SHOT_DIRECTION'),evidence(dict(x,connection_id='OTHER'))],[ready(x)])
    assert out['selected'] is None

def test_budget_and_staleness():
    a=all_models();x=first(a,'GPT');c=first(a,'CLAUDE');g=first(a,'GEMINI');m=first(a,'MUSE')
    out=run(a,[evidence(x,input_bytes=9999),evidence(c,observed_at=NOW-EVIDENCE_MAX_AGE-1),
               evidence(g),evidence(m)],[ready(x),ready(c),ready(g,observed_at=NOW-AVAILABILITY_MAX_AGE-1),ready(m)])
    assert [v['state'] for v in out['candidates']]==['TESTED_BUDGET_INSUFFICIENT','TASK_EVIDENCE_MISSING_OR_STALE',
                                                      'AVAILABILITY_MISSING_OR_STALE','ELIGIBLE']
    assert out['selected']['provider']=='MUSE'
    assert run(a,[evidence(x)],[ready(x)],output_budget_tokens=1001)['selected'] is None

def test_no_reasoning_downgrade_and_explicit_managed():
    a=all_models();m=first(a,'MUSE');x=first(a,'GPT')
    ev=[evidence(x,applied_reasoning='medium'),evidence(m,applied_reasoning='PROVIDER_MANAGED')]
    av=[ready(x),ready(m)]
    assert run(a,ev,av)['selected'] is None
    assert run(a,ev,av,allow_managed=['MUSE'])['selected']['applied_reasoning']=='PROVIDER_MANAGED'
    with pytest.raises(RouteError,match='NO_SUBSTITUTION'):run(a,ev,av,reasoning='high',allow_managed=['MUSE'])

def test_auto_task_priority_explicit_and_mode_scope():
    a={p:[candidate(p)] for p in ('CLAUDE','MUSE')}
    c=[x[0] for x in a.values()]
    policy=normalize('AUTO SMART PRO',enabled_providers=['CLAUDE','MUSE'],priority=['CLAUDE','MUSE'])
    out=run(a,[evidence(x) for x in c],[ready(x) for x in c],policy=policy,task_priority=['MUSE','CLAUDE'])
    assert out['selected']['provider']=='MUSE'
    with pytest.raises(RouteError,match='PRIORITY_INVALID'):run(a,[],[],policy=policy,task_priority=['GPT','MUSE'])
    with pytest.raises(RouteError,match='AUTO_ONLY'):run(all_models(),[],[],task_priority=['MUSE','GPT','CLAUDE','GEMINI'])

def test_muse_consultation_cannot_select_other_ai():
    a=all_models();m=first(a,'MUSE');x=first(a,'GPT')
    out=run(a,[evidence(x),evidence(m,task='SCENE_CONSULTATION')],[ready(x),ready(m)],task='SCENE_CONSULTATION')
    assert out['route']['order']==['MUSE'] and out['selected']['provider']=='MUSE'
    with pytest.raises(RouteError,match='TEXT_ONLY'):run(a,[],[],task='MEDIA_QC')

def test_muse_only_never_adds_gpt():
    a={'MUSE':[candidate('MUSE')]};m=first(a,'MUSE');x=candidate('GPT')
    out=run(a,[evidence(x),evidence(m)],[ready(x),ready(m)],policy=normalize('MUSE ONLY'))
    assert out['selected']['provider']=='MUSE' and len(out['candidates'])==1

def test_future_evidence_and_bad_observations():
    a=all_models();x=first(a,'GPT')
    assert run(a,[evidence(x,observed_at=NOW+1)],[ready(x)])['selected'] is None
    assert run(a,[evidence(x)],[ready(x,observed_at=NOW+1)])['selected'] is None
    with pytest.raises(RouteError,match='AVAILABILITY_DUPLICATE'):run(a,[],[ready(x),ready(x)])
    with pytest.raises(RouteError,match='ACCEPTANCE_SCHEMA'):run(a,[dict(evidence(x),api_key='fixture')],[])

def test_transport_bound_and_unapproved_model():
    a=all_models();x=first(a,'GPT');other=candidate('GPT','unapproved','GPT_2')
    assert run(a,[evidence(other)],[ready(other)])['selected'] is None
    out=run(a,[evidence(x)],[ready(x)],input_bytes=1400000)
    assert out['selected'] is None and out['candidates'][0]['state']=='MANDATORY_CONTEXT_TOO_LARGE'
