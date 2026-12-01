import subprocess
from workspace_media_audit import inventory

def run(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

def test_local_inventory_tracks_and_skips(tmp_path):
    run(tmp_path, "init")
    run(tmp_path, "config", "user.name", "fixture")
    run(tmp_path, "config", "user.email", "fixture@example.invalid")
    (tmp_path / "a.PNG").write_bytes(b"fixture")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "skip.png").write_bytes(b"skip")
    run(tmp_path, "add", "a.PNG")
    run(tmp_path, "commit", "-m", "fixture")
    (tmp_path / "b.mp4").write_bytes(b"local")
    d = inventory(tmp_path)
    assert d["tracked_media"] == ["a.PNG"]
    assert d["candidate_tracked_media"] == ["a.PNG"]
    assert {x["path"] for x in d["local_media"]} == {"a.PNG", "b.mp4"}
    assert d["local_media_bytes"] == 12
    assert any(x["path"] == "a.PNG" for x in d["history_media_objects_indicative"])
    assert d["action"] == "AUDIT_ONLY_NO_DELETE_OR_MOVE"

def test_media_deleted_from_tip_still_in_history(tmp_path):
    run(tmp_path, "init")
    run(tmp_path, "config", "user.name", "fixture")
    run(tmp_path, "config", "user.email", "fixture@example.invalid")
    (tmp_path / "old.mp4").write_bytes(b"old")
    run(tmp_path, "add", "old.mp4")
    run(tmp_path, "commit", "-m", "old")
    run(tmp_path, "rm", "old.mp4")
    run(tmp_path, "commit", "-m", "delete")
    d = inventory(tmp_path)
    assert not d["tracked_media"] and not d["local_media"]
    assert any(x["path"] == "old.mp4" for x in d["history_media_objects_indicative"])
