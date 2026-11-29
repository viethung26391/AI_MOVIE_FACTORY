"""Real revision validator and synthetic evidence/AI; no network."""
from pathlib import Path
import pytest
from app import hf16_revision as rev,hf16_screenplay_review as review,hf16_research as research,gpt_gateway_link as link
from app.cp07_revision_bridge import RevisionEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError
from app.cp07_studio_candidate import current_path
from app.cp07_studio_remaining import revision_preview
from app.cp07_revision_fact_repair import repair
from app.cp07_revision_chain import verify_chain
from test_cp07_studio_production import candidate,apply
from test_hf16_research import Fake,fetch

@pytest.mark.parametrize('outcome',['pass','fail','bad_patch','unknown'])
def test_candidate_fact_repair(tmp_path,candidate,monkeypatch,outcome):
    db,pid,rt,rec=candidate
    # Synthetic evidence for this fixture only, bound to the real exported request.
    raw=Path(rec['request_path']).read_bytes()
    pack=research.prepare(raw,Fake(),tmp_path/'synthetic_evidence',get=fetch)
    assert pack['status']=='EVIDENCE_READY'
    link.save(Path(rec['request_path']).parent/'research_pack.json',pack)
    rec=dict(rec,evidence_sha256=research.hash_obj(pack),
        fact_audit={'state':'AI_REVIEWED_PASS','result_sha256':rec['result_sha256'],'evidence_sha256':research.hash_obj(pack)})
    link.save(current_path(tmp_path,pid),rec)
    prop=apply(db,pid,rec);snap=review.snapshot(db,pid,prop)
    docs=rev.original_docs(db,pid,prop);sc=snap['plan']['scenes'][0];sh=snap['plan']['shots'][0]
    response={'schema':rev.SCHEMA,'parent_sha256':review.digest(snap),'changes':{'scenes':{sc['key']:{'script':sc['script']+' bad phrase'}},'shots':{sh['key']:{'prompt':sh['prompt']+' A reaction.','continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(sh['estimated_seconds']*1000)}},'voices':{},'documents':{'script/screenplay.md':docs['script/screenplay.md']+'\nbad phrase'}}}
    report={'snapshot_sha256':review.digest(snap),'identity':snap['identity'],'review':{'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Test','findings':[{'scene_key':sc['key'],'shot_key':sh['key'],'severity':'NOTE','reason_vi':'Test','suggestion_en':'Reaction'}]}}
    calls=[]
    def run(task,ctx,instruction):
        calls.append(task)
        if task=='SCREENPLAY_REVISION':return response
        if task=='FACT_AUDIT':
            ok=calls.count(task)>1 and outcome=='pass'
            return {'schema':'HF16_DRAFT_FACT_AUDIT_V1','pass':ok,'coverage_complete':True,'unsupported':[] if ok else ['bad phrase'],'uses':[]}
        if task=='FACT_REPAIR':
            if outcome=='unknown':raise TimeoutError()
            return {'schema':'HF16_TARGETED_FACT_PATCH_V1','draft_sha256':ctx['draft_sha256'],'edits':[{'document':'result.json','path':['scenes',0,'script'],'old':'wrong' if outcome=='bad_patch' else sc['script']+' bad phrase','new':sc['script']+' corrected phrase','reason':'fixture'},{'document':'script/screenplay.md','path':[],'old':'bad phrase','new':'corrected phrase','reason':'fixture'}]}
        raise AssertionError(task)
    ep=RevisionEndpoint(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','test',lambda:True,run)},mode='MUSE ONLY')
    monkeypatch.setattr(rt,'revision',lambda:ep)
    path,parent=rev.create(db,snap,report,[0],'test',ep)
    before=path.read_bytes()
    if outcome=='unknown':
        with pytest.raises(TimeoutError):repair(db,path,rt)
        with pytest.raises(RouteError,match='NO_RESEND'):repair(db,path,rt)
    else:
        dest,child=repair(db,path,rt)
        assert repair(db,path,rt)==(dest,child)
        assert (dest!=path)==(outcome=='pass')
        assert db.project(pid)['revision']==snap['identity']['current_revision']
        if outcome=='pass':
            new=rev.apply(db,dest,runtime=rt)
            assert verify_chain(db,pid)==new
            assert rev.rollback(db,pid,new,runtime=rt)==verify_chain(db,pid)
    assert path.read_bytes()==before and calls.count('FACT_REPAIR')==1
    assert calls.count('FACT_AUDIT')==(2 if outcome in ('pass','fail') else 1)
