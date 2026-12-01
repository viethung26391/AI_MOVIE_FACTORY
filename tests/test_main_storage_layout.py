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
