import json
import os
import sqlite3

import pytest

import MIGRATE_MAIN_STORAGE as m
from app import workspace_paths as w

def test_hash_inventory_and_old_path_verification(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    (src / "empty").mkdir()
    f = src / "media.mp4"
    f.write_bytes(b"fixture")
    snap = m.snapshot(src)
    assert snap["dirs"] == ["empty"]
    assert snap["files"]["media.mp4"] == (7, m.digest(f))
    m.verify_paths(src, snap)
    f.write_bytes(b"changed")
    with pytest.raises(ValueError, match="FILE_HASH_MISMATCH"):
        m.verify_paths(src, snap)

def test_sqlite_counts_read_only(tmp_path):
    p = tmp_path / "studio.db"
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE projects (id TEXT)")
    db.execute("INSERT INTO projects VALUES ('MOV_1')")
    db.commit()
    db.close()
    assert m.db_check(tmp_path) == {"sha256": m.digest(p), "counts": {"projects": 1}}

def test_unconfigured_output_legacy_paths(tmp_path, monkeypatch):
    monkeypatch.delenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE", raising=False)
    assert w.output_folder(tmp_path, "MOV_1") == tmp_path / "r8" / "MOV_1" / "films"
    assert w.episode_output_folder(tmp_path, "MOV_1") == tmp_path / "media" / "MOV_1" / "episodes"

def test_layout_invalid_state_fail_closed(tmp_path):
    source = tmp_path / "01. Muse Video"
    source.mkdir()
    m.atomic_json(w.layout_file(source), {"schema": 1, "state": "MIGRATING"})
    with pytest.raises(ValueError, match="WORKSPACE_LAYOUT_NOT_READY"):
        w.read_layout(source)

def test_old_source_reference_blocks_retirement(tmp_path):
    old = tmp_path / "CP07_GPT_FIX01_TEST_02"
    home = tmp_path / "home"
    home.mkdir()
    db = sqlite3.connect(home / "studio.db")
    db.execute("CREATE TABLE projects (path TEXT)")
    db.execute("INSERT INTO projects VALUES (?)", (str(old / "app" / "x.py"),))
    db.commit()
    db.close()
    assert m.old_source_references([home], old)

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_same_volume_move_preserves_legacy_path_and_rolls_back(tmp_path):
    src, dst = tmp_path / "legacy", tmp_path / "new" / "media"
    src.mkdir()
    (src / "image.png").write_bytes(b"image")
    tx = m.Transaction(tmp_path / "journal.json")
    tx.relocate(src, dst)
    assert src.is_junction() and w.same_path(src, dst)
    assert (src / "image.png").read_bytes() == b"image"
    assert (dst / "image.png").read_bytes() == b"image"
    tx.rollback()
    assert src.is_dir() and not src.is_junction()
    assert (src / "image.png").read_bytes() == b"image"
    assert not dst.exists()
    assert json.loads(tx.journal.read_text())["state"] == "ROLLED_BACK"

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_empty_destination_rollback(tmp_path):
    src, dst = tmp_path / "missing", tmp_path / "target"
    tx = m.Transaction(tmp_path / "journal.json")
    tx.relocate(src, dst)
    assert src.is_junction()
    tx.rollback()
    assert not os.path.lexists(src)
    assert not dst.exists()

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_nested_existing_episode_move_preserves_path(tmp_path):
    src = tmp_path / "home" / "media"
    ep = src / "MOV_1" / "episodes"
    ep.mkdir(parents=True)
    (ep / "film.mp4").write_bytes(b"film")
    dest = tmp_path / "MEDIA" / "ORIGINAL"
    out = tmp_path / "OUTPUTS" / "ORIGINAL" / "MOV_1" / "episodes"
    tx = m.Transaction(tmp_path / "journal.json")
    tx.relocate(src, dest)
    tx.relocate(ep, out)
    assert (ep / "film.mp4").read_bytes() == b"film"
    assert w.same_path(ep, out)
    tx.rollback()
    assert (ep / "film.mp4").read_bytes() == b"film"
    assert not src.is_junction()

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_new_project_routes_outputs_without_rewriting_paths(tmp_path, monkeypatch):
    source = tmp_path / "01. Muse Video"
    source.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    media = tmp_path / "03. MEDIA" / "ORIGINAL"
    media.mkdir(parents=True)
    w.make_junction(home / "media", media)
    out = tmp_path / "04. OUTPUTS" / "ORIGINAL"
    out.mkdir(parents=True)
    monkeypatch.setenv("HUNGPV_WORKSPACE_LAYOUT_ACTIVE", "1")
    monkeypatch.setattr(w, "read_layout", lambda root: {"profiles": {"ORIGINAL": {"legacy": str(home), "outputs": str(out)}}})
    p = w.episode_output_folder(home, "MOV_1")
    q = w.output_folder(home, "MOV_1")
    assert p == home / "media" / "MOV_1" / "episodes"
    assert q == home / "r8" / "MOV_1" / "films"
    assert w.same_path(p, out / "MOV_1" / "episodes")
    assert w.same_path(q, out / "MOV_1" / "records")
    (p / "film.mp4").write_bytes(b"film")
    assert (out / "MOV_1" / "episodes" / "film.mp4").read_bytes() == b"film"
    assert w.episode_output_folder(home, "MOV_1") == p


def test_prior_rollback_requires_restored_paths(tmp_path):
    src = tmp_path / "old"
    src.mkdir()
    dst = tmp_path / "new"
    stamp = "20261201_120000_12345678"
    retained = dst.with_name(dst.name + "_RETAINED_" + stamp)
    retained.mkdir()
    journal = {"state": "ROLLED_BACK", "stamp": stamp, "operations": [
        {"kind": "move", "state": "ROLLED_BACK", "src": str(src),
         "dst": str(dst), "backup": str(tmp_path / "backup")}
    ]}
    assert m.verify_rolled_back(journal) == {(str(src), str(dst)): retained}
    dst.mkdir()
    with pytest.raises(ValueError, match="PREVIOUS_MOVE_PATH"):
        m.verify_rolled_back(journal)

def test_prior_rollback_incomplete_is_rejected():
    with pytest.raises(ValueError, match="EXISTING_MIGRATION_JOURNAL"):
        m.verify_rolled_back({"state": "MANUAL_REVIEW"})

def test_reuse_exact_retained_copy(tmp_path, monkeypatch):
    src = tmp_path / "old"
    src.mkdir()
    (src / "image.png").write_bytes(b"same")
    retained = tmp_path / "retained"
    retained.mkdir()
    (retained / "image.png").write_bytes(b"same")
    dst = tmp_path / "canonical"
    calls = []
    monkeypatch.setattr(m, "acl_copy_and_verify",
                        lambda a, b, **kwargs: calls.append((a,b)))
    m.cross_copy(src, dst, m.snapshot(src), retained)
    assert calls == [(src, retained)]
    assert not retained.exists()
    assert (dst / "image.png").read_bytes() == b"same"
    assert (src / "image.png").read_bytes() == b"same"

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_acl_failure_retains_original_and_completes_namespace(tmp_path, monkeypatch):
    src = tmp_path / "old"
    src.mkdir()
    (src / "image.png").write_bytes(b"same")
    dst = tmp_path / "canonical"
    monkeypatch.setattr(m, "on_same_volume", lambda *_: False)
    def failed_copy(*args, **kwargs):
        dst.mkdir()
        (dst / "partial.png").write_bytes(b"partial")
        raise m.CrossVolumeCopyError("ROOT_ACL_VERIFY_FAILED_1")
    monkeypatch.setattr(m, "cross_copy", failed_copy)
    tx = m.Transaction(tmp_path / "journal.json")
    tx.relocate(src, dst, allow_retained=True)
    assert dst.is_junction()
    assert w.same_path(src, dst)
    assert (dst / "image.png").read_bytes() == b"same"
    assert (src / "image.png").read_bytes() == b"same"
    assert any("CROSS_VOLUME_COPY_RETAINED" in item["reason"]
               for item in tx.data["retained"])
    assert tx.data["operations"][0]["state"] == "ROLLED_BACK"
    tx.rollback()
    assert src.is_dir() and not src.is_junction()
    assert not dst.exists()
    assert (src / "image.png").read_bytes() == b"same"

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_acl_failure_does_not_allow_unverified_changed_source(tmp_path, monkeypatch):
    src = tmp_path / "old"
    src.mkdir()
    (src / "image.png").write_bytes(b"before")
    dst = tmp_path / "canonical"
    monkeypatch.setattr(m, "on_same_volume", lambda *_: False)
    def failed_copy(*args, **kwargs):
        (src / "image.png").write_bytes(b"changed")
        raise m.CrossVolumeCopyError("ROOT_ACL_VERIFY_FAILED_1")
    monkeypatch.setattr(m, "cross_copy", failed_copy)
    tx = m.Transaction(tmp_path / "journal.json")
    with pytest.raises(m.CrossVolumeCopyError):
        tx.relocate(src, dst, allow_retained=True)
    assert not dst.exists()
    assert (src / "image.png").read_bytes() == b"changed"


def test_optional_alias_failure_does_not_abort_transaction(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    def unavailable(*args):
        raise m.subprocess.CalledProcessError(1, ["powershell.exe"])
    monkeypatch.setattr(m, "make_junction", unavailable)
    tx = m.Transaction(tmp_path / "journal.json")
    tx.optional_alias(link, target)
    assert tx.data["optional_links"][0]["state"] == "UNAVAILABLE_RETAINED"
    assert tx.data["operations"][0]["state"] == "FAILED"
    assert target.is_dir() and not link.exists()
    assert tx.data["state"] == "IN_PROGRESS"

@pytest.mark.skipif(os.name != "nt", reason="real Windows directory junction")
def test_explicit_retain_cross_volume_does_not_make_another_copy(tmp_path, monkeypatch):
    src = tmp_path / "original"
    src.mkdir()
    (src / "film.mp4").write_bytes(b"film")
    dst = tmp_path / "canonical"
    monkeypatch.setattr(m, "on_same_volume", lambda *_: False)
    def forbidden(*args, **kwargs):
        raise AssertionError("must not retry blocked cross-volume copy")
    monkeypatch.setattr(m, "cross_copy", forbidden)
    tx = m.Transaction(tmp_path / "journal.json", retain_cross_volume=True)
    tx.relocate(src, dst, allow_retained=True)
    assert dst.is_junction() and w.same_path(src, dst)
    assert (dst / "film.mp4").read_bytes() == b"film"
    assert tx.data["retained"][0]["reason"].startswith("CROSS_VOLUME_RETAINED_BY_OPERATOR")
    tx.rollback()
    assert src.is_dir() and not dst.exists()
