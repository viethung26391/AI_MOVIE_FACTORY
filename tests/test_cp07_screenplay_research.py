"""Acquisition and bounded repair, synthetic AI and source only."""
from pathlib import Path
import pytest
from app import hf16_research as research,gpt_gateway_link as link
from app.hf16_muse_screenplay import finish
from app.cp07_screenplay_package import PreparedScreenplayEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError
from test_cp07_screenplay_package import prepared
from test_hf16_research import Fake,fetch,plan

def client(home,pid,result,calls,*,acquire=False,repair=False,fiction=False,bad_patch=False,fail=False,reaudit_pass=True):
    fake=Fake(plan(False) if fiction else plan())
    audit_calls=[0]
    def invoke(task,ctx,instruction):
        calls.append(task)
        if task in ('RESEARCH_PLAN','FACT_CHECK'):
            if fail:raise TimeoutError()
            return fake.run(task,ctx,instruction)
        if task=='SCREENPLAY_PACKAGE':return result
        if task=='FACT_AUDIT':
            audit_calls[0]+=1
            ok=not repair or (audit_calls[0]>1 and reaudit_pass)
            return {'schema':'HF16_DRAFT_FACT_AUDIT_V1','pass':ok,'coverage_complete':True,
                    'unsupported':[] if ok else ['Synthetic issue'],'uses':[]}
        if task=='FACT_REPAIR':
            old=result['files']['result.json']['scenes'][0]['script']
            return {'schema':'HF16_TARGETED_FACT_PATCH_V1','draft_sha256':ctx['draft_sha256'],
                    'edits':[{'document':'result.json','path':['scenes',0,'script'],
                              'old':'wrong' if bad_patch else old,'new':old+' Corrected fixture.','reason':'fixture'}]}
        raise AssertionError(task)
    return PreparedScreenplayEndpoint(home,pid,{'MUSE':TextEndpoint('MUSE','M1','fake',lambda:True,invoke)},
               mode='MUSE ONLY',acquire_research=acquire,auto_fact_repair=repair,research_get=fetch)

def fresh(rec):
    Path(rec['request_path']).with_name('research_pack.json').unlink()
    return {k:v for k,v in rec.items() if k!='evidence_sha256'}

@pytest.mark.parametrize('fiction',[True,False])
def test_acquire_and_finish(tmp_path,prepared,fiction):
    db,pid,rec,result=prepared;rec=fresh(rec);calls=[]
    c=client(tmp_path,pid,result,calls,acquire=True,fiction=fiction)
    out=finish(db,rec,c)
    assert out['state']=='DRAFT_READY',out
    expected=['RESEARCH_PLAN','SCREENPLAY_PACKAGE'] if fiction else ['RESEARCH_PLAN','FACT_CHECK','SCREENPLAY_PACKAGE','FACT_AUDIT']
    assert calls==expected
    assert finish(db,rec,c)==out and calls==expected
    assert not db.proposals(pid)

def test_unknown_research_no_resend(tmp_path,prepared):
    db,pid,rec,result=prepared;rec=fresh(rec);calls=[]
    with pytest.raises(TimeoutError):
        finish(db,rec,client(tmp_path,pid,result,calls,acquire=True,fail=True))
    with pytest.raises(RouteError,match='NO_RESEND'):
        finish(db,rec,client(tmp_path,pid,result,calls,acquire=True))
    with pytest.raises(RouteError,match='NO_LEGACY_SEND'):
        finish(db,rec,object())
    assert calls==['RESEARCH_PLAN']

@pytest.mark.parametrize('bad_patch,reaudit_pass',[(False,True),(False,False),(True,True)])
def test_bounded_fact_repair(tmp_path,prepared,bad_patch,reaudit_pass):
    db,pid,rec,result=prepared;rec=fresh(rec);calls=[]
    c=client(tmp_path,pid,result,calls,acquire=True,repair=True,bad_patch=bad_patch,reaudit_pass=reaudit_pass)
    out=finish(db,rec,c)
    assert out['state']==('DRAFT_READY' if not bad_patch and reaudit_pass else 'REVIEW_REQUIRED'),out
    assert calls.count('FACT_REPAIR')==1
    assert calls.count('FACT_AUDIT')==(1 if bad_patch else 2)
    original=Path(rec['request_path']).with_name('UNIFIED_RESULT.zip')
    assert original.is_file()
    if out['state']=='DRAFT_READY':
        assert out['fact_repair']['state']=='AI_REVIEWED_PASS'
        assert out['result_sha256']!=link.sha(original.read_bytes())
    before=list(calls)
    assert finish(db,rec,c)==out and calls==before
    assert not db.proposals(pid)
