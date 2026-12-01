"""Activate D-first Studio storage without relocating running gateways.

Original C projects are retained as an archive, never a writable production
profile. Try a private verified archive copy; skipped old content does not
prevent the D-first production cutover. Do not delete old sources or secrets.
"""
from __future__ import annotations
import argparse
import os
import shutil
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path
from contextlib import closing
from filelock import FileLock
from MIGRATE_MAIN_STORAGE import (atomic_json, snapshot, digest, db_check, reparse,
                                  check_launch_processes, check_studios_closed, git)
from app.workspace_paths import read_layout, same_path
from app.d_storage import (policy_path, read_policy, physical_path, require_inside,
                           active_roots, real_tree, ACTIVE_NAME)

ARCHIVE_DIRS = ("media", "r8", "hf14", "hf16", "cp07", "projects", "packages", "diagnostics")

def private_archive_acl(path, *, initialize=False):
    """Private local archive: owner/current SID only, no inherited broad ACL."""
    script = r'''
$ErrorActionPreference = 'Stop'
$p = $env:HUNGPV_ARCHIVE_DIR
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
if ($env:HUNGPV_ARCHIVE_INITIALIZE -eq '1') {
    $acl = [System.Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($sid)
    $acl.SetAccessRuleProtection($true,$false)
    $inherit = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
    $rule = [System.Security.AccessControl.FileSystemAccessRule]::new($sid,[System.Security.AccessControl.FileSystemRights]::FullControl,$inherit,[System.Security.AccessControl.PropagationFlags]::None,[System.Security.AccessControl.AccessControlType]::Allow)
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $p -AclObject $acl
}
function VerifyPrivate($item) {
    $acl = Get-Acl -LiteralPath $item
    $rules = @($acl.GetAccessRules($true,$true,[System.Security.Principal.SecurityIdentifier]))
    if (!$rules.Count -or $acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { throw 'ARCHIVE_OWNER_MISMATCH' }
    foreach ($r in $rules) {
        if ($r.IdentityReference.Value -ne $sid.Value -or $r.AccessControlType -ne 'Allow') { throw 'ARCHIVE_PERMISSION_MISMATCH' }
    }
    $full = @($rules | Where-Object { ($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::FullControl) -eq [System.Security.AccessControl.FileSystemRights]::FullControl })
    if (!$full.Count) { throw 'ARCHIVE_OWNER_ACCESS_MISSING' }
}
VerifyPrivate $p
if (!(Get-Acl -LiteralPath $p).AreAccessRulesProtected) { throw 'ARCHIVE_ROOT_NOT_PROTECTED' }
if ($env:HUNGPV_ARCHIVE_INITIALIZE -ne '1') {
    Get-ChildItem -LiteralPath $p -Force -Recurse -ErrorAction Stop | ForEach-Object {
        if (($_.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'ARCHIVE_REPARSE_POINT' }
        VerifyPrivate $_.FullName
    }
}
'''
    env = dict(os.environ, HUNGPV_ARCHIVE_DIR=str(path),
               HUNGPV_ARCHIVE_INITIALIZE="1" if initialize else "0")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env=env, capture_output=True)
    if result.returncode:
        raise PermissionError("PRIVATE_ARCHIVE_ACL_VERIFY_FAILED_" + str(result.returncode))

def copy_archive_tree(src, dst):
    """Copy media/receipts, not the old gateway or browser credential tree."""
    snap = snapshot(src)
    required = sum(n for n, _ in snap["files"].values())
    if shutil.disk_usage(dst.parent).free < required + 128*1024*1024:
        raise OSError("ARCHIVE_INSUFFICIENT_SPACE")
    dst.mkdir()
    result = subprocess.run(["robocopy.exe", str(src), str(dst), "/E", "/COPY:DAT",
                             "/DCOPY:DAT", "/XJ", "/R:1", "/W:1",
                             "/NFL", "/NDL", "/NJH", "/NJS", "/NP"], capture_output=True)
    if not 0 <= result.returncode < 8:
        raise OSError("ARCHIVE_ROBOCOPY_FAILED_" + str(result.returncode))
    if snapshot(dst) != snap or snapshot(src) != snap:
        raise ValueError("ARCHIVE_CONTENT_HASH_MISMATCH")
    return {"files": len(snap["files"]), "bytes": required}

def backup_original_db(source, archive):
    # Inspect the actual input before resolving it to an alias target.
    if reparse(source) or reparse(source / "studio.db"):
        raise ValueError("ARCHIVE_DATABASE_REPARSE")
    before = db_check(source)
    dst = archive / "studio.db"
    if dst.exists():
        raise FileExistsError("ARCHIVE_DATABASE_EXISTS")
    with closing(sqlite3.connect((source/"studio.db").resolve().as_uri()+"?mode=ro", uri=True, timeout=5)) as db:
        with closing(sqlite3.connect(dst)) as out:
            db.backup(out)
            if out.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("ARCHIVE_SQLITE_QUICK_CHECK_FAILED")
    after = db_check(archive)
    if before["counts"] != after["counts"] or db_check(source) != before:
        raise ValueError("ARCHIVE_DATABASE_CHANGED")
    return after

