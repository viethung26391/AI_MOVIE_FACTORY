"""Actual policy gates, no simulated authorization and no upstream traffic."""
import pytest
from app import cp07_credit_guard as credit
from app.ai_provider_adapters import ClaudeHttpTransport,GeminiHttpTransport,ClaudeTextAdapter,GeminiTextAdapter
from app.providers import GeminiClient
from app.cp07_endpoint_bridge import direct_endpoint,blocked_direct_endpoint
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint,RouteError,plan_route
from app.cp07_pool_endpoint import PoolEndpoint
from app import gpt_gateway_link as link

class NoSend:
    def post(self,*args,**kwargs):pytest.fail('NO_NETWORK_ALLOWED')

@pytest.mark.parametrize('task',['SCREENPLAY','SHOT_DIRECTION','TEXT','DIALOGUE_DRAFT'])
def test_no_claude_api_even_with_key(task):
    t=ClaudeHttpTransport('fixture',session=NoSend())
    with pytest.raises(credit.CreditPolicyBlocked,match='CLAUDE_'):t(task,{},'fixture')

def test_no_gemini_direct_or_legacy_api(monkeypatch):
    import requests
    monkeypatch.setattr(requests,'post',NoSend().post)
    t=GeminiHttpTransport('fixture',session=NoSend())
    with pytest.raises(credit.CreditPolicyBlocked,match='CHAT_ONLY'):t('TEXT',{},'fixture')
    with pytest.raises(credit.CreditPolicyBlocked,match='CHAT_ONLY'):GeminiClient('fixture').generate_result({}, {})

@pytest.mark.parametrize('adapter_type,provider',[(ClaudeTextAdapter,'CLAUDE'),(GeminiTextAdapter,'GEMINI')])
def test_no_new_adapter_receipt_when_blocked(tmp_path,adapter_type,provider):
    a=adapter_type(tmp_path,'P',transport=NoSend().post,policy=provider+' + MUSE')
    with pytest.raises(credit.CreditPolicyBlocked):a.generate_json('SCREENPLAY',{},request_id='T')
    assert a.ledger.records()==[]

@pytest.mark.parametrize('provider',['CLAUDE','GEMINI'])
def test_direct_gate_before_send_and_selected_muse_continues(tmp_path,provider):
    cls=ClaudeTextAdapter if provider=='CLAUDE' else GeminiTextAdapter
    a=cls(tmp_path,'P',policy=provider+' + MUSE',transport=NoSend().post)
    ep=direct_endpoint(a,'D1',ready=lambda:pytest.fail('blocked readiness'))
    muse=TextEndpoint('MUSE','M1','muse-fixture',lambda:True,lambda *args:{'ok':True})
    r=UnifiedTextRouter(tmp_path,'P',{provider:ep,'MUSE':muse})
    assert r.run('T','SCREENPLAY',{},'Write',mode=provider+' + MUSE')=={'ok':True}
    rec=link.load(r.root/'T.json')
    assert rec['state']=='COMPLETED' and rec['provider']=='MUSE'
    assert rec['decisions']==[{'provider':provider,'reason':credit.direct_block_reason(provider,'SCREENPLAY')}]
    assert a.ledger.records()==[]

@pytest.mark.parametrize('provider',['CLAUDE','GEMINI'])
def test_pool_direct_prepare_and_execute_cannot_bypass(tmp_path,provider):
    ep=object.__new__(PoolEndpoint);ep.provider=provider
    plan=plan_route(provider+' + MUSE','SCREENPLAY')
    with pytest.raises(credit.CreditPolicyBlocked):ep.prepare('T',plan,{},'Write')
    with pytest.raises(credit.CreditPolicyBlocked):ep.execute('T',plan,'','',{})

def test_blocked_placeholders_keep_declared_mode_and_no_provider_added(tmp_path):
    c=blocked_direct_endpoint('CLAUDE');g=blocked_direct_endpoint('GEMINI')
    assert c.connection_id=='POLICY_BLOCKED_CLAUDE' and not c.ready()
    calls=[]
    m=TextEndpoint('MUSE','M1','muse-fixture',lambda:True,lambda *args:calls.append('MUSE') or {'ok':True})
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':c,'GEMINI':g,'MUSE':m})
    assert r.run('T','SCREENPLAY',{},'Write',mode='CLAUDE + GEMINI + MUSE',priority=['CLAUDE','GEMINI','MUSE'])=={'ok':True}
    assert calls==['MUSE']
    assert len(link.load(r.root/'T.json')['decisions'])==2

def test_no_unselected_provider_added(tmp_path):
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':blocked_direct_endpoint('CLAUDE'),
        'GPT':TextEndpoint('GPT','G1','gpt-fixture',lambda:True,lambda *a:pytest.fail('unselected GPT'))})
    with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):
        r.run('T','SCREENPLAY',{},'Write',mode='CLAUDE + MUSE')

def test_pure_policy_scope():
    assert credit.direct_block_reason('CLAUDE','DIALOGUE_POLISH')=='CLAUDE_ZERO_BUDGET_BLOCKED'
    assert credit.direct_block_reason('CLAUDE','SCRIPT_DOCTOR')=='CLAUDE_DIALOGUE_ONLY'
    assert credit.direct_block_reason('GEMINI','TEXT')=='GEMINI_CHAT_ONLY_NO_DIRECT_API'
    with pytest.raises(credit.CreditPolicyBlocked):credit.direct_block_reason('OTHER')


def test_new_studio_blocked_direct_needs_no_api_vault_and_rebinds_exactly(tmp_path,monkeypatch):
    pytest.importorskip('PySide6')
    from types import SimpleNamespace
    from app import cp07_studio_ui as ui,cp07_pool_config
    from app.cp07_studio_candidate import connection_snapshot
    from app.cp07_production_policy import normalize
    def no_vault(*args,**kwargs):pytest.fail('Must not open unneeded vault')
    monkeypatch.setattr(cp07_pool_config,'PoolConfiguration',no_vault)
    panel=SimpleNamespace(st=SimpleNamespace(muse_client=lambda:SimpleNamespace(base='http://127.0.0.1:18610')))
    policy=normalize('CLAUDE + GEMINI + MUSE',priority=['CLAUDE','GEMINI','MUSE'])
    r=ui.assemble_runtime(panel,tmp_path,'P',policy,{'CLAUDE':None,'GEMINI':None})
    assert r.policy==policy and not r.pooled_endpoints
    assert set(r.endpoints)=={'CLAUDE','GEMINI','MUSE'}
    previous={'policy':policy,'connections':connection_snapshot(r)}
    again=ui.assemble_runtime(panel,tmp_path,'P',policy,{'CLAUDE':None,'GEMINI':None},previous=previous)
    assert connection_snapshot(again)==previous['connections']
    assert not again.pooled_endpoints

def test_historical_unified_cache_remains_readable_under_direct_block(tmp_path):
    # A synthetic completed historical router receipt, no actual API.
    old=TextEndpoint('CLAUDE','C1','old-model',lambda:True,lambda *args:{'historical':True})
    r=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':old})
    assert r.run('T','SCREENPLAY',{},'Write',mode='CLAUDE + MUSE')=={'historical':True}
    before=(r.root/'T.json').read_bytes()
    now=UnifiedTextRouter(tmp_path,'P',{'CLAUDE':blocked_direct_endpoint('CLAUDE')})
    assert now.run('T','SCREENPLAY',{},'Write',mode='CLAUDE + MUSE')=={'historical':True}
    assert (r.root/'T.json').read_bytes()==before
