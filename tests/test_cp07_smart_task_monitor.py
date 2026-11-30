"""A3D2 exact Native/Router grouping, no provider calls."""
from app.cp07_unified_monitor import local_snapshot,merge_native_router
from app.cp07_gateway_live import profile_labels
from app import gpt_gateway_link as link
from test_cp07_native_monitor import fixture

def test_real_local_pair_group(tmp_path):
    f,q=fixture(tmp_path,'P','COMPLETED')
    p=tmp_path/'hf16'/'P'/'unified_text_v1'/'T.json'
    r=link.load(p);r['plan']['order']=['MUSE'];link.save(p,r)
    before=p.read_bytes()
    d=local_snapshot(tmp_path,['P'],[{'gateway_account_id':'A','label':'Muse 4'}])
    assert d['merged_native_pairs']==1 and len(d['jobs'])==1
    assert d['jobs'][0]['evidence_ids']==[q['id'],'T']
    assert d['jobs'][0]['profile']=='Muse 4' and 'JSON_RECEIVED' in d['jobs'][0]['status']
    assert p.read_bytes()==before

def pair():
    t=dict(project='P',router_task_id='T',router_state='REFUSED',task='SCREENPLAY',receipt_state='COMPLETED',semantic_state='REFUSED',id='J',status='COMPLETED · REFUSED')
    r=dict(project_id='P',id='T',layer='ROUTER',provider='MUSE',task='SCREENPLAY',state='REFUSED',stale_claim=False)
    return t,r

def test_refusal_preserved():
    t,r=pair()
    assert merge_native_router([t],[r])=={('P','T')}
    assert t['evidence_ids']==['J','T'] and 'REFUSED' in t['status']

def test_mismatch_never_merged():
    for key,value in [('project_id','OTHER'),('id','OTHER'),('task','RESEARCH_PLAN'),('state','COMPLETED'),('provider','GPT')]:
        t,r=pair();r[key]=value
        assert not merge_native_router([t],[r])
        assert 'evidence_ids' not in t

def test_ambiguous_never_merged():
    t,r=pair()
    assert not merge_native_router([t,dict(t,id='J2')],[r])
    assert not merge_native_router([t],[r,dict(r)])

def test_account_name_conflict():
    assert profile_labels([{'gateway_account_id':'A','label':'Muse 1'},{'gateway_account_id':'B','label':'Muse 1'}])=={}
    assert profile_labels([{'gateway_account_id':'A','label':'Muse 1'}])=={'A':'Muse 1'}
