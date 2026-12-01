"""Production RuntimeEndpoints with actual DPAPI, compiler and fake HTTP."""
import os
import pytest
from fixture_legacy_direct import legacy_fake_direct
from app.cp07_pool_config import PoolConfiguration
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_production_policy import normalize
from app.cp07_unified_router import UnifiedTextRouter,RouteError,plan_route
from app.hf16_ai_router import MULTI_MODES,production_allowlist,MuseText
from app.hf15_auto import GPTTransport
from app.hf16_muse_screenplay import finish
from app.ai_provider_adapters import ClaudeHttpTransport,GeminiHttpTransport
from test_cp07_runtime import Gpt,Muse,Session
from test_cp07_screenplay_package import prepared
from test_cp07_api_pool import cap
from test_cp07_pool_endpoint import success

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows DPAPI required')

def service(home,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(home/'localappdata'))
    s=PoolConfiguration(home,clock=lambda:100000)
    config={'providers':{},'groups':{},'connections':{}}
    for i,p in enumerate(('CLAUDE','GEMINI')):
        cid=p+'_1';gid=p+'_G';model=p.lower()+'-test'
        s.vault.register(cid,'fixture-key-'+cid,provider=p,group_id=gid,model_id=model,
                         base_url='https://api.anthropic.com' if p=='CLAUDE' else None,
                         enabled=True,expected_revision=i,max_output_tokens=100)
        limits=cap();limits.update(tpm=None,tpd=None)
        config['providers'][p]=dict(limits)
        config['groups'][gid]={'provider':p,'limits':dict(limits)}
        config['connections'][cid]={'provider':p,'group_id':gid,'model_id':model,'limits':dict(limits),'enabled':True}
    pool=s.synchronize(config,expected_vault_revision=2)
    for cid in config['connections']:pool.set_health(cid,'READY')
    return s,pool,config

def runtime(home,pid,mode,result,calls,s):
    selected=production_allowlist(mode,['CLAUDE','GEMINI','MUSE'] if mode=='AUTO SMART PRO' else None)
    order=[p for p in ('CLAUDE','GEMINI','GPT','MUSE') if p in selected]
    policy=normalize(mode,enabled_providers=sorted(selected),priority=order,creativity='FAST')
    gateways={};models={};root=home/'hf16'/pid/'runtime_test'
    for p in selected:
        if p=='GPT':t=GPTTransport(Gpt(pid,result,calls),'A','gpt-test','high',pid,root/'gpt')
        elif p=='MUSE':t=MuseText(Muse(result,calls),home,pid,root/'muse')
        else:
            models[p]=p.lower()+'-test';continue
        gateways[p]={'connection_id':p+'_1','transport':t,'ready':lambda:True}
    rt=RuntimeEndpoints.from_pool(home,pid,policy,gateways,models,configuration=s)
    return rt,order

def fake_http(rt,result,calls):
    for p,ep in rt.pooled_endpoints.items():
        for t in ep.transports.values():t.session=Session(p,result,calls)

@pytest.mark.parametrize('mode',MULTI_MODES)
def test_all_modes_pool_runtime_compiler(tmp_path,monkeypatch,prepared,mode):
    db,pid,rec,result=prepared;calls=[]
    s,pool,config=service(tmp_path,monkeypatch)
    rt,order=runtime(tmp_path,pid,mode,result,calls,s);fake_http(rt,result,calls)
    out=finish(db,rec,rt.screenplay())
    assert out['state']=='DRAFT_READY',out
    assert calls==[order[0]] and out['creative_provider']==order[0]
    assert finish(db,rec,rt.screenplay())==out and calls==[order[0]]
    assert rt.direction().mode==mode and rt.doctor().policy['mode']==mode
    assert rt.revision().policy['mode']==mode and rt.post().policy['mode']==mode
    assert set(rt.pooled_endpoints)==set(rt.policy['enabled_providers'])&{'CLAUDE','GEMINI'}

def test_vault_edit_after_prepare_blocks_and_cancels(tmp_path,monkeypatch):
    s,pool,config=service(tmp_path,monkeypatch);calls=[]
    rt,_=runtime(tmp_path,'P','CLAUDE + MUSE',{'ok':True},calls,s)
    fake_http(rt,{'ok':True},calls)
    ep=rt.pooled_endpoints['CLAUDE'];plan=plan_route('CLAUDE + MUSE','SCREENPLAY')
    go=ep.prepare('T1',plan,{},'Write JSON');assert go
    s.vault.set_enabled('CLAUDE_1',False,expected_revision=2)
    with pytest.raises(RouteError,match='METADATA_MISMATCH'):go()
    assert not calls and pool.snapshot()['providers']['CLAUDE']['usage']['concurrency']==0
    config['connections']['CLAUDE_1']['enabled']=False
    s.synchronize(config,expected_vault_revision=3,expected_binding=pool.binding())

def test_new_key_reconnect_same_project_contract(tmp_path,monkeypatch):
    s,pool,config=service(tmp_path,monkeypatch);calls=[]
    rt,_=runtime(tmp_path,'P','CLAUDE + MUSE',{'ok':True},calls,s)
    old=rt.endpoints['CLAUDE'].connection_id
    s.vault.register('CLAUDE_2','fixture-key-CLAUDE_2',provider='CLAUDE',group_id='CLAUDE_G',
                     model_id='claude-test',base_url='https://api.anthropic.com',
                     enabled=True,max_output_tokens=100,expected_revision=2)
    config['connections']['CLAUDE_2']=dict(config['connections']['CLAUDE_1'])
    q=s.synchronize(config,expected_vault_revision=3,expected_binding=pool.binding())
    fake_http(rt,{'ok':True},calls)
    with pytest.raises(RouteError,match='CONFIG_CHANGED'):
        UnifiedTextRouter(tmp_path,'P',rt.endpoints).run('T1','SCREENPLAY',{},'Write JSON',**rt.args())
    assert not calls
    fresh,_=runtime(tmp_path,'P','CLAUDE + MUSE',{'ok':True},calls,s)
    fake_http(fresh,{'ok':True},calls)
    assert fresh.endpoints['CLAUDE'].connection_id==old
    assert UnifiedTextRouter(tmp_path,'P',fresh.endpoints).run('T1','SCREENPLAY',{},'Write JSON',**fresh.args())=={'ok':True}
    assert calls==['CLAUDE']

def test_no_direct_provider_no_vault_required(tmp_path):
    t=MuseText(Muse({},[]),tmp_path,'P',tmp_path/'muse')
    r=RuntimeEndpoints.from_pool(tmp_path,'P',normalize('MUSE ONLY'),
        {'MUSE':{'connection_id':'M1','transport':t,'ready':lambda:True}}, {})
    assert set(r.endpoints)=={'MUSE'} and not r.pooled_endpoints

def test_pool_missing_model_refuses_no_silent_fallback(tmp_path,monkeypatch):
    s,pool,config=service(tmp_path,monkeypatch)
    t=MuseText(Muse({},[]),tmp_path,'P',tmp_path/'muse')
    with pytest.raises(RouteError,match='MODEL_NOT_CONFIGURED'):
        RuntimeEndpoints.from_pool(tmp_path,'P',normalize('CLAUDE + MUSE'),
            {'MUSE':{'connection_id':'M1','transport':t,'ready':lambda:True}},
            {'CLAUDE':'not-configured'},configuration=s)
