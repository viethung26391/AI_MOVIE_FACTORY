"""A2B managed updater: no running real gateway in tests."""
from contextlib import contextmanager
import pytest
from app import cp07_a2b_managed as m

@pytest.fixture
def env(tmp_path,monkeypatch):
    gw=tmp_path/'gw';gw.mkdir()
    baseline={n:m.sha(n.encode()) for n in m.BASE}
    for n in baseline:(gw/n).write_bytes(n.encode())
    payload={'payload/'+m.NATIVE:b'native','payload/'+m.TEXT:b'patched'}
    monkeypatch.setattr(m,'BASE',baseline)
    monkeypatch.setattr(m,'PACKAGE',{n:m.sha(raw) for n,raw in payload.items()})
    class Manager:
        directory=gw
        def __init__(self):self.calls=[];self.pid=12;self.block=False
        def managed_pid(self):return self.pid
        def port_busy(self):return self.pid is not None
        def stop(self):
            self.calls.append('stop')
            if self.block:raise RuntimeError('BUSY')
            self.pid=None
        def start(self):
            self.calls.append('start');self.pid=13;return {'pid':13}
    @contextmanager
    def reserve():yield
    def ready(manager,pid,patched):manager.calls.append(('ready',pid,patched))
    return Manager(),tmp_path/'backup',payload,reserve,ready

def test_stop_patch_restart_and_no_second_stop(env):
    manager,backup,data,reserve,ready=env
    assert m.deploy(manager,backup,data,reserve=reserve,ready=ready)=='APPLIED'
    assert manager.calls==['stop','start',('ready',13,True)]
    assert m.state(manager.directory)=='PATCHED'
    assert (backup/m.TEXT).read_bytes()==m.TEXT.encode()
    assert m.deploy(manager,backup,data,reserve=reserve,ready=ready)=='ALREADY_PATCHED_VERIFIED'
    assert manager.calls.count('stop')==1

def test_busy_no_patch(env):
    manager,backup,data,reserve,ready=env;manager.block=True
    with pytest.raises(RuntimeError,match='BUSY'):m.deploy(manager,backup,data,reserve=reserve,ready=ready)
    assert m.state(manager.directory)=='BASELINE' and not backup.exists() and manager.calls==['stop']

def test_unknown_listener_no_stop(env):
    manager,backup,data,reserve,ready=env;manager.pid=None
    with pytest.raises(RuntimeError,match='NO_STOP'):m.deploy(manager,backup,data,reserve=reserve,ready=ready)
    assert not manager.calls and not backup.exists()

def test_baseline_mismatch_before_stop(env):
    manager,backup,data,reserve,ready=env;(manager.directory/'engine.py').write_bytes(b'other')
    with pytest.raises(RuntimeError,match='BASELINE_SHA256'):m.deploy(manager,backup,data,reserve=reserve,ready=ready)
    assert not manager.calls

def test_port_guard_failure_restores_original_service(env):
    manager,backup,data,reserve,ready=env
    @contextmanager
    def busy():
        raise RuntimeError('PORT_BUSY')
        yield
    with pytest.raises(RuntimeError,match='PORT_BUSY'):m.deploy(manager,backup,data,reserve=busy,ready=ready)
    assert m.state(manager.directory)=='BASELINE'
    assert manager.calls==['stop','start',('ready',13,False)]

def test_reuse_verified_stage(tmp_path,monkeypatch):
    data={'payload/x.py':b'fixture'};monkeypatch.setattr(m,'PACKAGE',{n:m.sha(raw) for n,raw in data.items()})
    d=m.stage_package(tmp_path/'stage',data)
    assert m.verified_package(d)==data
    (d/'payload/x.py').write_bytes(b'changed')
    with pytest.raises(RuntimeError,match='SHA256'):m.verified_package(d)
