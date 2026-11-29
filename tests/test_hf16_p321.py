import json,io,zipfile,copy
from pathlib import Path
import pytest
from app import hf16_research as r,hf16_fact_repair as fix,gpt_gateway_link as link
from app.production import package_zip
from test_hf16_research import mkreq,Fake,fetch

def fixture(tmp_path):
    req=mkreq(tmp_path);pack=r.prepare(req,Fake(),tmp_path/'job',get=fetch);m=link.inspect(req,'REQUEST');m.pop('files');m['package_type']='PRODUCTION_PACKAGE'
    path=tmp_path/'draft.zip';obj={'scenes':[{'key':'S1','script':'A trial measured 12 events.','dialogues':[{'dialogue_id':'D1','text':'A trial measured 12 events.','shot_start_ms':0}]}],'shots':[]}
    package_zip(path,m,{'result.json':obj,'script/story_bible.md':'An internal citation only.','production/image_jobs.json':{'jobs':[{'prompt':'Image label only.'}]}})
    return path,pack

def verdict(passed=True):
    return {'schema':'HF16_DRAFT_FACT_AUDIT_V1','pass':passed,'coverage_complete':passed,'unsupported':[] if passed else ['Substantive issue'], 'uses':[{'fact_id':'F01','scene_key':'S1','location':'internal','document':'script/story_bible.md','text':'An internal citation only.'},{'fact_id':'F01','scene_key':'S1','location':'missing','text':'Text does not exist'}],'summary_vi':'Synthetic'}

def test_multidoc_and_nonblocking(tmp_path):
    path,p=fixture(tmp_path);a=r.assess_audit(path.read_bytes(),p,verdict());assert a['state']=='AI_REVIEWED_PASS';assert not a['errors'];assert {w['code'] for w in a['warnings']}=={'AUDIT_QUOTE_NOT_LOCATED','DRAFT_COVERAGE_HEURISTIC'}
    assert r.assess_audit(path.read_bytes(),p,verdict(False))['state']=='REVIEW_REQUIRED'
    ctx=r.audit_context(path.read_bytes(),p);assert ctx['sources'][0]['text'] and ctx['sources'][0]['url'] and ctx['sources'][0]['retrieved_at']

def patch(raw,path=None,old='A trial measured 12 events.',new='A trial reported 12 events.'):
    return {'schema':'HF16_TARGETED_FACT_PATCH_V1','draft_sha256':link.sha(raw),'edits':[{'document':'result.json','path':path or ['scenes',0,'dialogues',0,'text'],'old':old,'new':new,'reason':'Synthetic correction'}]}

def test_patch_exact_leaf_preserves_ids_and_timing(tmp_path):
    path,p=fixture(tmp_path);raw=path.read_bytes();fixed=fix.apply_patch(raw,patch(raw));assert path.read_bytes()==raw
    with zipfile.ZipFile(io.BytesIO(fixed)) as z:
        o=json.loads(z.read('result.json'));d=o['scenes'][0]['dialogues'][0];assert d=={'dialogue_id':'D1','text':'A trial reported 12 events.','shot_start_ms':0}
    assert link.inspect(fixed,'PRODUCTION_PACKAGE')['request_id']=='R1'

@pytest.mark.parametrize('path,old,new', [(['scenes',0,'key'],'S1','S2'),(['scenes',0,'dialogues',0,'dialogue_id'],'D1','D2'),(['scenes',0,'dialogues',0,'shot_start_ms'],'0','1'),(['scenes',0,'dialogues',0,'text'],'Wrong old','Changed'),(['scenes',-1,'script'],'A trial measured 12 events.','Other')])
def test_patch_rejects_protected_or_stale(tmp_path,path,old,new):
    f,_=fixture(tmp_path);raw=f.read_bytes()
    with pytest.raises(ValueError):fix.apply_patch(raw,patch(raw,path,old,new))

def test_patch_wrong_hash(tmp_path):
    f,_=fixture(tmp_path);raw=f.read_bytes();p=patch(raw);p['draft_sha256']='0'*64
    with pytest.raises(ValueError):fix.apply_patch(raw,p)

def test_bounded_repair_and_reaudit(tmp_path,monkeypatch):
    f,p=fixture(tmp_path);raw=f.read_bytes();calls=[]
    class G:
        def run(self,task,ctx,instr):
            calls.append(task)
            if task=='FACT_REPAIR':return patch(raw)
            return verdict(len(calls)>1)
    class S:
        def project(self,pid):return {'revision':2}
        def one(self,*a):return None
    monkeypatch.setattr(fix.hf10_repair,'preflight',lambda *a:{'ok':True,'error':''})
    dest,a=fix.audit_and_repair(raw,p,G(),tmp_path/'job',S(),'P1',f,allow_repair=True)
    assert calls==['FACT_AUDIT','FACT_REPAIR','FACT_AUDIT'];assert dest!=f and f.read_bytes()==raw and a['state']=='AI_REVIEWED_PASS'
    assert a['result_sha256']==link.sha(dest.read_bytes())
