"""Local read-only inventory. No media contents, no deletion, no uploads."""
import argparse
import json
import os
import stat
import subprocess
from pathlib import Path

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
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", required=True)
    p.add_argument("--ref", default="HEAD")
    p.add_argument("--report", required=True)
    a = p.parse_args()
    root = Path(a.root).resolve()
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
