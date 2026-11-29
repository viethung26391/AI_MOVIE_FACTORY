"""Offline tests: no Windows execution, pip, network, or Muse account."""
from pathlib import Path
import pytest
import python312_setup as m


def old_env(tmp_path):
    p=tmp_path/'.venv';p.mkdir();(p/'pyvenv.cfg').write_text('version = 3.15.1');(p/'old.txt').write_text('original');return p


def fake_builder(monkeypatch):
    def run(args,**kw):
        p=Path(args[-1]);p.mkdir();(p/'pyvenv.cfg').write_text('version = 3.12');(p/'new.txt').write_text('new')
    monkeypatch.setattr(m,'run',run)
    monkeypatch.setattr(m,'env_ok',lambda p:(p/'new.txt').exists())


def test_migrate_preserves_old_env(tmp_path,monkeypatch):
    p=old_env(tmp_path);fake_builder(monkeypatch);seen=[]
    assert m.transactional_install(p,lambda exe:seen.append(exe))
    assert (p/'new.txt').exists() and not m.journal(p).exists()
    assert seen==[p/'Scripts'/'python.exe']
    assert next(tmp_path.glob('.venv_BEFORE_PY312_*')).joinpath('old.txt').read_text()=='original'


def test_install_failure_restores_old(tmp_path,monkeypatch):
    p=old_env(tmp_path);fake_builder(monkeypatch)
    def fail(p):raise RuntimeError('pip failure')
    with pytest.raises(RuntimeError,match='pip failure'):m.transactional_install(p,fail)
    assert (p/'old.txt').read_text()=='original'
    assert not m.journal(p).exists()
    assert next(tmp_path.glob('.venv_FAILED_PY312_*')).joinpath('new.txt').exists()


def test_interrupted_before_rename(tmp_path):
    p=old_env(tmp_path);m.write_journal(p,tmp_path/'.venv_BEFORE_PY312_x');m.recover(p)
    assert (p/'old.txt').exists() and not m.journal(p).exists()


def test_interrupted_after_rename(tmp_path):
    p=old_env(tmp_path);b=tmp_path/'.venv_BEFORE_PY312_x';m.write_journal(p,b);p.rename(b);p.mkdir();(p/'new.txt').write_text('partial')
    m.recover(p);assert (p/'old.txt').exists() and not m.journal(p).exists()


def test_new_env_failure(tmp_path,monkeypatch):
    p=tmp_path/'.venv';fake_builder(monkeypatch)
    def fail(p):raise RuntimeError('pip failure')
    with pytest.raises(RuntimeError):m.transactional_install(p,fail)
    assert not p.exists() and not m.journal(p).exists()


def test_refuse_unknown_folder(tmp_path):
    p=tmp_path/'.venv';p.mkdir();(p/'project.db').write_text('data')
    with pytest.raises(RuntimeError,match='recognizable'):m.transactional_install(p,lambda _:None)
    assert (p/'project.db').read_text()=='data'


def test_pending_blocks_new_install(tmp_path):
    p=old_env(tmp_path);m.write_journal(p,tmp_path/'.venv_BEFORE_PY312_x')
    with pytest.raises(RuntimeError,match='Interrupted'):m.transactional_install(p,lambda _:None)
    assert (p/'old.txt').exists()


def test_already_valid_no_rebuild(tmp_path,monkeypatch):
    p=old_env(tmp_path);monkeypatch.setattr(m,'env_ok',lambda _:True)
    assert not m.transactional_install(p,lambda _:pytest.fail('install'))
    assert (p/'old.txt').exists()


def test_gateway_busy_refuses_migration(tmp_path,monkeypatch):
    p=old_env(tmp_path);source=tmp_path/'muse2api';source.mkdir();(source/'app.py').touch();(source/'requirements.txt').touch()
    monkeypatch.setattr(m,'gateway_paths',lambda:(p,source));monkeypatch.setattr(m,'env_ok',lambda _:False);monkeypatch.setattr(m,'gateway_stopped',lambda:False)
    with pytest.raises(RuntimeError,match='Port 18610 busy'):m.setup_gateway()
    assert (p/'old.txt').exists()


def test_install_dependencies_and_checks(monkeypatch):
    commands=[];monkeypatch.setattr(m,'run',lambda args,**kw:commands.append(list(args)))
    m.install_studio('python312',True)
    assert all(c[0]=='python312' for c in commands)
    assert m.AUDIO[0] in commands[0] and m.AUDIO[1] in commands[0]
    assert commands[1][-1]=='check' and commands[-1][-1]==m.AUDIO_IMPORTS


def test_restore_after_success_preserves_both(tmp_path,monkeypatch):
    p=old_env(tmp_path);fake_builder(monkeypatch);m.transactional_install(p,lambda _:None)
    monkeypatch.setattr('builtins.input',lambda _:'YES');m.restore_previous(p)
    assert (p/'old.txt').exists() and next(tmp_path.glob('.venv_AFTER_PY312_*')).joinpath('new.txt').exists()
