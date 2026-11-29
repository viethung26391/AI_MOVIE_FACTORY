"""Actual revision create/persist/apply gates with offline injected AI."""
import pytest
from app import hf16_revision as revision,hf16_screenplay_review as review,hf16_research as research,gpt_gateway_link as link
from app.cp07_revision_bridge import RevisionEndpoint
from app.cp07_unified_router import TextEndpoint, RouteError
from test_r7_dialogue import setup,write_package,import_result

@pytest.fixture
def fixture(tmp_path):
    db,pid,t,p,docs=setup(tmp_path,'en-US')
    prop=import_result(db,write_package(tmp_path/'result.zip',p,docs))
    db.apply_proposal(pid,prop)
    snap=review.snapshot(db,pid,prop)
    old=revision.original_docs(db,pid,prop)
    src=tmp_path/'gpt2api_link'/pid/('a'*32);src.mkdir(parents=True)
    raw=(tmp_path/'req.zip').read_bytes();(src/'REQUEST.zip').write_bytes(raw)
    link.save(src/'research_pack.json',{'schema':research.SCHEMA,**{k:snap['identity'][k] for k in ('project_id','request_id','base_revision')},'request_sha256':link.sha(raw),'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]})
    sc=snap['plan']['scenes'][0];sh=snap['plan']['shots'][0]
    response={'schema':revision.SCHEMA,'parent_sha256':review.digest(snap),'changes':{'scenes':{sc['key']:{'script':sc['script']+' New reaction.'}},'shots':{sh['key']:{'prompt':sh['prompt']+' A reaction.','continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(sh['estimated_seconds']*1000)}},'voices':{},'documents':{'script/screenplay.md':old['script/screenplay.md']+'\nNew reaction.'}}}
    report={'snapshot_sha256':review.digest(snap),'identity':snap['identity'],'review':{'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Test','findings':[{'scene_key':sc['key'],'shot_key':sh['key'],'severity':'NOTE','reason_vi':'Test','suggestion_en':'Reaction'}]}}
    try:yield db,pid,snap,old,response,report
    finally:db.close()

def endpoint(home,pid,calls,response,provider='MUSE',failure=None):
    def invoke(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        if failure:raise failure
        return response
    return RevisionEndpoint(home,pid,{provider:TextEndpoint(provider,'T1','test',lambda:True,invoke)},mode='MUSE ONLY' if provider=='MUSE' else provider+' + MUSE')

@pytest.mark.parametrize('provider,expected',[('MUSE','MUSE2API'),('GPT','GPT2API'),('CLAUDE','CLAUDE')])
def test_candidate_attribution_and_no_auto_apply(tmp_path,fixture,provider,expected):
    db,pid,snap,old,response,report=fixture;calls=[]
    client=endpoint(tmp_path,pid,calls,response,provider)
    path,rec=revision.create(db,snap,report,[0],'test',client)
    assert rec['creative_provider']==expected and rec['status']=='CANDIDATE_NOT_APPROVED'
    assert rec['audit']['state']=='NOT_REQUIRED'
    assert calls[0][0]=='SCREENPLAY_REVISION' and calls[0][1]['snapshot']==snap
    assert 'selected creative specialist' in calls[0][2]
    assert db.project(pid)['revision']==snap['identity']['current_revision']
    assert revision.original_docs(db,pid,snap['identity']['proposal_id'])==old
    path2,rec2=revision.create(db,snap,report,[0],'test',client)
    assert path2==path and rec2==rec and len(calls)==1
    ids=[x['id'] for x in db.shots(pid)]
    new=revision.apply(db,path)
    assert new and [x['id'] for x in db.shots(pid)]==ids

def test_unknown_never_rotates_or_replays(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    with pytest.raises(TimeoutError):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response,failure=TimeoutError()))
    with pytest.raises(RouteError,match='NO_RESEND'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response))
    with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response,'GPT'))
    class Legacy:
        def run(self,*a):raise AssertionError('duplicate send')
    with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
        revision.create(db,snap,report,[0],'test',Legacy())
    assert len(calls)==1 and db.project(pid)['revision']==snap['identity']['current_revision']

def test_approved_script_rejected_before_send(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    from app import hf14_policy as policy
    prop=snap['identity']['proposal_id']
    _,sha,_=policy.screenplay(db,pid,prop)
    policy.write(tmp_path/'hf14'/pid/'script_review.json',{'proposal':prop,'sha256':sha})
    with pytest.raises(ValueError,match='Approved/history lock'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response))
    assert calls==[]

def test_unwired_collaboration_rejected_before_send(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    with pytest.raises(RouteError,match='COLLABORATION_NOT_WIRED'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response),
                        collaboration=lambda *a:pytest.fail('unexpected collaboration'))
    assert calls==[]

def test_legacy_failed_intent_not_taken_over(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    class Legacy:
        def run(self,*a):raise TimeoutError()
    with pytest.raises(TimeoutError):
        revision.create(db,snap,report,[0],'test',Legacy())
    with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response))
    assert calls==[]

def test_deleted_core_receipt_no_resend(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    client=endpoint(tmp_path,pid,calls,response,failure=TimeoutError())
    with pytest.raises(TimeoutError):
        revision.create(db,snap,report,[0],'test',client)
    next(client.core.root.glob('REV_*_CREATE.json')).unlink()
    with pytest.raises(RouteError,match='DISPATCH_UNRESOLVED'):
        revision.create(db,snap,report,[0],'test',endpoint(tmp_path,pid,calls,response))
    assert len(calls)==1
