import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app import d_storage as d
from app import workspace_paths as w
import ACTIVATE_D_STORAGE as activate

def link_dir(link, target):
    if os.name == "nt":
        w.make_junction(link,target)
    else:
        link.symlink_to(target, target_is_directory=True)

def fixture_workspace(tmp_path):
    workspace = tmp_path/"workspace"
    source = workspace/"01. Muse Video"
    source.mkdir(parents=True)
    active = workspace/"02. DATA"/"LIVE_FILM"
    active.mkdir(parents=True)
    sqlite3.connect(active/"studio.db").close()
    for folder in ("03. MEDIA/LIVE_FILM","04. OUTPUTS/LIVE_FILM",
                   "07. BACKUPS/LIVE_FILM","08. LOGS/LIVE_FILM",
                   "06. RUNTIME/STUDIO_TEMP","08. LOGS/GATEWAYS","04. OUTPUTS/EXPORTS"):
        (workspace/folder).mkdir(parents=True)
    for alias, target in (("media","03. MEDIA/LIVE_FILM"),
                          ("backups","07. BACKUPS/LIVE_FILM"),
                          ("diagnostics","08. LOGS/LIVE_FILM")):
        link_dir(active/alias,workspace/target)
    return workspace,source,active

def test_physical_guard_blocks_outside_and_new_path_through_link(tmp_path):
    workspace=tmp_path/"workspace"
    workspace.mkdir()
    outside=tmp_path/"outside"
    outside.mkdir()
    guard=d.StorageGuard(workspace)
    assert guard.check(workspace/"new"/"film.mp4")==workspace/"new"/"film.mp4"
    with pytest.raises(PermissionError,match="D_STORAGE_OUTSIDE"):
        guard.check(outside/"film.mp4")
    link_dir(workspace/"escape",outside)
    with pytest.raises(PermissionError,match="D_STORAGE_OUTSIDE"):
        guard.check(workspace/"escape"/"new"/"film.mp4")
    with pytest.raises(PermissionError,match="D_STORAGE_OUTSIDE"):
        d.real_tree(workspace,workspace)

def test_valid_inside_junction_and_binding(tmp_path):
    workspace,source,active=fixture_workspace(tmp_path)
    roots=d.active_roots(source)
    assert roots["data"]==active
    d.real_tree(active,workspace)
    assert d.require_inside(active/"media"/"MOV_1"/"shot.mp4",workspace)==roots["media"]/"MOV_1"/"shot.mp4"

def test_guard_credentials_are_not_production_write_exception(tmp_path):
    workspace=tmp_path/"workspace"
    workspace.mkdir()
    vault=tmp_path/"vault"
    vault.mkdir()
    legacy=tmp_path/"gateway"
    legacy.mkdir()
    config=legacy/".env"
    g=d.StorageGuard(workspace,[vault],[config])
    assert g.check(vault/"connections.dpapi",credential=True)
    assert g.check(config,credential=True)
    with pytest.raises(PermissionError):
        g.check(vault/"video.mp4",credential=True)
    with pytest.raises(PermissionError):
        g.check(config)
    with pytest.raises(PermissionError):
        g.check(legacy/"stdout.log",credential=True)

def test_real_python_write_and_sqlite_guard_in_child(tmp_path):
    root=tmp_path/"workspace"
    root.mkdir()
    outside=tmp_path/"outside"
    outside.mkdir()
    script=r'''
import sys,sqlite3
from pathlib import Path
from app.d_storage import StorageGuard
root,outside=map(Path,sys.argv[1:])
sys.dont_write_bytecode=True
sys.addaudithook(StorageGuard(root).audit)
(root/"allowed.txt").write_text("yes")
sqlite3.connect(root/"allowed.db").close()
for action in (lambda:(outside/"blocked.txt").write_text("no"),
               lambda:sqlite3.connect(outside/"blocked.db"),
               lambda:sqlite3.connect((outside/"uri.db").as_uri(),uri=True),
               lambda:(root/"allowed.txt").rename(outside/"moved.txt"),
               lambda:(outside/"blocked_dir").mkdir()):
    try:action()
    except PermissionError:pass
    else:raise SystemExit("OUTSIDE WRITE NOT BLOCKED")
print("D_GUARD_CHILD_PASS")
'''
    r=subprocess.run([sys.executable,"-c",script,str(root),str(outside)],capture_output=True,text=True)
    assert r.returncode==0,r.stdout+r.stderr
    assert "D_GUARD_CHILD_PASS" in r.stdout
    assert not list(outside.iterdir())

