"""MEGA08 FIX01. Transactional local Windows directory layout.

No secret export, no gateway restart, no forced Git cleanup. Original account
home and installed runtimes are stable anchors, exposed by directory junctions.
Only classified data directories are relocated. Cross-volume originals are
retained until live acceptance, not deleted to make disk-usage numbers look good.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path
from contextlib import closing
from filelock import FileLock
from app.workspace_paths import make_junction, same_path, read_layout, layout_file, SCHEMA

FOLDERS = ("02. DATA", "03. MEDIA", "04. OUTPUTS", "05. GATEWAYS",
           "06. RUNTIME", "07. BACKUPS", "08. LOGS", "99. old")
REPARSE = 0x400
ENCRYPTED = 0x4000

def exists(p):
    return os.path.lexists(p)

def reparse(p):
    s = Path(p).lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & REPARSE)

def digest(p):
    h = hashlib.sha256()
    with Path(p).open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()

def snapshot(root):
    """Reject unexpected reparse points, EFS and nonregular files; hash all files."""
    root = Path(root)
    if not root.is_dir() or reparse(root):
        raise ValueError("UNSAFE_TREE_ROOT: " + str(root))
    dirs, files = set(), {}
    def onerror(e):
        raise e
    for base, children, names in os.walk(root, followlinks=False, onerror=onerror):
        base = Path(base)
        for name in children + names:
            p = base / name
            s = p.lstat()
            if reparse(p) or getattr(s, "st_file_attributes", 0) & ENCRYPTED:
                raise ValueError("REPARSE_OR_EFS_REVIEW_REQUIRED: " + str(p))
            rel = p.relative_to(root).as_posix()
            if name in children:
                if not stat.S_ISDIR(s.st_mode):
                    raise ValueError("UNEXPECTED_DIRECTORY_TYPE")
                dirs.add(rel)
            else:
                if not stat.S_ISREG(s.st_mode):
                    raise ValueError("UNEXPECTED_FILE_TYPE")
                files[rel] = (s.st_size, digest(p))
    return {"dirs": sorted(dirs), "files": files}

def verify_paths(root, snap):
    """Verify old paths through compatibility junctions, without walking links."""
    root = Path(root)
    for rel in snap["dirs"]:
        if not (root / rel).is_dir():
            raise ValueError("DIRECTORY_MISSING_AFTER_MOVE")
    for rel, (size, sha) in snap["files"].items():
        p = root / rel
        if not p.is_file() or p.stat().st_size != size or digest(p) != sha:
            raise ValueError("FILE_HASH_MISMATCH_AFTER_MOVE")

def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    with temp.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)

def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.STDOUT).decode("utf-8", "replace").strip()

class CrossVolumeCopyError(OSError):
    """A copy could not meet the existing security and integrity contract."""

def acl_copy_and_verify(src, dst, *, root_only=False):
    """Compare protected DACLs, owner and group rather than inherited SDDL flags.

    A different NTFS parent can change SDDL control flags. Convert inherited
    ACEs to explicit ACEs on the destination; never change the source on disk.
    Failure to preserve permissions is not permission to relax them.
    """
    env = dict(os.environ, HUNGPV_COPY_SRC=str(src), HUNGPV_COPY_DST=str(dst),
               HUNGPV_COPY_ROOT_ONLY="1" if root_only else "0")
    script = r'''
$ErrorActionPreference = 'Stop'
$src = $env:HUNGPV_COPY_SRC
$dst = $env:HUNGPV_COPY_DST
$sections = [System.Security.AccessControl.AccessControlSections]::Access -bor [System.Security.AccessControl.AccessControlSections]::Owner -bor [System.Security.AccessControl.AccessControlSections]::Group
function DaclKey($acl) {
    if (!$acl.AreAccessRulesCanonical) { throw 'NONCANONICAL_DACL' }
    $acl.SetAccessRuleProtection($true,$true)
    $sddl = $acl.GetSecurityDescriptorSddlForm($sections)
    $raw = [System.Security.AccessControl.RawSecurityDescriptor]::new($sddl)
    if ($null -eq $raw.DiscretionaryAcl -or $null -eq $raw.Owner -or $null -eq $raw.Group) { throw 'MISSING_SECURITY_DESCRIPTOR' }
    $bytes = New-Object byte[] $raw.DiscretionaryAcl.BinaryLength
    $raw.DiscretionaryAcl.GetBinaryForm($bytes,0)
    return ($raw.Owner.Value + '|' + $raw.Group.Value + '|' + [Convert]::ToBase64String($bytes))
}
function ApplyExact($a,$b) {
    $source = Get-Acl -LiteralPath $a
    $expected = DaclKey $source
    Set-Acl -LiteralPath $b -AclObject $source
    $actual = Get-Acl -LiteralPath $b
    if (!$actual.AreAccessRulesProtected) { throw 'DACL_NOT_PROTECTED' }
    if ((DaclKey $actual) -cne $expected) { throw 'NORMALIZED_SECURITY_MISMATCH' }
}
ApplyExact $src $dst
if ($env:HUNGPV_COPY_ROOT_ONLY -ne '1') {
    Get-ChildItem -LiteralPath $src -Force -Recurse -ErrorAction Stop | ForEach-Object {
        if (($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'REPARSE_POINT' }
        $rel = $_.FullName.Substring($src.Length).TrimStart('\')
        ApplyExact $_.FullName (Join-Path $dst $rel)
    }
}
'''
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                             "-Command", script], env=env, capture_output=True)
    if result.returncode:
        stage = "ROOT_ACL" if root_only else "TREE_ACL"
        # Do not print descriptors, file contents, or credentials. Preserve a
        # narrow diagnostic classification from the PowerShell error stream.
        err = (result.stderr or b"").decode("utf-8", "replace")
        known = ("NONCANONICAL_DACL", "MISSING_SECURITY_DESCRIPTOR",
                 "DACL_NOT_PROTECTED", "NORMALIZED_SECURITY_MISMATCH",
                 "UnauthorizedAccess", "AccessDenied", "PrivilegeNotHeld",
                 "ParameterBinding", "MethodInvocation", "REPARSE_POINT")
        reason = next((x for x in known if x.casefold() in err.casefold()), "UNCLASSIFIED_POWERSHELL_ERROR")
        raise CrossVolumeCopyError(stage + "_VERIFY_FAILED_" + str(result.returncode) + ":" + reason)

def cross_copy(src, dst, snap, retained=None):
    """Reuse an exact rolled-back copy, otherwise copy with verified security."""
    if retained is not None and exists(retained):
        try:
            reusable = snapshot(retained) == snap
        except (OSError, ValueError):
            reusable = False
        if reusable:
            # Restrict and verify the prior copy before making it canonical.
            acl_copy_and_verify(src, retained)
            if snapshot(retained) != snap or snapshot(src) != snap:
                raise CrossVolumeCopyError("RETAINED_COPY_HASH_MISMATCH")
            os.rename(retained, dst)
            print("VERIFIED_PREVIOUS_COPY_REUSED:", dst, flush=True)
            return
    needed = sum(size for size, _ in snap["files"].values())
    if shutil.disk_usage(dst.parent).free < needed + 64 * 1024 * 1024:
        raise CrossVolumeCopyError("INSUFFICIENT_FREE_SPACE")
    dst.mkdir()
    acl_copy_and_verify(src, dst, root_only=True)
    r = subprocess.run(["robocopy.exe", str(src), str(dst), "/E", "/COPY:DATS",
                        "/DCOPY:DAT", "/SECFIX", "/XJ", "/R:1", "/W:1",
                        "/NFL", "/NDL", "/NJH", "/NJS", "/NP"], capture_output=True)
    if not 0 <= r.returncode < 8:
        raise CrossVolumeCopyError("ROBOCOPY_FAILED_" + str(r.returncode))
    acl_copy_and_verify(src, dst)
    if snapshot(dst) != snap or snapshot(src) != snap:
        raise CrossVolumeCopyError("CROSS_VOLUME_COPY_HASH_MISMATCH")

def remove_verified_link(link, target):
    if not Path(link).is_junction() or not same_path(link, target):
        raise ValueError("ROLLBACK_LINK_MISMATCH")
    # On Windows rmdir on an actual directory junction removes the link only.
    os.rmdir(link)

class Transaction:
    def __init__(self, journal, prior_copies=None, retain_cross_volume=False):
        self.prior_copies = dict(prior_copies or {})
        self.retain_cross_volume = retain_cross_volume
        self.journal = Path(journal)
        self.stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        self.data = {"schema": 1, "state": "IN_PROGRESS", "stamp": self.stamp,
                     "operations": [], "retained": [], "worktrees": [], "optional_links": []}
        self.flush()
    def flush(self):
        atomic_json(self.journal, self.data)
    def record(self, op):
        self.data["operations"].append(op)
        self.flush()
        return op
    def retain(self, what, reason):
        self.data["retained"].append({"path": str(what), "reason": reason})
        self.flush()
    def alias(self, link, target):
        link, target = Path(link), Path(target)
        if exists(link):
            if link.is_junction() and same_path(link, target):
                return
            raise FileExistsError("LAYOUT_DESTINATION_EXISTS: " + str(link))
        op = self.record({"kind": "alias", "link": str(link), "target": str(target), "state": "INTENT"})
        try:
            make_junction(link, target)
            op["state"] = "DONE"
            self.flush()
        except Exception:
            if exists(link) and link.is_junction() and same_path(link, target):
                remove_verified_link(link, target)
            op["state"] = "MANUAL_REVIEW" if exists(link) else "FAILED"
            self.flush()
            raise
    def optional_alias(self, link, target):
        """Convenience aliases are not production dependencies."""
        link, target = Path(link), Path(target)
        item = {"link": str(link), "target": str(target)}
        if not target.is_dir():
            item["state"] = "NOT_PRESENT"
        else:
            try:
                self.alias(link, target)
                item["state"] = "LINKED"
            except (OSError, ValueError, subprocess.CalledProcessError) as exc:
                # If creation partially succeeded or an unexpected path exists,
                # do not pretend the path is safe. Never remove an unknown entry.
                item["state"] = "UNAVAILABLE_RETAINED"
                item["reason"] = type(exc).__name__
                if isinstance(exc, subprocess.CalledProcessError):
                    item["exit_code"] = exc.returncode
                print("OPTIONAL_LINK_UNAVAILABLE:", link, item["reason"], flush=True)
        self.data["optional_links"].append(item)
        self.flush()
    def relocate(self, src, dst, *, allow_retained=False):
        src, dst = Path(src), Path(dst)
        if exists(dst):
            raise FileExistsError("LAYOUT_DESTINATION_EXISTS: " + str(dst))
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not exists(src):
            op = self.record({"kind": "mkdir", "path": str(dst), "state": "INTENT"})
            dst.mkdir()
            op["state"] = "DONE"
            self.flush()
            self.alias(src, dst)
            return
        if not src.is_dir():
            raise ValueError("NOT_A_DIRECTORY: " + str(src))
        # Do not traverse or relocate an unknown existing junction.
        try:
            snap = snapshot(src)
        except ValueError:
            if not allow_retained:
                raise
            self.alias(dst, src)
            self.retain(src, "REPARSE_OR_EFS: retained physical location")
            return
        same_volume = on_same_volume(src, dst.parent)
        if not same_volume and self.retain_cross_volume and allow_retained:
            self.alias(dst, src)
            self.retain(src, "CROSS_VOLUME_RETAINED_BY_OPERATOR; ACL verification previously failed")
            return
        backup = src.with_name(src.name + "_PRE_LAYOUT_" + self.stamp) if not same_volume else None
        if backup and exists(backup):
            raise FileExistsError("BACKUP_EXISTS")
        op = self.record({"kind": "move", "src": str(src), "dst": str(dst),
                          "backup": str(backup) if backup else None,
                          "files": len(snap["files"]), "state": "INTENT"})
        try:
            if same_volume:
                os.rename(src, dst)
            else:
                cross_copy(src, dst, snap, self.prior_copies.get((str(src), str(dst))))
                os.rename(src, backup)
            op["state"] = "MOVED"
            self.flush()
            make_junction(src, dst)
            verify_paths(src, snap)
            op["state"] = "DONE"
            self.flush()
        except Exception as exc:
            # The original or its verified backup remains intact. Do not delete copies.
            try:
                self.undo(op)
                op["state"] = "ROLLED_BACK"
            except Exception:
                op["state"] = "MANUAL_REVIEW"
            self.flush()
            if (allow_retained and not same_volume and isinstance(exc, CrossVolumeCopyError)
                    and op["state"] == "ROLLED_BACK" and not exists(dst)
                    and snapshot(src) == snap):
                # Verified original remains authoritative. A canonical junction
                # is safe even if cross-volume ACL preservation is unavailable.
                self.alias(dst, src)
                self.retain(src, "CROSS_VOLUME_COPY_RETAINED: " + str(exc))
                print("STORAGE_RETAINED_AT_ORIGINAL:", src, str(exc), flush=True)
                return
            raise
    def undo(self, op):
        if op["kind"] == "mkdir":
            path = Path(op["path"])
            if exists(path):
                if reparse(path) or any(path.iterdir()):
                    raise ValueError("ROLLBACK_DIRECTORY_NOT_EMPTY_OR_REPARSE")
                path.rmdir()
            return
        if op["kind"] == "alias":
            link, target = Path(op["link"]), Path(op["target"])
            if exists(link):
                remove_verified_link(link, target)
            return
        src, dst = Path(op["src"]), Path(op["dst"])
        backup = Path(op["backup"]) if op["backup"] else None
        if exists(src) and src.is_junction():
            remove_verified_link(src, dst)
        if backup:
            if exists(backup):
                if exists(src):
                    raise ValueError("ROLLBACK_SOURCE_ALREADY_EXISTS")
                os.rename(backup, src)
            elif not exists(src):
                raise ValueError("ROLLBACK_ORIGINAL_NOT_FOUND")
            if exists(dst):
                # Preserve verified or partial copies for explicit review.
                os.rename(dst, dst.with_name(dst.name + "_RETAINED_" + self.stamp))
        else:
            if not exists(src) and exists(dst):
                os.rename(dst, src)
            elif not exists(src):
                raise ValueError("ROLLBACK_SOURCE_NOT_FOUND")
    def rollback(self):
        for op in reversed(self.data["operations"]):
            if op["state"] != "DONE":
                continue
            try:
                self.undo(op)
                op["state"] = "ROLLED_BACK"
            except Exception:
                op["state"] = "MANUAL_REVIEW"
            self.flush()
        self.data["state"] = ("MANUAL_REVIEW" if any(x["state"] in ("INTENT","MOVED","MANUAL_REVIEW") for x in self.data["operations"])
                              else "ROLLED_BACK")
        self.flush()

def db_check(home):
    p = Path(home) / "studio.db"
    if not p.is_file():
        raise FileNotFoundError("STUDIO_DB_MISSING: " + str(home))
    with closing(sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("SQLITE_QUICK_CHECK_FAILED")
        # Count only known tables, never read/export account credentials.
        tables = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {t: db.execute("SELECT count(*) FROM " + t).fetchone()[0]
                  for t in ("projects", "muse_accounts", "muse_login_profiles", "asset_library", "muse_jobs") if t in tables}
    return {"sha256": digest(p), "counts": counts}

def check_studios_closed(homes):
    for home in homes:
        with FileLock(str(Path(home) / "studio_instance.lock"), timeout=0):
            pass

def check_launch_processes(root):
    # No killing, no stopping GPT (OAuth sessions can be RAM-only).
    # This catches known Python launchers in addition to both Studio file locks.
    ps = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
          "$ErrorActionPreference='Stop'; Get-CimInstance Win32_Process | "
          "Where-Object {$_.Name -match '^python(w)?(3[.0-9]*)?[.]exe$' -and "
          "$_.CommandLine -match '(?i)(launch[.]py|app[.]ui)'} | "
          "Select-Object -ExpandProperty ProcessId"]
    r = subprocess.run(ps, check=True, capture_output=True, text=True)
    if r.stdout.strip():
        raise ValueError("CLOSE_STUDIO_WINDOWS_BEFORE_MIGRATION")

def old_source_references(homes, old):
    # Conservative check before removing/moving a worktree. No content exported.
    needles = {str(old).casefold(), old.as_posix().casefold(),
               str(old).replace("\\", "\\\\").casefold()}
    for home in homes:
        with closing(sqlite3.connect((home / "studio.db").resolve().as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
            for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                qtable = '"' + table.replace('"', '""') + '"'
                for row in db.execute("SELECT * FROM " + qtable):
                    if any(n in cell.casefold() for cell in row if isinstance(cell, str) for n in needles):
                        return True
        for folder in ("r8", "hf14", "hf16", "cp07", "projects", "packages"):
            base = home / folder
            if not base.is_dir():
                continue
            for cur, dirs, files in os.walk(base, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
                cur = Path(cur)
                # Unknown junctions can hide further references: retain the worktree.
                if any(reparse(cur / name) for name in dirs):
                    return True
                for name in files:
                    p = cur / name
                    if p.suffix.lower() not in (".json", ".md", ".txt", ".jsonl"):
                        continue
                    if reparse(p) or p.stat().st_size > 32*1024*1024:
                        return True
                    data = p.read_text(encoding="utf-8", errors="replace").casefold()
                    if any(n in data for n in needles):
                        return True
    return False

def archive_test(root, parent, tx, referenced):
    worktree = parent / "CP07_GPT_FIX01_TEST_02"
    if not exists(worktree):
        return
    try:
        head = git(worktree, "rev-parse", "HEAD")
        common = Path(git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        if not same_path(common, root / ".git"):
            raise ValueError("NOT_A_REGISTERED_SHARED_WORKTREE")
        entries = git(worktree, "status", "--porcelain", "--untracked-files=all", "--ignored")
        ancestor = subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", head, "HEAD"],
                                  capture_output=True).returncode == 0
        # A pristine, fully integrated checkout can be recreated from main.
        if referenced:
            raise ValueError("OLD_WORKTREE_PATH_REFERENCED_OR_SCAN_INCOMPLETE")
        if not entries and ancestor:
            git(root, "worktree", "remove", str(worktree))
            action, target = "REMOVED_PRISTINE_INTEGRATED_WORKTREE", None
        else:
            target = parent / "99. old" / (worktree.name + "_" + tx.stamp)
            git(root, "worktree", "move", str(worktree), str(target))
            action = "ARCHIVED_WITH_ALL_LOCAL_FILES"
        tx.data["worktrees"].append({"source": str(worktree), "head": head,
                                    "action": action, "target": str(target) if target else None})
    except Exception as e:
        # No force, no rm -rf, no deletion of ignored files or unverified worktrees.
        tx.data["worktrees"].append({"source": str(worktree), "action": "REVIEW_REQUIRED",
                                    "reason": str(e) if isinstance(e, ValueError) else type(e).__name__})
    tx.flush()

def on_same_volume(src, parent):
    return src.stat().st_dev == parent.stat().st_dev

def verify_rolled_back(previous):
    """Only retry a completed rollback with the original paths restored."""
    if previous.get("state") != "ROLLED_BACK":
        raise ValueError("EXISTING_MIGRATION_JOURNAL_REVIEW_REQUIRED")
    stamp = previous.get("stamp", "")
    if not stamp or any(x not in "0123456789_abcdef" for x in stamp):
        raise ValueError("PREVIOUS_JOURNAL_STAMP_INVALID")
    copies = {}
    for op in previous.get("operations", []):
        if op.get("state") not in ("ROLLED_BACK", "FAILED"):
            raise ValueError("PREVIOUS_OPERATION_NOT_ROLLED_BACK")
        kind = op.get("kind")
        if kind == "move":
            src, dst = Path(op["src"]), Path(op["dst"])
            if not src.is_dir() or reparse(src) or exists(dst):
                raise ValueError("PREVIOUS_MOVE_PATH_REVIEW_REQUIRED")
            if op.get("backup") and exists(Path(op["backup"])):
                raise ValueError("PREVIOUS_BACKUP_REVIEW_REQUIRED")
            if op.get("backup"):
                retained = dst.with_name(dst.name + "_RETAINED_" + stamp)
                if retained.is_dir() and not reparse(retained):
                    copies[(str(src), str(dst))] = retained
        elif kind == "alias":
            if exists(Path(op["link"])):
                raise ValueError("PREVIOUS_ALIAS_REVIEW_REQUIRED")
        elif kind == "mkdir":
            if exists(Path(op["path"])):
                raise ValueError("PREVIOUS_DIRECTORY_REVIEW_REQUIRED")
        else:
            raise ValueError("UNKNOWN_PREVIOUS_OPERATION")
    return copies

def migrate(root, *, retain_cross_volume=False):
    root = Path(root).resolve()
    parent = root.parent
    if os.name != "nt":
        raise OSError("WINDOWS_REQUIRED")
    if root.name != "01. Muse Video" or not (root / ".git").is_dir():
        raise ValueError("MAIN_SOURCE_REQUIRED")
    if git(root, "branch", "--show-current") != "main" or git(root, "status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("CLEAN_MAIN_REQUIRED")
    original = Path.home() / "Documents" / "HungPV_AI_Movie_Studio_R1"
    live = parent / "CP07_LIVE_FILM_01_DATA"
    homes = {"ORIGINAL": original}
    if (live / "studio.db").is_file():
        homes["LIVE_FILM"] = live
    if not (original / "gateway" / "muse2api" / ".env").is_file():
        raise ValueError("EXISTING_MUSE_CONFIG_REQUIRED")
    manifest = layout_file(root)
    journal = parent / "07. BACKUPS" / "workspace_migration_journal.json"
    if manifest.is_file():
        read_layout(root)
        print("LAYOUT_ALREADY_READY; no duplicate copies created")
        return
    prior_copies = {}
    previous = None
    if journal.is_file():
        previous = json.loads(journal.read_text(encoding="utf-8"))
        prior_copies = verify_rolled_back(previous)
        print("PREVIOUS_ROLLBACK_VERIFIED", flush=True)
    check_launch_processes(root)
    check_studios_closed(homes.values())
    before = {name: db_check(home) for name, home in homes.items()}
    old = parent / "CP07_GPT_FIX01_TEST_02"
    referenced = False
    if exists(old):
        try:
            referenced = old_source_references(homes.values(), old)
        except Exception:
            referenced = True
    for name in FOLDERS:
        p = parent / name
        p.mkdir(exist_ok=True)
        if not p.is_dir() or reparse(p):
            raise ValueError("CANONICAL_ROOT_MUST_BE_REAL_DIRECTORY")
    if previous is not None:
        # Keep the previous journal until all preflight checks have passed.
        os.rename(journal, journal.with_name("previous_" + uuid.uuid4().hex + ".json"))
    tx = Transaction(journal, prior_copies=prior_copies, retain_cross_volume=retain_cross_volume)
    tx.data["source_head"] = git(root, "rev-parse", "HEAD")
    tx.data["db_before"] = before
    tx.flush()
    profiles = {}
    atomic_json(manifest, {"schema": SCHEMA, "state": "MIGRATING"})
    try:
        # Original C: home includes the live account anchor. Leave DB and
        # auth there, map its namespace without moving any gateway process.
        tx.alias(parent / "02. DATA" / "ORIGINAL", original)
        tx.retain(original, "ACCOUNT_AND_DATABASE_ANCHOR; no auth/runtime migration")
        if "LIVE_FILM" in homes:
            tx.relocate(live, parent / "02. DATA" / "LIVE_FILM", allow_retained=True)
        for name, home in homes.items():
            media = parent / "03. MEDIA" / name
            tx.relocate(home / "media", media, allow_retained=True)
            out = parent / "04. OUTPUTS" / name
            out.mkdir(exist_ok=True)
            r8 = home / "r8"
            if r8.is_dir() and not reparse(r8):
                for p in sorted(r8.iterdir()):
                    if p.is_dir() and not reparse(p) and (p / "films").is_dir():
                        tx.relocate(p / "films", out / p.name / "records", allow_retained=True)
            elif exists(r8):
                tx.retain(r8, "R8_REPARSE_REVIEW_REQUIRED")
            # Separate final episode derivatives from raw media without changing their old paths.
            for p in sorted(media.iterdir()):
                if p.is_dir() and not reparse(p) and (p / "episodes").is_dir():
                    tx.relocate(home / "media" / p.name / "episodes", out / p.name / "episodes", allow_retained=True)
            # Existing diagnostics have resolved containment checks. Map
            # them rather than breaking evidence verification.
            diag = home / "diagnostics"
            diag.mkdir(exist_ok=True)
            tx.alias(parent / "08. LOGS" / name, diag)
            backups = home / "backups"
            backups.mkdir(exist_ok=True)
            if name == "ORIGINAL":
                tx.alias(parent / "07. BACKUPS" / name, backups)
            else:
                tx.relocate(backups, parent / "07. BACKUPS" / name, allow_retained=True)
            profiles[name] = {"legacy": str(home), "data": str(parent / "02. DATA" / name),
                              "media": str(media), "outputs": str(out),
                              "backups": str(parent / "07. BACKUPS" / name),
                              "diagnostics": str(parent / "08. LOGS" / name)}
        old_backup = parent / "02. AI_MOVIE_FACTORY_DATA"
        if old_backup.is_dir():
            tx.relocate(old_backup, parent / "07. BACKUPS" / "MEGA08_PHASE1", allow_retained=True)
        # Keep installed programs, venvs, secrets and live process state at
        # their existing physical paths. The canonical tree is a namespace.
        links = {
            "05. GATEWAYS/GPT2API_SOURCE": root / "gateway_gpt2api",
            "05. GATEWAYS/MUSE2API": original / "gateway",
            "05. GATEWAYS/GPT2API_STATE": Path(os.environ["LOCALAPPDATA"]) / "HungPV" / "GPT2API_Gateway",
            "05. GATEWAYS/GPT2API_ACCOUNT_STATE": Path(os.environ["LOCALAPPDATA"]) / "HungPV" / "GPT2API_AccountTest",
            "05. GATEWAYS/MUSE2API_KEY_VAULT": Path(os.environ["LOCALAPPDATA"]) / "HungPV" / "Muse2API",
            "06. RUNTIME/STUDIO_PYTHON": root / ".venv",
            "06. RUNTIME/GPT2API_PYTHON": root / "gateway_gpt2api" / ".venv",
            "06. RUNTIME/MUSE2API_PYTHON": original / "gateway" / ".venv_muse2api",
            "06. RUNTIME/MODELS": root / "models",
        }
        for name, target in links.items():
            # The launcher uses the existing physical source/home, not these
            # convenience links. Keep auth-state directories private in place.
            if name.startswith("05. GATEWAYS/") and name not in ("05. GATEWAYS/GPT2API_SOURCE", "05. GATEWAYS/MUSE2API"):
                tx.data["optional_links"].append({"link": str(parent / name), "target": str(target), "state": "PRIVATE_STATE_RETAINED"})
                tx.flush()
            else:
                tx.optional_alias(parent / name, target)
        after = {name: db_check(home) for name, home in homes.items()}
        if before != after:
            raise ValueError("DATABASE_CONTENT_OR_COUNT_CHANGED")
        tx.data["db_after"] = after
        d = {"schema": SCHEMA, "state": "READY", "source_root": str(root),
             "profiles": profiles, "gpt_source": str(root / "gateway_gpt2api"),
             "muse_home": str(original), "ffmpeg": shutil.which("ffmpeg"),
             "retained": tx.data["retained"], "optional_links": tx.data["optional_links"], "journal": str(journal)}
        atomic_json(manifest, d)
        try:
            read_layout(root)
        except Exception:
            manifest.unlink()
            raise
    except Exception:
        tx.rollback()
        if tx.data["state"] == "ROLLED_BACK":
            if manifest.is_file():
                os.rename(manifest, manifest.with_name("workspace_layout_failed_" + tx.stamp + ".json"))
        else:
            atomic_json(manifest, {"schema": SCHEMA, "state": "MANUAL_REVIEW"})
        raise
    # Commit the verified directory layout before optional worktree cleanup.
    tx.data["state"] = "READY"
    tx.flush()
    archive_test(root, parent, tx, referenced)
    report = parent / "08. LOGS" / ("workspace_migration_" + tx.stamp + ".json")
    atomic_json(report, tx.data)
    print("WORKSPACE_LAYOUT_READY")
    print("DB_HASH_AND_COUNTS_PASS:", len(homes))
    for item in tx.data["retained"]:
        print("RETAINED:", item["path"], item["reason"])
    print("MOVES:", sum(x["kind"] == "move" and x["state"] == "DONE" for x in tx.data["operations"]))
    print("ALIASES:", sum(x["kind"] == "alias" and x["state"] == "DONE" for x in tx.data["operations"]))
    print("RETAINED_ANCHORS:", len(tx.data["retained"]))
    print("CROSS_VOLUME_BACKUPS:", sum(bool(x.get("backup")) and x["state"] == "DONE" for x in tx.data["operations"]))
    for w in tx.data["worktrees"]:
        print("TEST_WORKTREE:", w["action"])
    print("REPORT:", report)
    print("No gateway restarted, no account data exported, no media or backup deleted.")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--retain-cross-volume", action="store_true", help="Keep cross-volume originals authoritative; map verified junctions instead of copying.")
    a = p.parse_args()
    if not a.apply:
        raise SystemExit("Explicit --apply required; close all Studio windows first.")
    migrate(Path(__file__).resolve().parent, retain_cross_volume=a.retain_cross_volume)

if __name__ == "__main__":
    main()
