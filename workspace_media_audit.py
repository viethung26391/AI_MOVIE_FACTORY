"""Local read-only inventory. No media contents, no deletion, no uploads."""
import argparse
import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path, PurePosixPath

EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg",
       ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
       ".avif", ".heic", ".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg", ".opus"}
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
def media(path):
    return Path(path).suffix.lower() in EXT
def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])
def reparse(path):
    s = path.lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)
def inventory(root, ref="HEAD"):
    root = Path(root).resolve()
    tracked = {os.fsdecode(x) for x in git(root, "ls-files", "-z").split(b"\0") if x}
    target = [os.fsdecode(x) for x in git(root, "ls-tree", "-r", "--name-only", "-z", ref).split(b"\0") if x]
    rows, skipped, errors = [], [], []
    for current, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=lambda e: errors.append(type(e).__name__)):
        base = Path(current)
        for d in dirs[:]:
            p = base / d
            try:
                excluded = d.lower() in SKIP or d.lower().startswith(".venv_") or reparse(p)
            except OSError:
                excluded = True
                errors.append("directory access")
            if excluded:
                dirs.remove(d)
                skipped.append(p.relative_to(root).as_posix())
        for name in files:
            if not media(name):
                continue
            p = base / name
            rel = p.relative_to(root).as_posix()
            try:
                if reparse(p):
                    skipped.append(rel)
                    continue
                rows.append({"path": rel, "bytes": p.stat().st_size,
                             "tracked": rel in tracked})
            except OSError:
                errors.append("media access: " + rel)
    # Object enumeration is indicative: paths for duplicate blobs are not
    # exhaustive, and local refs do not include every hidden GitHub ref.
    historical = []
    for line in git(root, "rev-list", "--objects", "--all", ref).splitlines():
        oid, sep, name = line.partition(b" ")
        if sep and media(os.fsdecode(name)):
            historical.append({"object": oid.decode("ascii"), "path": os.fsdecode(name)})
    return {"schema": 1, "root": str(root), "ref": ref,
            "tracked_media": sorted(x for x in tracked if media(x)),
            "candidate_tracked_media": sorted(x for x in target if media(x)),
            "history_media_objects_indicative": historical,
            "local_media": rows, "local_media_bytes": sum(x["bytes"] for x in rows),
            "skipped_runtime_or_reparse": skipped, "errors": errors,
            "history_scope": "locally reachable refs; duplicate blob names may be omitted",
            "action": "AUDIT_ONLY_NO_DELETE_OR_MOVE"}