def test_default_d_and_reject_original_override(tmp_path,monkeypatch):
    workspace,source,active=fixture_workspace(tmp_path)
    for key in ("HUNGPV_MOVIE_HOME","HUNGPV_D_STORAGE_ROOT","HUNGPV_WORKSPACE_LAYOUT_ACTIVE",
                "HUNGPV_GATEWAY_LOG_ROOT","HUNGPV_DISABLE_AUTO_GATEWAYS","TEMP","TMP","TMPDIR",
                "HF_HOME","TORCH_HOME","XDG_CACHE_HOME"):
        monkeypatch.setenv(key,"__isolated__")
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setattr(tempfile,"tempdir",tempfile.tempdir)
    monkeypatch.setattr(sys,"dont_write_bytecode",sys.dont_write_bytecode)
    d.configure_d_storage(source,{},install_guard=False)
    assert Path(os.environ["HUNGPV_MOVIE_HOME"])==active
    assert Path(os.environ["TEMP"])==workspace/"06. RUNTIME"/"STUDIO_TEMP"
    assert Path(os.environ["HUNGPV_GATEWAY_LOG_ROOT"])==workspace/"08. LOGS"/"GATEWAYS"
    monkeypatch.setenv("HUNGPV_MOVIE_HOME",str(tmp_path/"ORIGINAL"))
    with pytest.raises(PermissionError,match="D_STORAGE_ACTIVE_HOME_REQUIRED"):
        d.configure_d_storage(source,{},install_guard=False)

def test_archive_copy_failure_does_not_modify_original(tmp_path,monkeypatch):
    workspace=tmp_path/"workspace"
    (workspace/"07. BACKUPS").mkdir(parents=True)
    source=tmp_path/"original"
    source.mkdir()
    with sqlite3.connect(source/"studio.db") as db:
        db.execute("CREATE TABLE projects (id TEXT)")
        db.execute("INSERT INTO projects VALUES ('MOV_1')")
    (source/"media").mkdir()
    (source/"media"/"film.mp4").write_bytes(b"old film")
    before=activate.digest(source/"studio.db")
    def fail(*args,**kwargs):raise PermissionError("ACL unavailable")
    monkeypatch.setattr(activate,"private_archive_acl",fail)
    r=activate.archive_original(source,workspace)
    assert r["state"]=="SKIPPED"
    assert activate.digest(source/"studio.db")==before
    assert (source/"media"/"film.mp4").read_bytes()==b"old film"

def test_archive_data_copy_uses_no_gateway_or_login_profile():
    assert "gateway" not in activate.ARCHIVE_DIRS
    assert "muse_login_profiles" not in activate.ARCHIVE_DIRS

def test_d_policy_skips_original_when_ready(tmp_path,monkeypatch):
    workspace,source,active=fixture_workspace(tmp_path)
    legacy=workspace/"CP07_LIVE_FILM_01_DATA"
    link_dir(legacy,active)
    original=tmp_path/"missing-original"
    layout={"schema":1,"state":"READY","source_root":str(source),
            "muse_home":str(original),"gpt_source":str(source/"gateway_gpt2api"),
            "profiles":{"ORIGINAL":{"legacy":str(original)},"LIVE_FILM":{
                "legacy":str(legacy),"outputs":str(workspace/"04. OUTPUTS"/"LIVE_FILM")}}}
    activate.atomic_json(w.layout_file(source),layout)
    monkeypatch.setattr(d,"read_policy",lambda *_:{"state":"READY"})
    assert w.read_layout(source)==layout


@pytest.fixture
def managed_export(tmp_path,monkeypatch):
    workspace,source,active=fixture_workspace(tmp_path)
    monkeypatch.setenv("HUNGPV_D_STORAGE_ROOT",str(workspace))
    monkeypatch.setenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE","1")
    # Windows CI can be on another drive. Exercise the same path policy
    # independently from the production-only physical drive letter check.
    if os.name=="nt" and workspace.drive.upper()!="D:":
        pytest.skip("Managed physical-D path test requires D drive")
    return workspace,source,active

