"""Real revision candidate validator with synthetic specialist/Muse replies."""
import pytest
from app import hf16_revision as rev
from app.cp07_revision_bridge import RevisionEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError
from test_cp07_revision_bridge import fixture
from test_hf16_p326 import ADVICE

def client(home,pid,snap,response,calls,level,*,wrong_scope=False,fail=False):
    key=snap['plan']['scenes'][0]['key']
    def invoke(provider,task,ctx,instruction):
        calls.append((provider,task,ctx))
        if task=='SCREENPLAY':
            return {'schema':'HF16_CINEMA_DRAFT_V1','overview':{k:'fixture' for k in ('story','world','characters','environments','props','voices','sound')},
                   'scenes':[{'id':'OUTSIDE' if wrong_scope else key,'script':'Revision draft','continuity':'Preserve continuity','priority':True}]}
        if task=='SCENE_CONSULTATION':
            if fail:raise TimeoutError()
            return ADVICE
        if task=='SCREENPLAY_REVISION':return response
        raise AssertionError(task)
    endpoints={p:TextEndpoint(p,p+'1','fixture',lambda:True,lambda *a,p=p:invoke(p,*a)) for p in ('GPT','MUSE')}
    return RevisionEndpoint(home,pid,endpoints,mode='GPT + MUSE',collaboration_level=level)

@pytest.mark.parametrize('level',['PRO','CINEMA MAX'])
def test_scoped_real_revision(tmp_path,fixture,level):
    db,pid,snap,old,response,report=fixture;calls=[]
    c=client(tmp_path,pid,snap,response,calls,level)
    path,out=rev.create(db,snap,report,[0],'test',c)
    assert [(p,t) for p,t,_ in calls]==[('GPT','SCREENPLAY'),('MUSE','SCENE_CONSULTATION'),('GPT','SCREENPLAY_REVISION')]
    assert calls[-1][2]['collaboration']['mode']==level
    assert out['collaboration']==calls[-1][2]['collaboration']
    assert out['status']=='CANDIDATE_NOT_APPROVED'
    assert rev.create(db,snap,report,[0],'test',c)==(path,out) and len(calls)==3
    assert rev.original_docs(db,pid,snap['identity']['proposal_id'])==old
    assert db.project(pid)['revision']==snap['identity']['current_revision']

def test_invalid_scope_never_consults(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    c=client(tmp_path,pid,snap,response,calls,'PRO',wrong_scope=True)
    with pytest.raises(RouteError,match='DRAFT_SCOPE'):rev.create(db,snap,report,[0],'test',c)
    assert len(calls)==1

def test_unknown_scene_no_resend_or_downgrade(tmp_path,fixture):
    db,pid,snap,old,response,report=fixture;calls=[]
    with pytest.raises(TimeoutError):rev.create(db,snap,report,[0],'test',client(tmp_path,pid,snap,response,calls,'PRO',fail=True))
    with pytest.raises(RouteError,match='NO_RESEND'):rev.create(db,snap,report,[0],'test',client(tmp_path,pid,snap,response,calls,'PRO'))
    with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):rev.create(db,snap,report,[0],'test',client(tmp_path,pid,snap,response,calls,'FAST'))
    assert [(p,t) for p,t,_ in calls]==[('GPT','SCREENPLAY'),('MUSE','SCENE_CONSULTATION')]
