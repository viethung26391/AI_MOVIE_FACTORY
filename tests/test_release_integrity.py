"""Disposable Git repositories only; no production source, data or service."""
import hashlib
import subprocess
import pytest
from workspace_media_audit import release_integrity


def init(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args])
    git("init", "-q")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "test@example.invalid")
    git("config", "core.autocrlf", "true")
    (tmp_path / ".gitattributes").write_bytes(b"/workflows/** -text\n")
    (tmp_path / "workflows").mkdir()
    (tmp_path / "workflows" / "raw.txt").write_bytes(b"raw\n")
    (tmp_path / "one.py").write_bytes(b"x = 1\n")
    (tmp_path / "binary.bin").write_bytes(b"\x00\r\n")
    (tmp_path / "SHA256SUMS.txt").write_bytes(b"historical\n")
    git("add", ".")
    git("commit", "-qm", "fixture")
    return git


def test_exact_manifest_and_crlf(tmp_path):
    git = init(tmp_path)
    for name in ("one.py", ".gitattributes", "SHA256SUMS.txt"):
        (tmp_path / name).unlink()
    git("checkout-index", "--force", "--all")
    git("reset", "--hard", "HEAD")  # disposable fixture only
    data, info = release_integrity(tmp_path, "HEAD")
    assert info["tracked_files"] == 5
    assert info["manifest_entries"] == 4
    assert info["git_crlf_normalized"] == 3
    assert info["python_syntax_pass"] == 1
    assert (hashlib.sha256(b"x = 1\n").hexdigest() + "  one.py").encode() in data
    assert b"SHA256SUMS.txt" not in data


def test_workflow_conversion_is_not_accepted(tmp_path):
    init(tmp_path)
    (tmp_path / "workflows" / "raw.txt").write_bytes(b"raw\r\n")
    with pytest.raises(ValueError, match="DIRTY|SHA256_MISMATCH"):
        release_integrity(tmp_path, "HEAD")


def test_dirty_and_invalid_syntax_are_rejected(tmp_path):
    git = init(tmp_path)
    (tmp_path / "one.py").write_bytes(b"not python !\n")
    with pytest.raises(ValueError, match="DIRTY"):
        release_integrity(tmp_path, "HEAD")
    git("add", "one.py")
    git("commit", "-qm", "bad syntax")
    with pytest.raises(SyntaxError):
        release_integrity(tmp_path, "HEAD")


def test_stale_ref_rejected(tmp_path):
    git = init(tmp_path)
    first = git("rev-parse", "HEAD").decode().strip()
    (tmp_path / "one.py").write_bytes(b"x = 2\n")
    git("add", "one.py")
    git("commit", "-qm", "second")
    with pytest.raises(ValueError, match="HEAD_MISMATCH"):
        release_integrity(tmp_path, first)
