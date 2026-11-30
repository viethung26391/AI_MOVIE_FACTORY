"""General new-project context packing; never a retry of an existing refusal."""
import json
import pytest
from app.cp07_screenplay_context import compact,restore,VERSION,KEY,RULE
from app.hf16_rules import route
from app.hf15_auto import canonical
from app.cp07_unified_router import TextEndpoint,RouteError
from app.cp07_screenplay_package import PreparedScreenplayEndpoint
from app.hf16_muse_screenplay import finish
from app import gpt_gateway_link as link
from test_cp07_screenplay_package import prepared
from test_hf16_p326 import DRAFT,ADVICE
from pathlib import Path

def context():
    p={'title':'A garden','mode':'ANIMATED_REELS','idea':'A gardener plants flowers. '*50}
    rules=route('SCREENPLAY')
    return dict(project=p,title=p['title'],mode=p['mode'],idea=p['idea'],existing_scenes=[],
        task_contract={'duration':30,'dialogue':'vi-VN'},facts=[],
        request_documents={'context/project.json':json.dumps(p),'context/scenes.json':'[]',
        RULE:json.dumps(rules),'context/hf16_skill_capsule.json':'reference skill',
        'context/voice_bible.json':'[1, 2]'})

def test_compact_exact_and_reconstruct():
    src=context();out,report=compact(src,'Write draft')
    assert report['saved_bytes']>0 and report['deduplicated_rule_list']
    assert report['deduplicated_documents']==['context/project.json','context/scenes.json']
    assert 'idea' not in out and out['project']['idea']==src['idea']
    assert out['request_documents']['context/hf16_skill_capsule.json']=='reference skill'
    assert out['request_documents']['context/voice_bible.json']=='[1, 2]'
    restored=restore(out,route('SCREENPLAY')['rules'])
    for name in ('context/project.json','context/scenes.json',RULE):
        assert json.loads(restored['request_documents'][name])==json.loads(src['request_documents'][name])
        restored['request_documents'][name]=src['request_documents'][name]
    assert restored==src and KEY not in src

def test_nonidentical_and_duplicate_keys_retained():
    src=context();src['request_documents']['context/project.json']='{"idea":"different"}'
    src['request_documents']['context/scenes.json']='[{"x":1,"x":2}]'
    d=json.loads(src['request_documents'][RULE]);d['rules'][0]['instruction']+=' different'
    src['request_documents'][RULE]=json.dumps(d)
    out,report=compact(src,'Write draft')
    for name in ('context/project.json','context/scenes.json',RULE):
        assert out['request_documents'][name]==src['request_documents'][name]
    assert not report['deduplicated_rule_list']

def test_no_savings_keeps_original():
    src={'project':{'title':'A'},'title':'A'}
    out,report=compact(src,'Write draft')
    assert out==src and report['saved_bytes']==0

def test_rule_alias_changed_hash_rejected():
    out,_=compact(context(),'Write draft')
    with pytest.raises(RouteError,match='RULE_HASH'):restore(out,[])

def test_new_muse_draft_and_unchanged_final_compiler(tmp_path,prepared):
    db,pid,rec,result=prepared
    rec=dict(rec,cinema_mode='CINEMA MAX');calls=[]
    def invoke(task,ctx,instruction):
        calls.append((task,ctx))
        if task=='SCREENPLAY':return DRAFT
        if task=='SCENE_CONSULTATION':return ADVICE
        if task=='SCREENPLAY_PACKAGE':return result
        raise AssertionError(task)
    ep=TextEndpoint('MUSE','M1','fake',lambda:True,invoke)
    c=PreparedScreenplayEndpoint(tmp_path,pid,{'MUSE':ep},mode='MUSE ONLY',creativity='CINEMA MAX',draft_context_version=VERSION)
    out=finish(db,rec,c)
    assert out['state']=='DRAFT_READY',out
    report=link.load(Path(rec['request_path']).parent/'draft_context_compaction.json')
    assert report['semantic_equivalence_verified']
    assert calls[0][0]=='SCREENPLAY' and calls[-1][0]=='SCREENPLAY_PACKAGE'
    n=len(calls);assert finish(db,rec,c)==out and len(calls)==n
    old=PreparedScreenplayEndpoint(tmp_path,pid,{'MUSE':ep},mode='MUSE ONLY',creativity='CINEMA MAX')
    with pytest.raises(RouteError,match='OWNER_OR_POLICY_CHANGED'):finish(db,rec,old)
    assert len(calls)==n

def test_version_not_enabled_for_mixed_mode(tmp_path):
    with pytest.raises(RouteError,match='DRAFT_CONTEXT_POLICY'):
        PreparedScreenplayEndpoint(tmp_path,'MOV_TEST',{},mode='GPT + MUSE',creativity='PRO',draft_context_version=VERSION)


@pytest.mark.parametrize('documents',[None,[],{},'opaque reference'])
def test_project_aliases_preserve_optional_document_container(documents):
    src={'project':{'idea':'A gardener plants flowers. '*100},'request_documents':documents}
    src['idea']=src['project']['idea']
    out,report=compact(src,'Write draft')
    assert report['saved_bytes']>0
    assert out['request_documents']==documents
    assert restore(out,route('SCREENPLAY')['rules'])==src

def test_project_aliases_without_document_container():
    src={'project':{'idea':'A gardener plants flowers. '*100}}
    src['idea']=src['project']['idea']
    out,report=compact(src,'Write draft')
    assert report['saved_bytes']>0 and KEY in out
    assert 'request_documents' not in out
    assert restore(out,route('SCREENPLAY')['rules'])==src

def test_document_alias_requires_original_container():
    out,report=compact(context(),'Write draft')
    assert report['deduplicated_documents']
    del out['request_documents']
    with pytest.raises(RouteError,match='ALIAS_DOCUMENT_CONTAINER'):
        restore(out,route('SCREENPLAY')['rules'])