def archive_original(source, workspace):
    """Failure here is not a reason to continue writing new films on C."""
    result = {"state":"SKIPPED", "items": [], "path": None}
    if not source.is_dir() or not (source/"studio.db").is_file():
        result["reason"] = "OLD_ORIGINAL_NOT_AVAILABLE"
        return result
    stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    archive = workspace / "07. BACKUPS" / ("ORIGINAL_LEGACY_ARCHIVE_" + stamp)
    require_inside(archive, workspace)
    archive.mkdir()
    result["path"] = str(archive)
    try:
        private_archive_acl(archive, initialize=True)
    except Exception as exc:
        result["reason"] = type(exc).__name__
        return result
    try:
        result["items"].append({"name":"studio.db", "state":"VERIFIED", **backup_original_db(source, archive)})
    except Exception as exc:
        result["items"].append({"name":"studio.db","state":"SKIPPED","reason":type(exc).__name__})
    for name in ARCHIVE_DIRS:
        src, dst = source/name, archive/name
        if not src.is_dir():
            continue
        try:
            print("ARCHIVE_COPY:", name, flush=True)
            result["items"].append({"name":name,"state":"VERIFIED",**copy_archive_tree(src,dst)})
        except Exception as exc:
            result["items"].append({"name":name,"state":"SKIPPED","reason":type(exc).__name__})
    try:
        private_archive_acl(archive)
    except Exception as exc:
        result["state"] = "UNVERIFIED_RETAINED"
        result["reason"] = type(exc).__name__
        return result
    result["state"] = "ARCHIVE_ONLY" if all(x["state"]=="VERIFIED" for x in result["items"]) else "PARTIAL_ARCHIVE_ONLY"
    return result

def activate(source_root, *, copy_legacy=False):
    source_root = Path(source_root).resolve()
    workspace = source_root.parent
    if os.name != "nt" or workspace.drive.upper() != "D:" or source_root.name != "01. Muse Video":
        raise ValueError("D_MAIN_WORKSPACE_REQUIRED")
    if git(source_root, "branch", "--show-current") != "main" or git(source_root, "status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("CLEAN_MAIN_REQUIRED")
    layout = read_layout(source_root, active_only=True)
    if layout is None or ACTIVE_NAME not in layout["profiles"]:
        raise ValueError("FIX01C_LIVE_LAYOUT_REQUIRED")
    active = workspace / "02. DATA" / ACTIVE_NAME
    original = Path(layout["muse_home"])
    if not same_path(layout["profiles"][ACTIVE_NAME]["legacy"], active):
        raise ValueError("ACTIVE_LEGACY_BINDING_MISMATCH")
    # Canonical root and all active paths must be physical D paths, not
    # junctions back into Documents. Don't touch the ORIGINAL junction.
    for name in ("06. RUNTIME/STUDIO_TEMP", "08. LOGS/GATEWAYS", "04. OUTPUTS/EXPORTS"):
        path = workspace / name
        require_inside(path, workspace)
        path.mkdir(parents=True, exist_ok=True)
    roots = active_roots(source_root)
    check_launch_processes(source_root)
    check_studios_closed([active])
    with FileLock(str(active/"studio_instance.lock"), timeout=0):
        before = db_check(active)
        for key, folder in roots.items():
            print("VERIFY_PHYSICAL_ROOT:", key, folder, flush=True)
            real_tree(folder, workspace)
        existing = read_policy(source_root)
        if existing is not None:
            print("D_STORAGE_ALREADY_READY", flush=True)
            return existing
        # Copy/archive is independent of the production cutover. It never
        # deletes or renames the C: source, never opens it as production.
        if copy_legacy:
            try:
                with FileLock(str(original/"studio_instance.lock"),timeout=0):
                    old = archive_original(original, workspace)
            except Exception as exc:
                old = {"state":"SKIPPED", "reason":type(exc).__name__, "items":[]}
        else:
            old = {"state":"SKIPPED_BY_OPERATOR","items":[]}
        if db_check(active) != before:
            raise ValueError("ACTIVE_DATABASE_CHANGED")
        report = {"schema":1, "state":"READY", "workspace":str(workspace),
                  "active":ACTIVE_NAME, "active_home":str(active),
                  "muse_home":str(original), "active_database":before,
                  "legacy_original":"ARCHIVE_ONLY", "legacy_archive":old,
                  "roots":{key:str(physical_path(folder)) for key,folder in roots.items()},
                  "gateway_exception":"Existing independent gateway processes and Windows credential state are not relocated.",
                  "source_head":git(source_root,"rev-parse","HEAD")}
        atomic_json(policy_path(source_root), report)
        read_policy(source_root)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        report_path = workspace/"08. LOGS"/("d_storage_"+stamp+"_"+uuid.uuid4().hex[:8]+".json")
        atomic_json(report_path, report)
        print("ACTIVE_DB_HASH_AND_COUNTS_PASS", flush=True)
        print("LEGACY_ARCHIVE:", old["state"], flush=True)
        for item in old["items"]:
            print("ARCHIVE_ITEM:", item["name"], item["state"], flush=True)
        print("ACTIVE_PHYSICAL_D:", active, flush=True)
        print("GATEWAY_STATE_RETAINED; independent gateway writes not certified D-only", flush=True)
        print("REPORT:", report_path, flush=True)
        print("D_STORAGE_READY", flush=True)
        return report

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true")
    p.add_argument("--copy-legacy", action="store_true")
    args = p.parse_args()
    if not args.apply:
        raise SystemExit("--apply required")
    activate(Path(__file__).resolve().parent, copy_legacy=args.copy_legacy)

if __name__ == "__main__":
    main()