def test_managed_export_categories_and_source_defaults(managed_export):
    root,source,active=managed_export
    assert w.export_suggestion(active,"EDIT_PLAN.json")==root/"04. OUTPUTS"/"EXPORTS"/"EDIT_PLAN.json"
    assert w.export_suggestion(active,"diagnostic.zip","logs")==root/"08. LOGS"/"LIVE_FILM"/"diagnostic.zip"
    assert w.export_suggestion(active,"studio.sqlite","backups")==root/"07. BACKUPS"/"LIVE_FILM"/"studio.sqlite"
    target=str(root/"04. OUTPUTS"/"EXPORTS"/"selected.zip")
    assert w.validate_export_target(active,target)==target
    assert w.validate_export_target(active,"")== ""
    assert not Path(target).exists()

def test_managed_export_reject_wrong_roots_and_escaping_alias(managed_export,tmp_path):
    root,source,active=managed_export
    for target in (source/"out.zip",root/"02. DATA"/"ORIGINAL"/"out.zip",tmp_path/"outside.zip"):
        with pytest.raises(PermissionError):w.validate_export_target(active,str(target))
    with pytest.raises(PermissionError):w.export_directory(root/"02. DATA"/"ORIGINAL")
    outside=tmp_path/"outside";outside.mkdir()
    link_dir(root/"04. OUTPUTS"/"EXPORTS"/"escape",outside)
    with pytest.raises(PermissionError):
        w.validate_export_target(active,str(root/"04. OUTPUTS"/"EXPORTS"/"escape"/"out.zip"))
    assert not list(outside.iterdir())

def test_export_policy_incomplete_and_filename_traversal(managed_export,monkeypatch):
    root,source,active=managed_export
    for name in ("../bad.zip",r"..\bad.zip","C:bad.zip",".."):
        with pytest.raises(ValueError):w.export_suggestion(active,name)
    monkeypatch.delenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE")
    with pytest.raises(ValueError,match="INCOMPLETE"):w.export_directory(active)

def test_legacy_and_isolated_export_home(tmp_path,monkeypatch):
    monkeypatch.delenv("HUNGPV_D_STORAGE_ROOT",raising=False)
    monkeypatch.delenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE",raising=False)
    assert w.export_suggestion(tmp_path,"old.zip")==tmp_path/"old.zip"
    assert w.export_directory(tmp_path,"logs")==tmp_path


def test_new_media_and_runtime_physical_routes(managed_export):
    root,source,active=managed_export
    media=root/"03. MEDIA"/"LIVE_FILM"
    dest=w.media_directory(active,"MOV_1","shots")
    assert dest==media/"MOV_1"/"shots"
    dest.mkdir(parents=True)
    (dest/"clip.mp4").write_bytes(b"fixture")
    assert (active/"media"/"MOV_1"/"shots"/"clip.mp4").read_bytes()==b"fixture"
    with pytest.raises(ValueError):w.media_directory(active,"../bad","shots")
    with pytest.raises(PermissionError):w.media_directory(root/"02. DATA"/"ORIGINAL","MOV_1")
    runtime=w.runtime_directory("FFMPEG_TEMP")
    assert runtime==root/"06. RUNTIME"/"FFMPEG_TEMP" and runtime.is_dir()
    env=w.gateway_environment()
    assert Path(env["TEMP"])==root/"06. RUNTIME"/"GATEWAY_TEMP"
    assert Path(env["PYTHONPYCACHEPREFIX"])==root/"06. RUNTIME"/"PYCACHE"


def test_media_route_rejects_nested_alias(managed_export,tmp_path):
    root,source,active=managed_export
    media=root/"03. MEDIA"/"LIVE_FILM"
    outside=tmp_path/"outside_media"
    outside.mkdir()
    link_dir(media/"MOV_1",outside)
    with pytest.raises(PermissionError):w.media_directory(active,"MOV_1","shots")


def test_unmanaged_routes_preserve_existing_paths(tmp_path,monkeypatch):
    monkeypatch.delenv("HUNGPV_D_STORAGE_ROOT",raising=False)
    monkeypatch.delenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE",raising=False)
    assert w.media_directory(tmp_path,"MOV_1","shots")==tmp_path/"media"/"MOV_1"/"shots"
    assert w.runtime_directory() is None


