"""Real local V8.6 compiler and preflight with synthetic AI file map."""
import json
from pathlib import Path
import pytest
from app.storage import Store
from app import native, gpt_gateway_link as link, hf16_research as research
from app.hf16_muse_screenplay import finish
from app.cp07_screenplay_package import PreparedScreenplayEndpoint
from app.cp07_unified_router import TextEndpoint, RouteError
from examples.create_demo_r7_package import demo_r7

@pytest.fixture
def prepared(tmp_path):
    import zipfile
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Test fictional film','A fictional magical watch.',language='en-US')
        initial=tmp_path/'request.zip'
        native.export_request(db,pid,initial,workflow='V7',skill_v8=True)
        raw=initial.read_bytes()
        m=link.inspect(raw,'REQUEST')
        folder=tmp_path/'hf16'/pid/'prepared_screenplay_pilot'/m['request_id']
        req=folder/'REQUEST.zip';link.atomic(req,raw)
        with zipfile.ZipFile(req) as z:task=json.loads(z.read('task.json'))
        plan,docs=demo_r7(task)
        pack={'schema':research.SCHEMA,**{k:m[k] for k in ('project_id','request_id','base_revision')},
              'request_sha256':link.sha(raw),'status':'NOT_REQUIRED',
              'plan':{'schema':'HF16_RESEARCH_PLAN_V1','required':False,'reason_vi':'Phim hư cấu','topics':[]},
              'facts':[],'sources':[],'missing':[],'errors':[]}
        link.save(folder/'research_pack.json',pack)
        rec={k:m[k] for k in ('project_id','request_id','base_revision')}|{'request_path':str(req),'request_sha256':link.sha(raw),'evidence_sha256':research.hash_obj(pack),'cinema_mode':'FAST'}
        output=dict(docs);output['result.json']=plan
        # JSON documents must be objects; Markdown remains text.
        output={n:json.loads(v) if n.endswith('.json') and isinstance(v,str) else v for n,v in output.items()}
        yield db,pid,rec,{'files':output}
    finally:db.close()

def endpoint(home,pid,calls,result,provider='MUSE',failure=None):
    def invoke(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        if failure:raise failure
        return result
    return PreparedScreenplayEndpoint(home,pid,{provider:TextEndpoint(provider,'T1','test',lambda:True,invoke)},mode='MUSE ONLY' if provider=='MUSE' else provider+' + MUSE')

@pytest.mark.parametrize('provider',['MUSE','GPT','CLAUDE','GEMINI'])
def test_real_compiler_preflight_no_import(tmp_path,prepared,provider):
    db,pid,rec,result=prepared;calls=[]
    client=endpoint(tmp_path,pid,calls,result|{'_usage':{'input_tokens':10}},provider)
    out=finish(db,rec,client)
    assert out['state']=='DRAFT_READY',out
    assert out['creative_provider']==provider
    assert out['fact_audit']['state']=='NOT_REQUIRED'
    assert calls[0][0]=='SCREENPLAY_PACKAGE' and 'selected AI' in calls[0][2]
    assert not db.proposals(pid) and db.project(pid)['revision']==rec['base_revision']
    raw=Path(out['result_path']).read_bytes()
    assert link.inspect(raw,'PRODUCTION_PACKAGE')['request_id']==rec['request_id']
    assert finish(db,rec,client)==out and len(calls)==1

def test_timeout_no_repeat_or_legacy_takeover(tmp_path,prepared):
    db,pid,rec,result=prepared;calls=[]
    with pytest.raises(TimeoutError):
        finish(db,rec,endpoint(tmp_path,pid,calls,result,failure=TimeoutError()))
    with pytest.raises(RouteError,match='NO_RESEND'):
        finish(db,rec,endpoint(tmp_path,pid,calls,result))
    with pytest.raises(RouteError,match='NO_LEGACY_SEND'):
        finish(db,rec,object())
    assert len(calls)==1 and not db.proposals(pid)

def test_collaboration_not_silently_disabled(tmp_path,prepared):
    db,pid,rec,result=prepared;calls=[]
    with pytest.raises(RouteError,match='COLLABORATION_NOT_WIRED'):
        finish(db,dict(rec,cinema_mode='PRO'),endpoint(tmp_path,pid,calls,result))
    assert not calls

def test_invalid_filemap_not_imported_or_resent(tmp_path,prepared):
    db,pid,rec,result=prepared;calls=[]
    client=endpoint(tmp_path,pid,calls,{'files':{}})
    for _ in range(2):
        with pytest.raises(ValueError,match='compiler rejected'):
            finish(db,rec,client)
    assert len(calls)==1 and not db.proposals(pid)

def test_prior_artifact_blocks_new_claim(tmp_path,prepared):
    db,pid,rec,result=prepared;calls=[]
    link.save(Path(rec['request_path']).parent/'old_job.json',{'state':'UNKNOWN'})
    with pytest.raises(RouteError,match='EXISTING_ARTIFACTS'):
        finish(db,rec,endpoint(tmp_path,pid,calls,result))
    assert not calls
