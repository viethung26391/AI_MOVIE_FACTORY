"""Offline collaboration, authority and bounded candidate repair. No real network."""
import copy,json
import pytest
from app import hf16_collaboration as collab,hf16_revision as rev,hf16_screenplay_review as review,hf16_research as research,hf16_skill_pro as skills,gpt_gateway_link as link
from test_r7_dialogue import setup,write_package,import_result

ADVICE={'schema':'HF16_CINEMA_ADVICE_V1','proposals':[{'scope':'opening','idea':'Alternate natural turns','tradeoff':'Requires capability test'}]}
DRAFT={'schema':'HF16_CINEMA_DRAFT_V1','overview':{k:'Draft '+k for k in ('story','world','characters','environments','props','voices','sound')},'scenes':[{'id':'S01','script':'Two detectives talk in a hallway','continuity':'Same coats, same hallway','priority':True}]}
class GPT:
    def __init__(self):self.calls=[]
    def run(self,task,ctx,prompt):self.calls.append((task,ctx,prompt));return copy.deepcopy(DRAFT)
class Muse:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    def _request(self,method,path,**kwargs):
        self.calls.append((method,path,kwargs))
        if self.fail:raise TimeoutError('ambiguous response')
        return {'id':'offline-test','choices':[{'finish_reason':'stop','message':{'content':json.dumps(ADVICE)}}]}

@pytest.mark.parametrize('mode',['FAST','PRO','CINEMA MAX'])
def test_modes(mode,tmp_path):
    g=GPT();m=Muse();ctx={'idea':'two detectives in a 3D animated film'}
    r=collab.consult(mode,g,m,tmp_path,tmp_path/'receipts',ctx)
    assert r['mode']==mode
    if mode=='FAST':assert not g.calls and not m.calls
    else:
        assert len(g.calls)==len(m.calls)==1
        method,path,body=m.calls[0];assert (method,path)==('POST','/v1/chat/completions')
        assert body['json']['stream'] is False and 'TEXT CONSULTATION ONLY' in body['json']['messages'][0]['content']
        assert 'Two detectives talk in a hallway' in body['json']['messages'][0]['content']
        assert 'no independent screenplay' in body['json']['messages'][0]['content']
        assert r['gpt_draft']==DRAFT and r['pipeline']=='SPECIALIST_FIX01'
        rec=link.load(next((tmp_path/'receipts').glob('MUSE_*.json')));assert rec['skill_delivery']['present_in_outbound_prompt'] and rec['skill_capsule']['consumer']=='MUSE_TEXT_ADVISORY'
        assert collab.consult(mode,g,m,tmp_path,tmp_path/'receipts',ctx)==r and len(g.calls)==len(m.calls)==1

def test_unknown_no_replay(tmp_path):
    g=GPT();m=Muse(True);ctx={'idea':'test'}
    with pytest.raises(TimeoutError):collab.consult('CINEMA MAX',g,m,tmp_path,tmp_path,ctx)
    with pytest.raises(ValueError,match='không tự gửi lại'):collab.consult('CINEMA MAX',g,m,tmp_path,tmp_path,ctx)
    assert len(m.calls)==len(g.calls)==1
    with pytest.raises(ValueError):collab.consult('PRO',g,m,tmp_path,tmp_path,{'idea':'changed'})
    assert len(m.calls)==1

def test_missing_muse(tmp_path):
    g=GPT()
    with pytest.raises(ValueError):collab.consult('PRO',g,None,tmp_path,tmp_path,{})
    assert not g.calls

@pytest.mark.parametrize('bad',[{},dict(ADVICE,proposals=[]),dict(ADVICE,proposals=[{'scope':'x','idea':'x','tradeoff':''}])])
def test_bad_advice(bad):
    with pytest.raises(ValueError):collab.validate_advice(bad)

@pytest.mark.parametrize('task',['FACT_AUDIT','FACT_REPAIR','FACT_CHECK','RESEARCH_PLAN'])
def test_fact_no_cinema(task,tmp_path):
    cap=skills.capsule(task,tmp_path);assert cap['upstream']==[] and not cap['references'];assert any(x['reason']=='RESEARCH_ONLY_USE_EVIDENCE_NOT_CINEMA_SKILLS' for x in cap['omitted'])

