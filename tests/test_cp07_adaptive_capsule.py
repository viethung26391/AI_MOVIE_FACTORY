"""Real local library/curated rules, offline only."""
import pytest
from app import hf16_rules,hf16_skill_pro,skill_downloader as lib,skill_intelligence
from app.cp07_adaptive_capsule import build,size
from app.cp07_unified_router import RouteError,digest
from test_hf16_p324 import MIT,REPO,COMMIT

@pytest.fixture
def home(tmp_path,monkeypatch):
    item=lib.item_for(tmp_path/'github_skills',REPO)
    monkeypatch.setattr(lib.old,'registry',lambda pro=False:[item])
    return tmp_path

def make(home,task='SHOT_DIRECTION',provider='GPT',**kw):
    args=dict(provider=provider,mode='FULL MULTI-AI')|kw
    return build(home,'P1',task,{'project':{'idea':'xuyên không camera dialogue'},'locked_dialogue':['Đừng đi!']},
                 'Preserve locked dialogue.',**args)

@pytest.mark.parametrize('provider',['GPT','CLAUDE','GEMINI','MUSE'])
def test_task_specific_roles_and_integrity(home,monkeypatch,provider):
    roles=[];original=skill_intelligence.retrieve
    def watch(cache,task,selected,*a,**kw):
        roles.append(set(selected));return original(cache,task,selected,*a,**kw)
    monkeypatch.setattr(skill_intelligence,'retrieve',watch)
    body,r=make(home,provider=provider)
    assert roles==[hf16_skill_pro.ROLES['SHOT_DIRECTION']]
    assert body['context']['locked_dialogue']==['Đừng đi!']
    assert body['instruction']=='Preserve locked dialogue.'
    assert r['body_sha256']==digest(body) and r['body_bytes']==size(body)
    assert r['sha256']==digest({k:v for k,v in r.items() if k!='sha256'})
    assert r['optional_bytes']<=r['optional_budget_bytes'] and not r['dispatch_authorized']
    assert all(x['text_sha256']==hf16_rules.hashlib.sha256(x['text'].encode()).hexdigest()
               for x in body.get('skill_reference_data',{}).get('references',[]))

def test_new_library_source_retrieved_by_content(home):
    cache=home/'github_skills';new=lib.add_repo(cache,'new/unknown',['screenplay'])
    item=lib.item_for(cache,new)
    lib.install(cache,item,{'LICENSE':MIT,'camera.md':b'Camera cinematography lens focus tracking dolly aperture framing eyeline.'},
                COMMIT,'TEST')
    body,r=make(home,provider='CLAUDE')
    assert any(x.get('source')==new and x.get('path')=='camera.md' for x in body['skill_reference_data']['references'])
    assert lib.load_version(cache,new)[0]['eligible_markdown']==1

def test_package_and_fact_tasks_no_duplicate_optional_capsule(home,monkeypatch):
    def no(*a,**kw):pytest.fail('must not retrieve optional skill')
    monkeypatch.setattr(hf16_skill_pro,'capsule',no)
    for task in ('SCREENPLAY_PACKAGE','FACT_AUDIT','FACT_CHECK','RESEARCH_PLAN'):
        body,r=make(home,task)
        assert 'skill_reference_data' not in body and r['optional_bytes']==0

def test_serialized_overhead_drops_only_whole_optional_references(home,monkeypatch):
    text='\\n"đ"*'*120
    ref={'id':'FIXTURE','text':text,'text_sha256':hf16_rules.hashlib.sha256(text.encode()).hexdigest()}
    monkeypatch.setattr(hf16_skill_pro,'capsule',lambda *a,**kw:{'references':[ref],'upstream':[],
                        'text_bytes':len(text.encode()),'metadata':'x'*5000})
    base,rec=make(home,reference_cap=0)
    body,r=make(home,reference_cap=2000,envelope_limit=rec['body_bytes']+2000)
    assert body==base and r['omitted_after_retrieval']==[{'id':'FIXTURE','reason':'SERIALIZED_ENVELOPE_BUDGET'}]

def test_exact_duplicate_and_metadata_consistency(home,monkeypatch):
    text='Reference camera guidance';h=hf16_rules.hashlib.sha256(text.encode()).hexdigest()
    first={'id':'github_skills/a/ref.md','text':text,'text_sha256':h}
    second=dict(first,id='github_skills/b/ref.md')
    monkeypatch.setattr(hf16_skill_pro,'capsule',lambda *a,**kw:{'references':[first,second],
        'upstream':[{'files':[first['id'],second['id']]}],'retrieval':{'selected_sections':2}})
    body,r=make(home)
    cap=body['skill_reference_data']
    assert cap['references']==[first] and cap['upstream'][0]['files']==[first['id']]
    assert cap['retrieval']['selected_sections']==1
    assert r['omitted_after_retrieval']==[{'id':second['id'],'reason':'DUPLICATE_TEXT_SHA256'}]

def test_mandatory_oversize_and_unauthorized_fail_before_retrieval(home,monkeypatch):
    def no(*a,**kw):pytest.fail('must not retrieve')
    monkeypatch.setattr(hf16_skill_pro,'capsule',no)
    with pytest.raises(RouteError,match='MANDATORY_CONTEXT_TOO_LARGE'):make(home,envelope_limit=1)
    with pytest.raises(ValueError,match='PROVIDER_NOT_ALLOWED'):make(home,mode='MUSE ONLY')

def test_reference_hash_rejected(home,monkeypatch):
    monkeypatch.setattr(hf16_skill_pro,'capsule',lambda *a,**kw:{'references':[{'id':'R','text':'bad','text_sha256':'a'*64}]})
    with pytest.raises(RouteError,match='REFERENCE_HASH'):make(home)
