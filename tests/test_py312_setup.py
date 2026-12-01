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


def _managed_fixture(tmp_path, monkeypatch):
    from app import workspace_paths as w
    source=tmp_path/'source'
    source.mkdir()
    (tmp_path/'06. RUNTIME').mkdir()
    monkeypatch.setattr(w,'setup_workspace',lambda _:tmp_path.resolve())
    monkeypatch.setattr(m,'ROOT',source)
    return source


def _complete_model(path):
    from app.workspace_paths import MODEL_FILES
    path.mkdir(parents=True)
    for f in MODEL_FILES:(path/f).write_bytes(b'fixture')


def test_setup_model_reuses_complete_legacy(tmp_path,monkeypatch):
    from app import workspace_paths as w
    source=_managed_fixture(tmp_path,monkeypatch)
    old=source/'models'/w.DEFAULT_ASR_MODEL
    _complete_model(old)
    assert w.model_install_destination(source)==(old,False)
    assert not (tmp_path/'06. RUNTIME'/'MODELS').exists()


def test_new_model_and_build_route_no_source_write(tmp_path,monkeypatch):
    from app import workspace_paths as w
    source=_managed_fixture(tmp_path,monkeypatch)
    old=source/'models'/w.DEFAULT_ASR_MODEL
    old.mkdir(parents=True)
    (old/'model.bin').write_bytes(b'partial legacy')
    dest,download=w.model_install_destination(source)
    assert download and dest==tmp_path/'06. RUNTIME'/'MODELS'/w.DEFAULT_ASR_MODEL
    assert not dest.exists() and (old/'model.bin').read_bytes()==b'partial legacy'
    work,dist=w.build_destinations(source,'TEST')
    assert work==tmp_path/'06. RUNTIME'/'BUILD'/'TEST'
    assert dist==tmp_path/'04. OUTPUTS'/'EXPORTS'/'BUILDS'/'TEST'
    assert not work.exists() and not dist.exists()
    env=w.setup_environment(source)
    assert Path(env['TEMP']).is_relative_to(tmp_path/'06. RUNTIME')
    assert Path(env['PIP_CACHE_DIR']).is_relative_to(tmp_path/'06. RUNTIME')
    assert Path(env['HF_HUB_CACHE']).is_relative_to(tmp_path/'06. RUNTIME')
    assert not (source/'dist').exists()


def test_model_alias_keeps_old_partial_and_uses_managed(tmp_path,monkeypatch):
    import os
    from app import workspace_paths as w
    source=_managed_fixture(tmp_path,monkeypatch)
    old=source/'models';old.mkdir()
    link=tmp_path/'06. RUNTIME'/'MODELS'
    if os.name=='nt':w.make_junction(link,old)
    else:link.symlink_to(old,target_is_directory=True)
    path,download=w.model_install_destination(source)
    assert download and path==tmp_path/'06. RUNTIME'/'MODELS_MANAGED'/w.DEFAULT_ASR_MODEL
    assert not path.exists() and not list(old.iterdir())


def test_setup_rejects_redirected_build_and_model(tmp_path,monkeypatch):
    import os
    from app import workspace_paths as w
    source=_managed_fixture(tmp_path,monkeypatch)
    wrong=tmp_path/'wrong';wrong.mkdir()
    for name in ('BUILD','MODELS'):
        link=tmp_path/'06. RUNTIME'/name
        if os.name=='nt':w.make_junction(link,wrong)
        else:link.symlink_to(wrong,target_is_directory=True)
    with pytest.raises(PermissionError):w.build_destinations(source,'TEST')
    with pytest.raises(PermissionError):w.model_install_destination(source)
    assert not list(wrong.iterdir())


def test_install_model_and_build_explicit_commands(tmp_path,monkeypatch):
    from app import workspace_paths as w
    source=_managed_fixture(tmp_path,monkeypatch)
    monkeypatch.setattr(m,'setup_studio',lambda **kw:None)
    monkeypatch.setattr(m,'stamp',lambda:'TEST')
    calls=[]
    def run(args,**kw):
        calls.append((list(map(str,args)),kw))
        if 'PyInstaller' in args:
            p=Path(args[args.index('--distpath')+1])/'HungPV_Movie_Studio'
            p.mkdir(parents=True);(p/'HungPV_Movie_Studio.exe').touch()
    monkeypatch.setattr(m,'run',run)
    m.install_model()
    m.build_exe()
    model=str(tmp_path/'06. RUNTIME'/'MODELS'/w.DEFAULT_ASR_MODEL)
    assert any('snapshot_download' in ' '.join(a) and a[-1]==model for a,_ in calls)
    assert any('local_files_only=True' in ' '.join(a) and a[-1]==model for a,_ in calls)
    build=next(a for a,_ in calls if 'PyInstaller' in a)
    assert build[-1]==str(source/'HungPV_Movie_Studio.spec')
    assert '--specpath' not in build
    assert all(Path(kw['env']['TEMP']).is_relative_to(tmp_path/'06. RUNTIME') for _,kw in calls)


def test_managed_gateway_uses_verified_installation_not_live_data(tmp_path,monkeypatch):
    from app import workspace_paths as w, d_storage as d
    source=_managed_fixture(tmp_path,monkeypatch)
    old=tmp_path/'original';old.mkdir()
    live=tmp_path/'live';live.mkdir()
    monkeypatch.setattr(d,'read_policy',lambda _: {'muse_home':str(old)})
    monkeypatch.setattr(w,'read_layout',lambda *a,**k: {'muse_home':str(old)})
    monkeypatch.setenv('HUNGPV_MOVIE_HOME',str(live))
    monkeypatch.delenv('HUNGPV_MUSE_GATEWAY_HOME',raising=False)
    monkeypatch.delenv('HUNGPV_MUSE_KEY_SOURCE_HOME',raising=False)
    assert m.gateway_paths()==(old/'gateway'/'.venv_muse2api',old/'gateway'/'muse2api')
    monkeypatch.setenv('HUNGPV_MUSE_GATEWAY_HOME',str(live))
    with pytest.raises(RuntimeError,match='GATEWAY_HOME_MISMATCH'):m.gateway_paths()
