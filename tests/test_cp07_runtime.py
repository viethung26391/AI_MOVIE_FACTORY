"""All nine modes through existing compiler using real adapters/fake I/O."""
import json
from pathlib import Path
import pytest
from fixture_legacy_direct import legacy_fake_direct
from app import hf16_rules,gpt_gateway_link as link
from app.hf15_auto import GPTTransport
from app.hf16_ai_router import MuseText,MULTI_MODES,production_allowlist
from app.ai_provider_adapters import ClaudeTextAdapter,GeminiTextAdapter,ClaudeHttpTransport,GeminiHttpTransport,AdapterError
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_production_policy import normalize
from app.hf16_muse_screenplay import finish
from test_cp07_screenplay_package import prepared

class Gpt:
    def __init__(self,pid,result,calls):self.pid=pid;self.result=result;self.calls=calls
    def catalog(self):return {'api_submissions':True,'gateway_id':'a'*32},[{'id':'A','connected':True,'models':[('gpt-test','test')]}],None
    def call(self,path,body=None):
        if path=='/jobs':
            self.calls.append('GPT');assert body['model']=='gpt-test' and 'JSON' in body['prompt'];return {'job_id':'b'*32}
        if path=='/health':return {'gateway_id':'a'*32}
        if path.startswith('/jobs/by-idem/'):return {'id':'b'*32}
        return {'id':'b'*32,'account':'A','model':'gpt-test','project':self.pid,'kind':'TEXT','state':'COMPLETED','answer':json.dumps(self.result)}

class Muse:
    def __init__(self,result,calls):self.result=result;self.calls=calls;self.job=None
    def _request(self,method,path,**kw):
        if path.endswith('/capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
        if method=='POST':
            self.calls.append('MUSE');self.job=kw['json'];return {}
        raw=json.dumps(self.result)
        return {'id':self.job['id'],'prompt_sha256':self.job['prompt_sha256'],'state':'COMPLETED','text':raw,'output_sha256':link.sha(raw.encode())}

class Reply:
    ok=True;status_code=200
    def __init__(self,data):self.data=data
    def json(self):return self.data

class Session:
    def __init__(self,provider,result,calls):self.provider=provider;self.result=result;self.calls=calls
    def post(self,url,**kw):
        self.calls.append(self.provider);assert kw['allow_redirects'] is False
        if self.provider=='CLAUDE':
            ctx=json.loads(kw['json']['messages'][0]['content'])['context']
            assert ctx['curated_rules']['rules'] and 'instruction' in ctx
            return Reply({'content':[{'type':'text','text':json.dumps(self.result)}],'stop_reason':'end_turn'})
        part=kw['json']['contents'][0]['parts']
        assert len(part)==1 and set(part[0])=={'text'}
        ctx=json.loads(part[0]['text'])['context']
        assert ctx['curated_rules']['rules'] and 'instruction' in ctx
        return Reply({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(self.result)}]}}]})

def factory(home,pid,mode,result,calls):
    selected=production_allowlist(mode,['CLAUDE','GEMINI','MUSE'] if mode=='AUTO SMART PRO' else None)
    order=[x for x in ('CLAUDE','GEMINI','GPT','MUSE') if x in selected]
    policy=normalize(mode,enabled_providers=sorted(selected),priority=order,creativity='FAST')
    root=home/'hf16'/pid/'runtime_test'
    configs={}
    for provider in selected:
        if provider=='GPT':t=GPTTransport(Gpt(pid,result,calls),'A','gpt-test','high',pid,root/'gpt')
        elif provider=='MUSE':t=MuseText(Muse(result,calls),home,pid,root/'muse')
        elif provider=='CLAUDE':t=ClaudeTextAdapter(home,pid,model='claude-test',policy=mode,enabled_providers=selected,transport=ClaudeHttpTransport('synthetic',session=Session(provider,result,calls)))
        else:t=GeminiTextAdapter(home,pid,model='gemini-test',policy=mode,enabled_providers=selected,transport=GeminiHttpTransport('synthetic',session=Session(provider,result,calls)))
        configs[provider]={'connection_id':provider+'_1','transport':t,'ready':lambda:True}
    return RuntimeEndpoints(home,pid,policy,configs),order

@pytest.mark.parametrize('mode',MULTI_MODES)
def test_nine_modes_actual_adapters_and_compiler(tmp_path,prepared,mode):
    db,pid,rec,result=prepared;calls=[]
    runtime,order=factory(tmp_path,pid,mode,result,calls)
    out=finish(db,rec,runtime.screenplay())
    assert out['state']=='DRAFT_READY',out
    assert calls==[order[0]] and out['creative_provider']==order[0]
    assert finish(db,rec,runtime.screenplay())==out and calls==[order[0]]
    assert runtime.direction().mode==mode and runtime.doctor().policy['mode']==mode
    assert runtime.revision().policy['mode']==mode and runtime.post().policy['mode']==mode
    assert not db.proposals(pid)

def test_new_rule_tasks():
    for task in ('SCREENPLAY_PACKAGE','SCENE_CONSULTATION'):
        bundle=hf16_rules.route(task);assert bundle['task']==task and len(bundle['rules'])>1

def test_distinct_logical_tasks_do_not_reuse_direct_ledger(tmp_path):
    from app.cp07_unified_router import UnifiedTextRouter
    from app.cp07_endpoint_bridge import direct_endpoint
    calls=[]
    a=ClaudeTextAdapter(tmp_path,'P',policy='CLAUDE + MUSE',transport=lambda *x:calls.append(1) or {'ok':True})
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':direct_endpoint(a,'C1',ready=lambda:True)})
    for tid in ('T1','T2','T1'):r.run(tid,'SCREENPLAY',{},'JSON',mode='CLAUDE + MUSE')
    assert len(calls)==2 and {x['request_id'] for x in a.ledger.records()}=={'T1','T2'}

def test_selected_connections_required(tmp_path):
    with pytest.raises(ValueError,match='SELECTED_CONNECTIONS'):
        RuntimeEndpoints(tmp_path,'P',normalize('MUSE ONLY'),{})

def test_gemini_no_media_no_truncated_response():
    calls=[]
    class Bad:
        def post(self,*a,**kw):
            calls.append(1);return Reply({'candidates':[{'finishReason':'MAX_TOKENS'}]})
    t=GeminiHttpTransport('synthetic',session=Bad())
    with pytest.raises(AdapterError,match='TEXT ONLY'):t('SCREENPLAY',{'inlineData':{}},'gemini-test')
    assert not calls
    with pytest.raises(AdapterError,match='incomplete'):t('SCREENPLAY',{},'gemini-test')
    assert calls==[1]


@pytest.mark.parametrize('backend', ['HUB','INVALID'])
def test_unaccepted_gateway_backend_blocks_before_path_or_pool(backend):
    from app.cp07_hub_boundary import HubNotReady
    class NoTouch:
        def __fspath__(self):raise AssertionError('must not touch project path')
    for create in (
        lambda: RuntimeEndpoints(NoTouch(),None,None,None,backend=backend),
        lambda: RuntimeEndpoints.from_pool(NoTouch(),None,None,None,None,backend=backend),
    ):
        with pytest.raises(HubNotReady):create()
