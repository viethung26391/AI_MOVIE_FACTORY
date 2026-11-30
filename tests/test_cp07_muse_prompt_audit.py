"""Prompt sizing and existing exact receipt audit, without network."""
import json
import pytest
from app import gpt_gateway_link as link
from app.hf16_muse_contract import build
from app.hf15_auto import hash_obj
from app.cp07_muse_prompt_audit import measure_prompt,read_receipt,inspect_project
from test_cp07_studio_candidate import RefusingMuse,runtime
from app.cp07_studio_candidate import execute
from app.storage import Store

def test_measure_exact_bytes_and_duplicates():
    project={'title':'private-title','idea':'private-ý tưởng','mode':'ANIMATED_REELS'}
    ctx=dict(project=project,title=project['title'],existing_scenes=[],request_documents={
        'context/project.json':json.dumps(project,ensure_ascii=False,indent=2),
        'context/scenes.json':'[]','context/hf16_skill_capsule.json':'private-skill'})
    prompt,_=build('SCREENPLAY',ctx,'private-instruction')
    r=measure_prompt(prompt)
    assert r['prompt_bytes']==len(prompt.encode())
    assert r['instruction_and_header_bytes']+r['task_data_bytes']==r['prompt_bytes']
    assert len(r['exact_document_duplicates'])==2 and r['repeated_project_fields']==['title']
    assert r['token_count'] is None and 'private-' not in json.dumps(r)

def test_unstructured_prompt_and_malformed_context():
    assert measure_prompt('test')['format']=='UNSTRUCTURED'
    prompt,_=build('SCREENPLAY',{'request_documents':{'context/project.json':123}},'test')
    assert measure_prompt(prompt)['request_document_count']==1

def test_exact_rule_duplicate():
    from app.hf16_rules import route
    prompt,_=build('SCREENPLAY',{'request_documents':{'context/hf16_rule_bundle.json':json.dumps(route('SCREENPLAY'))}},'test')
    assert measure_prompt(prompt)['exact_rule_list_duplicate'] is True

def test_refused_project_report_no_http(tmp_path,monkeypatch):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('private-title','private-story',language='en-US')
        m=RefusingMuse(tmp_path,pid);r=runtime(tmp_path,pid,m)
        rec=execute(db,pid,r)
        assert rec['state']=='REVIEW_REQUIRED'
        def no_http(*a,**kw):raise AssertionError('HTTP forbidden')
        monkeypatch.setattr(m,'_request',no_http)
        report=inspect_project(tmp_path,pid)
        assert report['terminal_refusal_verified'] and len(report['jobs'])==2
        assert report['network_requests']==0 and report['paid_jobs_submitted']==0
        assert report['invalid_receipt_count']==0
        assert 'private-' not in json.dumps(report)
        assert len(m.calls)==2
        for j in report['jobs']:
            assert j['effective_max_prompt_bytes']==512000
    finally:db.close()

def test_tampered_receipt_rejected(tmp_path):
    pid='MOV_TEST';task='SCREENPLAY';prompt,_=build(task,{},'test')
    sha=link.sha(prompt.encode())
    jid=hash_obj({'project':pid,'task':task,'prompt_sha256':sha,'account':None,'protocol':'HF16_TEXT_V1'})
    p=tmp_path/(jid+'.json')
    link.save(p,{'id':jid,'task':task,'provider':'MUSE','outbound_prompt':prompt+'changed','prompt_sha256':sha})
    with pytest.raises(ValueError,match='PROMPT_IDENTITY'):read_receipt(p,pid)
