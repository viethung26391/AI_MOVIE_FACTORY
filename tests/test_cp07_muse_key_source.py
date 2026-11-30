"""Isolated Studio can read an explicitly selected local gateway key."""
import pytest
from app import local_gateway as g

def setup_gateway(home,key):
    d=home/'gateway'/'muse2api';d.mkdir(parents=True)
    (d/'app.py').write_text('# fixture',encoding='utf-8')
    (d/'.env').write_text('MUSE2API_KEY='+key+'\n',encoding='utf-8')
    return d

def test_explicit_source_loads_with_autostart_disabled(tmp_path,monkeypatch):
    key='fixture-client-key-1234567890'
    home=tmp_path/'installed';folder=setup_gateway(home,key)
    other=setup_gateway(tmp_path/'isolated','different-client-key-123456')
    before=(folder/'.env').read_bytes()
    def forbidden(*a,**kw):raise AssertionError('No startup, vault or network permitted')
    monkeypatch.setattr(g,'start_muse',forbidden)
    monkeypatch.setattr(g,'start_gpt',forbidden)
    monkeypatch.setattr(g,'muse_vault',forbidden)
    keys=g.studio_muse_keys(other,environ={'HUNGPV_DISABLE_AUTO_GATEWAYS':'1','HUNGPV_MUSE_KEY_SOURCE_HOME':str(home)})
    assert keys=={'client':key,'admin':key}
    assert (folder/'.env').read_bytes()==before

def test_disabled_without_explicit_source_remains_isolated(tmp_path,monkeypatch):
    def forbidden(*a):raise AssertionError('No secret read')
    monkeypatch.setattr(g,'muse_keys',forbidden)
    assert g.studio_muse_keys(tmp_path,environ={'HUNGPV_DISABLE_AUTO_GATEWAYS':'1'})=={}

def test_normal_managed_source_unchanged(tmp_path):
    key='fixture-client-key-1234567890'
    folder=setup_gateway(tmp_path,key)
    assert g.studio_muse_keys(folder,environ={})=={'client':key,'admin':key}

def test_invalid_explicit_source_does_not_fallback(tmp_path,monkeypatch):
    def forbidden(*a):raise AssertionError('No fallback')
    monkeypatch.setattr(g,'muse_keys',forbidden)
    for source,code in [('relative','ABSOLUTE_REQUIRED'),(str(tmp_path/'missing'),'NOT_INSTALLED')]:
        with pytest.raises(g.m.ManagedError,match=code):
            g.studio_muse_keys(tmp_path,environ={'HUNGPV_MUSE_KEY_SOURCE_HOME':source})
