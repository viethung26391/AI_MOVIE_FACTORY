"""Real Windows DPAPI with synthetic keys only; no HTTP."""
import os
import pytest
from app import managed_common
from app.cp07_api_vault import ApiVault
from app.cp07_unified_router import RouteError

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Real same-user Windows DPAPI required')
KEY='fixture-credential-001'
OTHER='fixture-credential-002'

@pytest.fixture
def vault(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'local'))
    return ApiVault(tmp_path/'studio')

def add(v,cid='C1',key=KEY,rev=0,**kw):
    return v.register(cid,key,expected_revision=rev,**(dict(provider='CLAUDE',group_id='G1',
                     model_id='nghi/claude-opus-5.5',base_url='https://api.nghimmo.com')|kw))

def test_real_dpapi_roundtrip_and_public_metadata(vault):
    v=vault;assert v.snapshot()['revision']==0
    s=add(v);assert s['revision']==1 and not s['connections']['C1']['enabled']
    assert KEY not in str(s) and KEY.encode() not in v.path.read_bytes()
    assert KEY.encode('utf-16-le') not in v.path.read_bytes()
    assert v.home not in v.path.parents
    reopened=ApiVault(v.home)
    assert reopened.snapshot()==s
    with pytest.raises(RouteError,match='SELECTION_MISMATCH'):
        reopened.build_transports('CLAUDE','nghi/claude-opus-5.5',['C1'],expected_revision=1)
    reopened.set_enabled('C1',True,expected_revision=1)
    t=reopened.build_transports('CLAUDE','nghi/claude-opus-5.5',['C1'],expected_revision=2)['C1']
    try:assert t._key==KEY and t.base=='https://api.nghimmo.com' and t.max_tokens==32768
    finally:t.session.close()

def test_duplicate_and_revision_conflict(vault):
    add(vault)
    raw=vault.path.read_bytes()
    with pytest.raises(RouteError,match='DUPLICATE_KEY'):add(vault,'C2',KEY,1)
    with pytest.raises(RouteError,match='REVISION_CONFLICT'):add(vault,'C2',OTHER,0)
    with pytest.raises(RouteError,match='CONNECTION_ID_USED'):add(vault,'C1',OTHER,1)
    assert vault.path.read_bytes()==raw

def test_disable_retire_and_new_id(vault):
    add(vault,enabled=True)
    with pytest.raises(RouteError,match='DISABLE_FIRST'):vault.retire('C1',expected_revision=1)
    vault.set_enabled('C1',False,expected_revision=1)
    s=vault.retire('C1',expected_revision=2)
    assert s['connections']=={} and s['retired_ids']==['C1']
    with pytest.raises(RouteError,match='CONNECTION_ID_USED'):add(vault,'C1',OTHER,3)
    assert add(vault,'C2',OTHER,3)['revision']==4

def test_gemini_official_only(vault):
    s=vault.register('G1',KEY,provider='GEMINI',group_id='GG',model_id='gemini-2.5-flash',
                     expected_revision=0,enabled=True,max_output_tokens=1000)
    with pytest.raises(RouteError,match='OFFICIAL_ONLY'):
        vault.register('G2',OTHER,provider='GEMINI',group_id='GG',model_id='gemini-2.5-flash',
                       base_url='https://example.com',expected_revision=1)
    t=vault.build_transports('GEMINI','gemini-2.5-flash',['G1'],expected_revision=s['revision'])['G1']
    try:assert t._key==KEY and t.max_output_tokens==1000
    finally:t.session.close()

def test_bad_origin_and_provider_rejected(vault):
    for url in ('http://example.com','https://user:pass@example.com','https://example.com/?key=x','https://example.com/path'):
        with pytest.raises(RouteError,match='HTTPS_ORIGIN'):add(vault,base_url=url)
    with pytest.raises(RouteError,match='TEXT_PROVIDER'):add(vault,provider='MUSE')
    assert not vault.path.exists()

def test_corruption_never_overwrites(vault):
    add(vault);vault.path.write_bytes(b'corrupt')
    with pytest.raises(RouteError,match='CANNOT_DECRYPT'):vault.snapshot()
    with pytest.raises(RouteError,match='CANNOT_DECRYPT'):add(vault,'C2',OTHER,1)
    assert vault.path.read_bytes()==b'corrupt'

def test_copy_to_other_home_rejected(vault,tmp_path):
    add(vault);other=ApiVault(tmp_path/'other-studio')
    other.path.write_bytes(vault.path.read_bytes())
    with pytest.raises(RouteError,match='CANNOT_DECRYPT'):other.snapshot()

def test_dpapi_failure_no_plaintext_fallback(vault,monkeypatch):
    def fail(*args):raise RuntimeError(KEY)
    monkeypatch.setattr(managed_common,'dpapi',fail)
    with pytest.raises(RouteError,match='SAVE_FAILED') as err:add(vault)
    assert KEY not in str(err.value) and not vault.path.exists()

def test_exact_selected_connections_and_stale_revision(vault):
    add(vault,enabled=True);add(vault,'C2',OTHER,1,enabled=True)
    with pytest.raises(RouteError,match='SELECTION_MISMATCH'):
        vault.build_transports('CLAUDE','nghi/claude-opus-5.5',['C1'],expected_revision=2)
    with pytest.raises(RouteError,match='REVISION_CONFLICT'):
        vault.build_transports('CLAUDE','nghi/claude-opus-5.5',['C1','C2'],expected_revision=1)
    ts=vault.build_transports('CLAUDE','nghi/claude-opus-5.5',['C1','C2'],expected_revision=2)
    try:assert {t._key for t in ts.values()}=={KEY,OTHER}
    finally:
        for t in ts.values():t.session.close()
