"""Prepared screenplay collaboration and research audit, real compiler/preflight."""
import copy
from pathlib import Path
import pytest
from app import hf16_research as research,gpt_gateway_link as link
from app.hf16_muse_screenplay import finish
from app.cp07_screenplay_package import PreparedScreenplayEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError
from test_cp07_screenplay_package import prepared
from test_hf16_p326 import DRAFT,ADVICE
from test_hf16_research import Fake,fetch

def client(home,pid,result,calls,level='PRO',fail_scene=False,verdict=True):
    draft=copy.deepcopy(DRAFT)
    draft['scenes'].append(dict(draft['scenes'][0],id='S02',priority=False))
    def invoke(provider,task,ctx,instruction):
        calls.append((provider,task,ctx,instruction))
        if task=='SCREENPLAY':return draft
        if task=='SCENE_CONSULTATION':
            if fail_scene:raise TimeoutError()
            return ADVICE
        if task=='SCREENPLAY_PACKAGE':return result
        if task=='FACT_AUDIT':
            return {'schema':'HF16_DRAFT_FACT_AUDIT_V1','pass':verdict,'coverage_complete':True,
                    'unsupported':[] if verdict else ['Synthetic substantive issue'],'uses':[]}
        raise AssertionError(task)
    endpoints={p:TextEndpoint(p,p+'_1','fake',lambda:True,lambda *a,p=p:invoke(p,*a)) for p in ('GPT','MUSE')}
    return PreparedScreenplayEndpoint(home,pid,endpoints,mode='GPT + MUSE',creativity=level)

@pytest.mark.parametrize('level,count',[('PRO',1),('CINEMA MAX',2)])
def test_collaboration_real_compiler(tmp_path,prepared,level,count):
    db,pid,rec,result=prepared;rec=dict(rec,cinema_mode=level);calls=[]
    c=client(tmp_path,pid,result,calls,level)
    out=finish(db,rec,c)
    assert out['state']=='DRAFT_READY',out
    assert [(p,t) for p,t,_,_ in calls]==[('GPT','SCREENPLAY')]+[('MUSE','SCENE_CONSULTATION')]*count+[('GPT','SCREENPLAY_PACKAGE')]
    assert 'Alternate natural turns' in calls[-1][3]
    assert out['collaboration']['draft_provider']=='GPT'
    assert len(out['collaboration']['muse_proposal'])==count
    assert finish(db,rec,c)==out and len(calls)==count+2
    assert not db.proposals(pid)

def test_unknown_consultation_no_replay_or_final(tmp_path,prepared):
    db,pid,rec,result=prepared;rec=dict(rec,cinema_mode='PRO');calls=[]
    with pytest.raises(TimeoutError):finish(db,rec,client(tmp_path,pid,result,calls,fail_scene=True))
    with pytest.raises(RouteError,match='NO_RESEND'):finish(db,rec,client(tmp_path,pid,result,calls))
    assert [(p,t) for p,t,_,_ in calls]==[('GPT','SCREENPLAY'),('MUSE','SCENE_CONSULTATION')]
    assert not db.proposals(pid)

@pytest.mark.parametrize('verdict',[True,False])
def test_prepared_evidence_real_audit(tmp_path,prepared,verdict):
    db,pid,rec,result=prepared;calls=[]
    raw=Path(rec['request_path']).read_bytes()
    pack=research.prepare(raw,Fake(),tmp_path/'synthetic_research',get=fetch)
    assert pack['status']=='EVIDENCE_READY'
    link.save(Path(rec['request_path']).parent/'research_pack.json',pack)
    rec=dict(rec,evidence_sha256=research.hash_obj(pack))
    c=client(tmp_path,pid,result,calls,level='FAST',verdict=verdict)
    out=finish(db,rec,c)
    assert out['state']==('DRAFT_READY' if verdict else 'REVIEW_REQUIRED'),out
    assert out['fact_audit']['review_provider']=='GPT'
    assert out['fact_audit']['result_sha256']==out['result_sha256']
    assert [t for _,t,_,_ in calls]==['SCREENPLAY_PACKAGE','FACT_AUDIT']
    assert calls[-1][2]['sources'][0]['text']==pack['sources'][0]['text']
    assert finish(db,rec,c)==out and len(calls)==2
    assert not db.proposals(pid)

def test_insufficient_evidence_no_send(tmp_path,prepared):
    db,pid,rec,result=prepared;calls=[]
    raw=Path(rec['request_path']).read_bytes()
    def offline(*a):raise TimeoutError()
    pack=research.prepare(raw,Fake(),tmp_path/'synthetic_research',get=offline)
    assert pack['status']=='INSUFFICIENT'
    link.save(Path(rec['request_path']).parent/'research_pack.json',pack)
    with pytest.raises(RouteError,match='RESEARCH_INSUFFICIENT'):
        finish(db,dict(rec,evidence_sha256=research.hash_obj(pack)),client(tmp_path,pid,result,calls,level='FAST'))
    assert calls==[]