def test_gateway_attachment(tmp_path):
    import sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]/'gateway_gpt2api';sys.path.insert(0,str(root))
    try:
        from test_hf16_research_gateway import req
        from gateway_core import request_prompt,workflow,read_zip
        from test_gateway_hf10 import package
        r,m,t=req();f=read_zip(r);f.pop('manifest.json');f['context/research_evidence.json']={'schema':'HF16_RESEARCH_V1','project_id':'P1','request_id':'R1','base_revision':2,'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]};f['context/hf16_skill_capsule.json']=skills.capsule('SCREENPLAY',tmp_path)
        r=package(m,f);out=collab.attach_advice(r,{'mode':'CINEMA MAX','gpt_proposal':ADVICE,'muse_proposal':ADVICE});_,_,prompt=request_prompt(out,workflow((root.parent/'workflows'/'GPT2API_V86.zip').read_bytes()));assert 'context/hf16_collaboration.json' in prompt and 'Alternate natural turns' in prompt
        assert collab.attach_advice(r,{'mode':'FAST'})==r
        with pytest.raises(ValueError):collab.attach_advice(out,{'mode':'PRO'})
    finally:sys.path.remove(str(root))


def test_revision_targeted_repair(tmp_path,monkeypatch):
    db,pid,t,p,docs=setup(tmp_path,'en-US');prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop);snap=review.snapshot(db,pid,prop);original=rev.original_docs(db,pid,prop);sc=snap['plan']['scenes'][0];sh=snap['plan']['shots'][0]
    evidence={'status':'EVIDENCE_READY','pack_sha256':research.hash_obj({'fixture':True})}
    monkeypatch.setattr(review,'evidence_context',lambda *a:evidence)
    folder=tmp_path/'gpt2api_link'/pid/'fixture';folder.mkdir(parents=True);link.save(folder/'research_pack.json',{'fixture':True})
    monkeypatch.setattr(research,'audit_context',lambda raw,pack:{})
    audits=[]
    def audit(raw,pack,gpt,folder):
        audits.append(link.sha(raw));return {'state':'REVIEW_REQUIRED' if len(audits)==1 else 'AI_REVIEWED_PASS','result_sha256':link.sha(raw),'evidence_sha256':evidence['pack_sha256'],'review':{'pass':len(audits)>1,'coverage_complete':True,'unsupported':['bad phrase'] if len(audits)==1 else []}}
    monkeypatch.setattr(research,'audit',audit)
    response={'schema':rev.SCHEMA,'parent_sha256':review.digest(snap),'changes':{'scenes':{sc['key']:{'script':sc['script']+' bad phrase'}},'shots':{sh['key']:{'prompt':sh['prompt']+' A reaction.','continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(sh['estimated_seconds']*1000)}},'voices':{},'documents':{'script/screenplay.md':original['script/screenplay.md']+'\nbad phrase'}}}
    report={'snapshot_sha256':review.digest(snap),'identity':snap['identity'],'review':{'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Test','findings':[{'scene_key':sc['key'],'shot_key':sh['key'],'severity':'NOTE','reason_vi':'Test','suggestion_en':'Keep old wording'}]}}
    class G:
        def __init__(self):self.calls=[]
        def run(self,task,ctx,instruction):
            self.calls.append(task)
            if task=='SCREENPLAY_REVISION':assert 'Current explicit user creative requirements override' in instruction;return response
            assert task=='FACT_REPAIR'
            return {'schema':'HF16_TARGETED_FACT_PATCH_V1','draft_sha256':ctx['draft_sha256'],'edits':[{'document':'result.json','path':['scenes',0,'script'],'old':sc['script']+' bad phrase','new':sc['script']+' corrected phrase','reason':'fact'},{'document':'script/screenplay.md','path':[],'old':'bad phrase','new':'corrected phrase','reason':'fact'}]}
    g=G();path,rec=rev.create(db,snap,report,[0],'Rewrite if useful',g);assert rec['audit']['state']=='REVIEW_REQUIRED'
    new,child=rev.repair_candidate(db,path,g);assert child['audit']['state']=='AI_REVIEWED_PASS' and child['fact_repair_parent']==rec['candidate_sha256'];assert path!=new and link.load(path)==rec
    assert rev.repair_candidate(db,path,g)[0]==new;assert g.calls==['SCREENPLAY_REVISION','FACT_REPAIR'] and len(audits)==2
    assert db.project(pid)['revision']==snap['identity']['current_revision'];rev.apply(db,new);db.close()


def test_muse_feedback_separate_from_gpt(tmp_path):
    from app import skill_intelligence as intel
    from app.hf16_p323 import digest,skill_receipt
    REPO="test/skill"
    # A valid source is imported using the existing offline library fixture.
    # Instead of requiring a registry fixture, use a locally constructed delivered reference.
    ref={'id':'r','source':REPO,'path':'SKILL.md','text':'Dialogue and directing craft','text_sha256':link.sha(b'Dialogue and directing craft'),'status':'USER_SUPPLIED_TEXT'}
    cap={'task':'SCRIPT_DOCTOR','consumer':'MUSE_TEXT_ADVISORY','references':[ref]}
    from app.hf15_auto import canonical
    receipt=skill_receipt(cap,canonical(cap))
    record={'state':'COMPLETED','key':'a'*64,'project_id':'P','result':ADVICE,'result_sha256':digest(ADVICE),'skill_capsule':cap,'skill_delivery':receipt}
    cache=tmp_path/'github_skills';intel.record_feedback(cache,record,'r','HELPFUL','User reviewed')
    record['key']='b'*64;intel.record_feedback(cache,record,'r','HELPFUL','Second review')
    assert intel.feedback_scores(cache,'SCRIPT_DOCTOR','MUSE_TEXT_ADVISORY')[ref['text_sha256']]>0
    assert not intel.feedback_scores(cache,'SCRIPT_DOCTOR')


def test_release_subtitles_explicit(tmp_path):
    db,pid,t,p,docs=setup(tmp_path,'en-US');prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop);snap=review.snapshot(db,pid,prop);old=db.project(pid)['subtitles'];new='VI' if old=='EN' else 'EN';script=rev.original_docs(db,pid,prop)['script/screenplay.md']
    assert rev.set_release_subtitles(db,snap,new);assert db.project(pid)['subtitles']==new and db.project(pid)['revision']==snap['identity']['current_revision']+1
    assert rev.original_docs(db,pid,prop)['script/screenplay.md']==script
    with pytest.raises(ValueError):rev.set_release_subtitles(db,snap,old)
    db.close()
