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


def test_missing_native_scene_only_defers_independent_scene_not_final_package(tmp_path,prepared):
    from app import cp07_native_output as n
    from app.cp07_unified_router import digest
    db,pid,rec,result=prepared
    rec=dict(rec,cinema_mode='CINEMA MAX')
    draft=copy.deepcopy(DRAFT)
    draft['scenes'].append(dict(draft['scenes'][0],id='S02',priority=False))
    failed=draft['scenes'][0]['id'];calls=[]
    def advise(task_id,task,ctx,prompt):
        sid=ctx['scene']['id'];calls.append(sid)
        if sid!=failed:return ADVICE
        identity,req=n.make_request(pid,task_id,task,ctx,prompt)
        folder=tmp_path/'hf16'/pid/'native_text_v1'/task_id
        claim={'identity':identity,'request':req}
        link.save(folder/'request.json',dict(claim,sha256=digest(claim)))
        link.save(folder/'status.json',{'id':req['id'],'prompt_sha256':req['prompt_sha256'],
                  'state':'UNKNOWN','send_boundary':True,'safe_retry':False,
                  'cleanup_pending':False,'attempt':1,'native_error':'ARTIFACT_EXPECTED_FILE_NOT_FOUND'})
        raise RouteError('NATIVE_TERMINAL_NO_RESEND')
    def gpt(task,ctx,prompt):
        assert task=='SCREENPLAY','Final package must wait for required advice'
        return draft
    def recover(task_id,task,ctx,prompt):
        # GET-only fixture: never invokes the submit function.
        assert ctx['scene']['id']==failed
        raise RouteError('NATIVE_TERMINAL_NO_RESEND')
    eps={'GPT':TextEndpoint('GPT','G1','fixture',lambda:True,gpt),
         'MUSE':TextEndpoint('MUSE','M1','fixture',lambda:True,lambda *a:pytest.fail('unexpected send'),
                             run_with_id=advise,recover_with_id=recover)}
    c=PreparedScreenplayEndpoint(tmp_path,pid,eps,mode='GPT + MUSE',creativity='CINEMA MAX')
    for _ in range(2):
        with pytest.raises(RouteError,match='SCENE_ADVISORY_INCOMPLETE_NO_RESEND'):
            finish(db,rec,c)
    assert calls==[failed,'S02']
    progress=link.load(Path(rec['request_path']).parent/'scene_advisory_progress.json')
    assert progress['state']=='INCOMPLETE' and progress['completed_scene_ids']==['S02']
    assert progress['deferred'][0]['scene_id']==failed and not progress['final_package_authorized']
    assert not db.proposals(pid)


def test_ufs_normalization_lossless_and_idempotent(tmp_path):
    import json
    from app.cp07_ufs_draft_normalize import prepare
    from app.cp07_unified_router import digest
    draft=copy.deepcopy(DRAFT)
    for i in range(4):
        row=copy.deepcopy(draft['scenes'][0])
        row.update(id='SC%03d'%i,script={'story':'Ốc','timeline_s':[0,11],'shots':[{'id':'SH1','dialogue':[],'duration':5.5}]},continuity={'entrance':'a','exit':'b','references':['PROP']})
        if i==0:draft['scenes']=[]
        draft['scenes'].append(row)
    before=digest(draft)
    got=prepare(tmp_path,draft)
    assert digest(draft)==before
    assert len(got['scenes'])==4
    for raw,row in zip(draft['scenes'],got['scenes']):
        assert json.loads(row['script'])==raw['script']
        assert json.loads(row['continuity'])==raw['continuity']
        assert row['id']==raw['id'] and row['priority']==raw['priority']
    assert prepare(tmp_path,draft)==got
    report=link.load(tmp_path/'ufs_draft_normalization.json')
    assert report['raw_sha256']==before and report['normalized_sha256']==digest(got)
    assert len(report['converted_fields'])==8
    draft['scenes'][0]['script']['story']='changed'
    with pytest.raises(RouteError,match='CHANGED_NO_RESEND'):prepare(tmp_path,draft)

@pytest.mark.parametrize('bad',[None,False,3,{},[],''])
def test_ufs_normalization_rejects_invalid_scene(tmp_path,bad):
    from app.cp07_ufs_draft_normalize import prepare
    draft=copy.deepcopy(DRAFT)
    draft['scenes'][0]['script']=bad
    with pytest.raises(ValueError,match='Cinema draft scene invalid'):prepare(tmp_path,draft)
    assert not (tmp_path/'ufs_draft_normalization.json').exists()
