"""Pure local review of a saved draft after a refused package."""
import pytest
from app import cp07_saved_draft_review as review,gpt_gateway_link as link
from app.cp07_unified_router import digest,RouteError

def fixture(tmp_path,monkeypatch):
    pid='MOV_TEST';rid='REQ_TEST';rev=1
    request=tmp_path/'hf16'/pid/'prepared_screenplay_pilot'/rid/'REQUEST.zip'
    link.atomic(request,b'fixture-request')
    manifest={'project_id':pid,'request_id':rid,'base_revision':rev}
    sha=link.sha(request.read_bytes())
    owner={'policy':{'mode':'MUSE ONLY','enabled_providers':['MUSE']}}
    terminal={'provider':'MUSE','job_id':'a'*64,'output_sha256':'b'*64}
    rec=dict(manifest,state='REVIEW_REQUIRED',request_path=str(request),request_sha256=sha,terminal_refusal=terminal)
    link.save(review.owner_path(tmp_path,pid),owner)
    link.save(review.current_path(tmp_path,pid),rec)
    monkeypatch.setattr(review,'verified_checkpoint',lambda *_:(owner,rec))
    monkeypatch.setattr(review.link,'inspect',lambda raw,kind:manifest)
    base='PKG_'+digest({'request_id':rid,'project_id':pid,'request_sha256':sha})
    root=tmp_path/'hf16'/pid/'unified_text_v1'
    def route(tid,task,state):
        return {'schema':'CP07_UNIFIED_TEXT_V1','task_id':tid,'state':state,'provider':'MUSE',
                'plan':{'mode':'MUSE ONLY','task':task}}
    final=dict(route(base,'SCREENPLAY_PACKAGE','REFUSED'),refusal_job_id=terminal['job_id'],
               refusal_output_sha256=terminal['output_sha256'])
    draft={'schema':'HF16_CINEMA_DRAFT_V1','project_id':pid,
           'overview':{k:k for k in ('story','world','characters','environments','props','voices','sound')},
           'scenes':[{'id':'SC01','script':'Lời thoại gốc','continuity':'same','priority':True}]}
    link.save(root/(base+'.json'),final)
    link.save(root/(base+'_DRAFT.json'),dict(route(base+'_DRAFT','SCREENPLAY','COMPLETED'),result_sha256=digest(draft)))
    p=root/(base+'_DRAFT.result.json')
    link.save(p,draft)
    return pid,rev,p,root/(base+'.json')

def test_review_only_no_writes(tmp_path,monkeypatch):
    pid,rev,p,f=fixture(tmp_path,monkeypatch)
    before={str(x):x.read_bytes() for x in tmp_path.rglob('*') if x.is_file()}
    result=review.preview(tmp_path,pid,rev)
    assert result['production_approved'] is False and result['status']=='DRAFT_READ_ONLY_NOT_APPROVED'
    assert 'Lời thoại gốc' in review.render(result)
    assert before=={str(x):x.read_bytes() for x in tmp_path.rglob('*') if x.is_file()}

def test_changed_draft_and_refusal_are_rejected(tmp_path,monkeypatch):
    pid,rev,p,f=fixture(tmp_path,monkeypatch)
    with pytest.raises(RouteError,match='CURRENT_REVIEW'):review.preview(tmp_path,pid,rev+1)
    d=link.load(p);d['scenes'][0]['script']='changed';link.save(p,d)
    with pytest.raises(RouteError,match='RESULT_HASH'):review.preview(tmp_path,pid,rev)
    r=link.load(f);r['refusal_job_id']='c'*64;link.save(f,r)
    with pytest.raises(RouteError,match='REFUSAL_MISMATCH'):review.preview(tmp_path,pid,rev)
