"""Offline policy and bootstrap regression. Never submit upstream."""
import ast
from pathlib import Path
import pytest
from app import gpt_gateway_link as link

ROOT=Path(__file__).resolve().parents[1]

def test_entry_bootstrap_precedes_ui_import():
    for path in ('app/main.py','launch.py'):
        node=ast.parse((ROOT/path).read_text(encoding='utf-8'))
        calls=[n.lineno for n in ast.walk(node) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='configure_launch']
        imports=[n.lineno for n in ast.walk(node) if isinstance(n,ast.ImportFrom) and n.module in ('ui','app.ui')]
        assert calls and imports and min(calls)<min(imports)

@pytest.mark.parametrize('model',['gpt-6-CODEX','Work','GPT-WoRk-preview','codex-mini',None,''])
def test_block_before_transport(model,monkeypatch):
    client=link.Client('x'*32)
    def fail(*a,**kw):pytest.fail('network must not be reached')
    monkeypatch.setattr(client.opener,'open',fail)
    with pytest.raises(link.LinkError,match='GPT_CHAT_ONLY_POLICY'):
        client.call('/jobs',{'model':model})
    with pytest.raises(link.LinkError,match='GPT_CHAT_ONLY_POLICY'):
        client.submit(b'', 'A',model,'high','a'*64)

def test_chat_policy_parity():
    tree=ast.parse((ROOT/'gateway_gpt2api/auth_base.py').read_text(encoding='utf-8'))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='chat_model_allowed')
    namespace={}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'policy-only','exec'),namespace)
    for model in ('gpt-6.2-astra','gpt-6','m1','GPT-CODEX','Work',None,''):
        assert namespace['chat_model_allowed'](model)==link.chat_model_allowed(model)

def test_shared_gateway_copies_are_identical():
    for name in ('character_design.py','managed_common.py'):
        assert (ROOT/'app'/name).read_bytes()==(ROOT/'gateway_gpt2api'/name).read_bytes()
