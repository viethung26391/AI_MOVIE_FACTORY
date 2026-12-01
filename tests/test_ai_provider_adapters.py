import pytest
from fixture_legacy_direct import legacy_fake_direct
from app.ai_provider_adapters import ClaudeTextAdapter,ClaudeHttpTransport,GeminiTextAdapter,AdapterError


def test_claude_http_rejects_unsafe_base_url(tmp_path):
    with pytest.raises(AdapterError,match='HTTPS'):
        ClaudeHttpTransport('SECRET_KEY_123456789012345',base_url='http://example.com')
    with pytest.raises(AdapterError,match='credentials'):
        ClaudeHttpTransport('SECRET_KEY_123456789012345',base_url='https://user:pass@example.com')


def test_claude_http_transport_parses_json_without_leaking_key(tmp_path):
    class Response:
        ok=True
        def json(self):return {'content':[{'type':'text','text':'{"ok":true}'}],'usage':{'input_tokens':3,'output_tokens':2}}
    class Session:
        def __init__(self):self.headers=None
        def post(self,*args,**kwargs):self.headers=kwargs['headers'];return Response()
    s=Session();t=ClaudeHttpTransport('SECRET_KEY_123456789012345',session=s)
    out=t('SCRIPT',{'idea':'x'},'model');assert out['ok'] is True and out['_usage']['input_tokens']==3
    assert 'x-api-key' in s.headers and s.headers['x-api-key'].startswith('SECRET_KEY')


def test_claude_adapter_persists_send_receive(tmp_path):
    calls=[]
    a=ClaudeTextAdapter(tmp_path,'P',transport=lambda task,ctx,model:calls.append((task,ctx,model)) or {'ok':True})
    assert a.generate_json('SCRIPT',{'idea':'x'})=={'ok':True};assert len(a.ledger.records())==1 and calls
    assert a.ledger.records()[0]['request']['policy_snapshot']['provider']=='CLAUDE'


def test_gemini_text_only_rejects_media_before_transport(tmp_path):
    calls=[];a=GeminiTextAdapter(tmp_path,'P',transport=lambda *x:calls.append(x) or {'ok':True})
    with pytest.raises(AdapterError,match='TEXT ONLY'):a.generate_json('SCRIPT',{'image':'x'})
    with pytest.raises(AdapterError,match='TEXT ONLY'):a.generate_json('SCRIPT',{'attachments':[{'url':'https://media.example/x.mp4'}]})
    assert not calls and not a.ledger.records()


def test_unknown_never_replays(tmp_path):
    n=[0]
    def fail(*args):n[0]+=1;raise TimeoutError('lost')
    a=ClaudeTextAdapter(tmp_path,'P',transport=fail)
    with pytest.raises(AdapterError):a.generate_json('SCRIPT',{'idea':'x'})
    with pytest.raises(ValueError,match='unresolved'):
        a.generate_json('SCRIPT',{'idea':'x'})
    assert n[0]==1