def release_integrity(root, ref):
    """Verify the pinned checkout and generate SHA-256 of exact Git blob bytes.

    Ordinary Git CRLF checkout conversion is reported separately. Raw workflow
    bytes and binary assets must be exact. The root manifest is omitted from
    the generated replacement to avoid a self-referential hash.
    """
    root = Path(root).resolve()
    commit = git(root, "rev-parse", "--verify", ref + "^{commit}").decode("ascii").strip()
    if git(root, "rev-parse", "HEAD").decode("ascii").strip() != commit:
        raise ValueError("INTEGRITY_HEAD_MISMATCH")
    if git(root, "status", "--porcelain", "--untracked-files=no").strip():
        raise ValueError("INTEGRITY_TRACKED_SOURCE_DIRTY")
    entries = []
    for record in git(root, "ls-tree", "-r", "-z", "--full-tree", commit).split(b"\0"):
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, kind, oid = header.split()
        path = name.decode("utf-8")
        parsed = PurePosixPath(path)
        if (mode not in (b"100644", b"100755") or kind != b"blob"
                or parsed.is_absolute() or ".." in parsed.parts
                or any(c in path for c in ("\r", "\n", "\\"))):
            raise ValueError("INTEGRITY_UNSUPPORTED_TREE_ENTRY: " + path)
        entries.append((path, oid))
    if not entries:
        raise ValueError("INTEGRITY_EMPTY_TREE")
    eol = {}
    for record in git(root, "ls-files", "--eol", "-z").split(b"\0"):
        if record:
            meta, name = record.split(b"\t", 1)
            eol[name.decode("utf-8")] = meta.decode("ascii", errors="replace").split()
    if len(entries) != len(eol) or {p for p, _ in entries} != set(eol):
        raise ValueError("INTEGRITY_INDEX_TREE_MISMATCH")
    hashes = []
    exact = converted = syntax = 0
    proc = subprocess.Popen(["git", "-C", str(root), "cat-file", "--batch"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for path, oid in entries:
            proc.stdin.write(oid + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3 or header[:2] != [oid, b"blob"]:
                raise ValueError("INTEGRITY_BLOB_UNAVAILABLE: " + path)
            size = int(header[2])
            raw = proc.stdout.read(size)
            if len(raw) != size or proc.stdout.read(1) != b"\n":
                raise ValueError("INTEGRITY_BLOB_TRUNCATED: " + path)
            file = root / path
            if not file.is_file() or file.resolve() != file or reparse(file):
                raise ValueError("INTEGRITY_CHECKOUT_PATH_INVALID: " + path)
            actual = file.read_bytes()
            expected_hash = hashlib.sha256(raw).hexdigest()
            if hashlib.sha256(actual).hexdigest() == expected_hash:
                exact += 1
            elif (not path.startswith("workflows/") and eol[path][:2] == ["i/lf", "w/crlf"]
                  and "attr/-text" not in eol[path]
                  and hashlib.sha256(actual.replace(b"\r\n", b"\n")).hexdigest() == expected_hash):
                converted += 1
            else:
                raise ValueError("INTEGRITY_SHA256_MISMATCH: " + path)
            if path.endswith(".py"):
                compile(raw, path, "exec", dont_inherit=True)
                syntax += 1
            if path != "SHA256SUMS.txt":
                hashes.append(expected_hash + "  " + path)
        proc.stdin.close()
        if proc.wait() != 0:
            raise ValueError("INTEGRITY_GIT_BATCH_FAILED")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
        if not proc.stdin.closed:
            proc.stdin.close()
    if (git(root, "rev-parse", "HEAD").decode("ascii").strip() != commit
            or git(root, "status", "--porcelain", "--untracked-files=no").strip()):
        raise ValueError("INTEGRITY_SOURCE_CHANGED")
    manifest = ("\n".join(sorted(hashes, key=lambda row: row[66:])) + "\n").encode("utf-8")
    return manifest, {"commit": commit, "tracked_files": len(entries), "raw_exact": exact,
                      "git_crlf_normalized": converted, "python_syntax_pass": syntax,
                      "manifest_entries": len(hashes)}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--ref", default="HEAD")
    p.add_argument("--report")
    p.add_argument("--sha256-report")
    a = p.parse_args()
    root = Path(a.root).resolve()
    if not a.report and not a.sha256_report:
        p.error("At least one report path is required")
    if a.sha256_report:
        dest = Path(a.sha256_report).resolve()
        if dest == root or root in dest.parents:
            raise SystemExit("Integrity report must be outside source.")
        manifest, summary = release_integrity(root, a.ref)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(manifest)
        print("RELEASE SHA256 / PYTHON SYNTAX:", json.dumps(summary, sort_keys=True))
    if not a.report:
        return
    out = Path(a.report).resolve()
    if out == root or root in out.parents:
        raise SystemExit("Report must be outside source.")
    result = inventory(root, a.ref)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("TRACKED MEDIA:", len(result["tracked_media"]))
    print("CANDIDATE TRACKED MEDIA:", len(result["candidate_tracked_media"]))
    print("LOCAL MEDIA:", len(result["local_media"]))
    print("LOCAL MEDIA BYTES:", result["local_media_bytes"])
    print("HISTORY MEDIA OBJECTS (indicative):", len(result["history_media_objects_indicative"]))
    print("SCAN ERRORS:", len(result["errors"]))
    print("LOCAL REPORT:", out)
if __name__ == "__main__":
    main()
