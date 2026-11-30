"""Local-only terminal state evidence tests."""
from types import SimpleNamespace
import pytest
from app import cp07_package_status as status,gpt_gateway_link as link
from app.cp07_package_direction import task_id
from app.cp07_unified_router import RouteError
from app.hf15_auto import hash_obj

def fixture(tmp_path,monkeypatch):
    pid='MOV_TEST';sha='a'*64
    plan={'sha256':sha,'stages':[{'stage_id':'GLOBAL','kind':'MASTER_AND_GLOBAL'},
                               {'stage_id':'DOCUMENTS','kind':'DOCUMENTS_AND_QC'}]}
    monkeypatch.setattr(status,'inspect_plan',lambda *a:plan)
    tid=task_id(plan,0);task='PACKAGE_MASTER_PLAN'
    prompt='Design master';response="Sorry, I can't help you with this request right now."
    ps=link.sha(prompt.encode());rs=link.sha(response.encode())
    jid=hash_obj({'project':pid,'task':task,'prompt_sha256':ps,'account':None,'protocol':'HF16_TEXT_V1'})
    root=tmp_path/'hf16'/pid
    p=root/'runtime_studio'/'muse'/(jid+'.json')
    link.save(p,{'id':jid,'provider':'MUSE','task':task,'state':'COMPLETED','safe_retry':False,
                 'cleanup_pending':False,'send_boundary':True,'attempt':1,
                 'outbound_prompt':prompt,'prompt_sha256':ps,'text':response,'output_sha256':rs})
    link.save(root/'unified_text_v1'/(tid+'.json'),{'schema':'CP07_UNIFIED_TEXT_V1','task_id':tid,
              'plan':{'task':task,'mode':'MUSE ONLY'},'state':'REFUSED','provider':'MUSE',
              'refusal_job_id':jid,'refusal_output_sha256':rs})
    return pid,sha,p,tid,response

def test_status_no_write(tmp_path,monkeypatch):
    pid,sha,p,tid,response=fixture(tmp_path,monkeypatch)
    before={str(x):x.read_bytes() for x in tmp_path.rglob('*') if x.is_file()}
    report,evidence=status.status(tmp_path,pid,sha)
    assert report['status']=='TERMINAL_REVIEW_REQUIRED_NO_RESEND'
    assert report['jobs_submitted']==report['gateway_requests']==0
    assert report['stages'][1]['state']=='NOT_STARTED'
    assert report['stages'][0]['reason']=='NOT_PROVIDED_BY_PROVIDER'
    assert evidence[tid]['response']==response
    assert before=={str(x):x.read_bytes() for x in tmp_path.rglob('*') if x.is_file()}

def test_tamper_refused_response(tmp_path,monkeypatch):
    pid,sha,p,tid,response=fixture(tmp_path,monkeypatch)
    r=link.load(p);r['text']='changed';link.save(p,r)
    with pytest.raises(RouteError,match='REFUSAL_INTEGRITY'):status.status(tmp_path,pid,sha)

def test_execution_disabled_before_transport(tmp_path):
    from app.cp07_package_direction import execute
    with pytest.raises(RouteError,match='PROVIDER_REFUSAL_REVIEW_REQUIRED'):
        execute(SimpleNamespace(path=tmp_path/'studio.db'),'MOV_TEST','a'*64,None)