def test_canonical_root_cannot_alias_another_managed_folder(tmp_path):
    root, source, active = fixture_workspace(tmp_path)
    outputs = root / "04. OUTPUTS" / "LIVE_FILM"
    outputs.rmdir()
    other = root / "wrong_output"
    other.mkdir()
    link_dir(outputs, other)
    with pytest.raises(PermissionError, match="CANONICAL_ROOT_REPARSE"):
        d.active_roots(source)


@pytest.mark.skipif(os.name != "nt", reason="real Windows junction required")
def test_strict_output_physical_write_and_legacy_read(tmp_path, monkeypatch):
    root, source, active = fixture_workspace(tmp_path)
    out = root / "04. OUTPUTS" / "LIVE_FILM"
    monkeypatch.setenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE", "1")
    monkeypatch.setattr(w, "managed_root", lambda: root)
    monkeypatch.setattr(w, "read_layout", lambda _: {"profiles": {
        "LIVE_FILM": {"legacy": str(active), "outputs": str(out)}}})
    for kind, route, alias in (
        ("records", w.output_folder, active / "r8" / "MOV_1" / "films"),
        ("episodes", w.episode_output_folder, active / "media" / "MOV_1" / "episodes"),
    ):
        dest = route(active, "MOV_1")
        assert dest == out / "MOV_1" / kind
        assert alias.is_junction() and w.same_path(alias, dest)
        (dest / "old.txt").write_text("fixture", encoding="utf-8")
        assert (alias / "old.txt").read_text(encoding="utf-8") == "fixture"
        assert route(active, "MOV_1") == dest
    old = active / "r8" / "MOV_2" / "films"
    old.mkdir(parents=True)
    (old / "old.txt").write_text("historic", encoding="utf-8")
    assert w.output_folder(active, "MOV_2") == old
    assert not (out / "MOV_2").exists()


@pytest.mark.skipif(os.name != "nt", reason="real Windows junction required")
def test_strict_output_rejects_wrong_internal_alias(tmp_path, monkeypatch):
    root, source, active = fixture_workspace(tmp_path)
    out = root / "04. OUTPUTS" / "LIVE_FILM"
    monkeypatch.setenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE", "1")
    monkeypatch.setattr(w, "managed_root", lambda: root)
    monkeypatch.setattr(w, "read_layout", lambda _: {"profiles": {
        "LIVE_FILM": {"legacy": str(active), "outputs": str(out)}}})
    wrong = root / "wrong"
    wrong.mkdir()
    (out / "MOV_1").mkdir()
    link_dir(out / "MOV_1" / "records", wrong)
    with pytest.raises(PermissionError, match="OUTPUT_REPARSE"):
        w.output_folder(active, "MOV_1")
    assert not list(wrong.iterdir())


def test_documented_reverse_diagnostics_binding(tmp_path,monkeypatch):
    root,source,active=fixture_workspace(tmp_path)
    logs=root/"08. LOGS"/"LIVE_FILM"
    # Disposable fixture: remove only the known compatibility link and the
    # empty test directory, then build the actual historical FIX01C layout.
    (active/"diagnostics").rmdir() if os.name=="nt" else (active/"diagnostics").unlink()
    logs.rmdir()
    legacy=active/"diagnostics"
    legacy.mkdir()
    link_dir(logs,legacy)
    assert d.active_roots(source)["logs"]==legacy
    assert d.diagnostics_root(root)==legacy
    if os.name!="nt" or root.drive.upper()=="D:":
        monkeypatch.setenv("HUNGPV_D_STORAGE_ROOT",str(root))
        monkeypatch.setenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE","1")
        assert w.export_suggestion(active,"report.zip","logs")==legacy/"report.zip"
        assert w.validate_export_target(active,str(logs/"report.zip"),"logs")==str(logs/"report.zip")


def test_diagnostics_root_rejects_other_internal_alias(tmp_path):
    root,source,active=fixture_workspace(tmp_path)
    logs=root/"08. LOGS"/"LIVE_FILM"
    (active/"diagnostics").rmdir() if os.name=="nt" else (active/"diagnostics").unlink()
    logs.rmdir()
    wrong=root/"wrong"
    wrong.mkdir()
    link_dir(logs,wrong)
    link_dir(active/"diagnostics",wrong)
    with pytest.raises(PermissionError,match="CANONICAL_ROOT_REPARSE"):
        d.active_roots(source)
