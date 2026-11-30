"""A3C3A actual V8.6 compiler and isolated preflight; synthetic content only."""
import json,io,zipfile
from pathlib import Path
import pytest
from app import cp07_creative_package_preview as p,gpt_gateway_link as link
from app.cp07_unified_router import RouteError,digest
from test_cp07_screenplay_package import prepared
from test_cp07_markdown_draft_bridge import example

def source(rec):
    q,r,m,_=example()
    q['prompt']+='\n'+p.source_marker(Path(rec['request_path']).read_bytes())
    q['prompt_sha256']=link.sha(q['prompt'].encode())
    r['prompt_sha256']=q['prompt_sha256']
    r['fingerprint']=link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode())
    return q,r,m

def test_real_compiler_preview_no_import(prepared):
    db,pid,rec,result=prepared
    q,r,m=source(rec);before=db.db.total_changes
    enriched,c,prompt=p.prepare(db,rec,q,r,m)
    with zipfile.ZipFile(io.BytesIO(enriched)) as z:
        a=json.loads(z.read('context/hf16_collaboration.json'))['advice']
        assert a['gpt_draft']['scenes'][0]['script']=='Scene one: Bird lands.\n'
        assert a['source_mapping']['source_sha256']==m['source_sha256']
    assert p.prepare(db,rec,q,r,m)[1]==c
    assert 'Bird lands' in prompt
    data,report=p.compile_preview(db,rec,q,r,m,{'context_sha256':c['sha256'],'filemap':result})
    assert report['status']=='TECHNICAL_PREFLIGHT_PASS_NOT_APPROVED',report
    assert report['result_sha256']==link.sha(data)
    assert report['sha256']==digest({k:v for k,v in report.items() if k!='sha256'})
    assert not report['import_authorized'] and not report['production_authorized']
    assert report['creative_equivalence']=='NOT_VERIFIED' and report['fact_audit']=='NOT_RUN'
    assert link.inspect(data,'PRODUCTION_PACKAGE')['request_id']==rec['request_id']
    assert not db.proposals(pid) and db.db.total_changes==before

def test_context_changed_no_compile(prepared):
    db,pid,rec,result=prepared;q,r,m=source(rec)
    with pytest.raises(RouteError,match='CONTEXT_MISMATCH'):
        p.compile_preview(db,rec,q,r,m,{'context_sha256':'0'*64,'filemap':result})
    assert not db.proposals(pid)

def test_wrong_source_scope(prepared):
    db,pid,rec,result=prepared;q,r,m,_=example()
    with pytest.raises(RouteError,match='SOURCE_SCOPE'):p.prepare(db,rec,q,r,m)

def test_refusal_and_previous_router_blocked(prepared):
    db,pid,rec,result=prepared;q,r,m=source(rec)
    with pytest.raises(RouteError,match='EXISTING_EXECUTION'):
        p.prepare(db,dict(rec,terminal_refusal={'job_id':'old'}),q,r,m)
    link.save(db.path.parent/'hf16'/pid/'unified_text_v1'/'old.json',{'state':'REFUSED'})
    with pytest.raises(RouteError,match='EXISTING_EXECUTION'):p.prepare(db,rec,q,r,m)

def test_refused_artifact_blocked(prepared):
    db,pid,rec,result=prepared;q,r,m=source(rec)
    r['response_source']='CHAT_REFUSAL'
    with pytest.raises(RouteError,match='REFUSED'):p.prepare(db,rec,q,r,m)

def test_invalid_filemap_rejected(prepared):
    db,pid,rec,result=prepared;q,r,m=source(rec)
    _,c,_=p.prepare(db,rec,q,r,m)
    with pytest.raises(ValueError,match='compiler rejected'):
        p.compile_preview(db,rec,q,r,m,{'context_sha256':c['sha256'],'filemap':{'files':{}}})
    assert not db.proposals(pid)
