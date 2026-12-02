"""D-drive production policy: physical paths, not lexical drive names.

The guard covers Python Studio file operations and explicitly checked native
media destinations. It is not an OS sandbox for independent gateways/Windows.
Existing credential stores and the legacy gateway control files are narrow,
documented exceptions; no production media/data exception is allowed.
"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit, unquote

POLICY_NAME = "d_drive_policy.json"
ACTIVE_NAME = "LIVE_FILM"
_GUARD = None

def policy_path(source_root):
    return Path(source_root).absolute().parent / "02. DATA" / POLICY_NAME

def physical_path(path):
    # resolve existing junctions, including existing parents of new files
    return Path(os.fsdecode(path)).absolute().resolve(strict=False)

def require_inside(path, root):
    actual = physical_path(path)
    root = physical_path(root)
    if not actual.is_relative_to(root):
        raise PermissionError("D_STORAGE_OUTSIDE_WORKSPACE: " + str(path))
    return actual

def real_tree(root, workspace):
    """Check all reachable dirs/files under the active roots for escaping links.
    Do not follow an unknown link outside the managed workspace.
    """
    pending = [Path(root)]
    seen = set()
    while pending:
        p = require_inside(pending.pop(), workspace)
        key = os.path.normcase(str(p))
        if key in seen:
            continue
        seen.add(key)
        if not p.exists():
            raise FileNotFoundError("D_STORAGE_PATH_MISSING: " + str(p))
        if p.is_dir():
            with os.scandir(p) as entries:
                for e in entries:
                    # File links as well as directory links must stay inside.
                    require_inside(e.path, workspace)
                    if e.is_dir(follow_symlinks=True):
                        pending.append(Path(e.path))

def read_policy(source_root):
    p = policy_path(source_root)
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    root = physical_path(Path(source_root).parent)
    active = root / "02. DATA" / ACTIVE_NAME
    if d.get("schema") != 1 or d.get("state") != "READY" or d.get("active") != ACTIVE_NAME:
        raise ValueError("D_STORAGE_POLICY_NOT_READY")
    if root != physical_path(d["workspace"]) or active != physical_path(d["active_home"]):
        raise ValueError("D_STORAGE_POLICY_PATH_MISMATCH")
    if os.name == "nt" and root.drive.upper() != "D:":
        raise PermissionError("D_STORAGE_PHYSICAL_DRIVE_REQUIRED")
    if not active.is_dir() or not (active / "studio.db").is_file():
        raise FileNotFoundError("D_STORAGE_ACTIVE_DATABASE_MISSING")
    return d

def diagnostics_root(workspace):
    """Support only the two documented LIVE_FILM diagnostics layouts.

    FIX01C deliberately made 08. LOGS/LIVE_FILM a compatibility alias
    to active/diagnostics, to preserve existing resolved containment checks.
    Do not accept arbitrary aliases to other internal or external folders.
    """
    root = physical_path(workspace)
    data = root / "02. DATA" / ACTIVE_NAME
    logs_parent = root / "08. LOGS"
    logs = logs_parent / ACTIVE_NAME
    legacy = data / "diagnostics"
    if physical_path(data) != data or physical_path(logs_parent) != logs_parent:
        raise PermissionError("D_STORAGE_CANONICAL_ROOT_REPARSE: " + str(logs))
    actual = require_inside(logs, root)
    if actual not in (logs, legacy):
        raise PermissionError("D_STORAGE_CANONICAL_ROOT_REPARSE: " + str(logs))
    if not logs.is_dir() or not legacy.is_dir():
        raise FileNotFoundError("D_STORAGE_ROOT_MISSING: " + str(logs))
    if physical_path(legacy) != actual:
        raise ValueError("D_STORAGE_CANONICAL_BINDING_MISMATCH: diagnostics")
    return actual


def active_roots(source_root):
    root = physical_path(Path(source_root).parent)
    data = root / "02. DATA" / ACTIVE_NAME
    roots = {"data": data, "media": root / "03. MEDIA" / ACTIVE_NAME,
             "outputs": root / "04. OUTPUTS" / ACTIVE_NAME,
             "backups": root / "07. BACKUPS" / ACTIVE_NAME,
             "logs": diagnostics_root(root),
             "runtime": root / "06. RUNTIME" / "STUDIO_TEMP",
             "gateway_logs": root / "08. LOGS" / "GATEWAYS",
             "exports": root / "04. OUTPUTS" / "EXPORTS"}
    for p in roots.values():
        if require_inside(p, root) != p:
            raise PermissionError("D_STORAGE_CANONICAL_ROOT_REPARSE: " + str(p))
        if not p.is_dir():
            raise FileNotFoundError("D_STORAGE_ROOT_MISSING: " + str(p))
    for key, name in (("media","media"),("backups","backups"),("logs","diagnostics")):
        if not os.path.samefile(data / name, roots[key]):
            raise ValueError("D_STORAGE_CANONICAL_BINDING_MISMATCH: " + name)
    return roots

def credential_exceptions(muse_home, environ=None):
    env = os.environ if environ is None else environ
    local = env.get("LOCALAPPDATA")
    dirs = []
    if local:
        base = physical_path(Path(local) / "HungPV")
        dirs = [base / "MovieApiVault", base / "GPT2API_Gateway", base / "Muse2API"]
    gateway = physical_path(Path(muse_home) / "gateway")
    exact = [gateway / "muse2api_managed_instance.json",
             gateway / "muse2api" / ".env",
             gateway / "muse2api" / ".env.tmp"]
    return dirs, exact

class StorageGuard:
    def __init__(self, root, credential_dirs=(), exact_control=()):
        self.root = physical_path(root)
        self.credential_dirs = tuple(physical_path(x) for x in credential_dirs)
        self.exact_control = tuple(physical_path(x) for x in exact_control)

    def check(self, path, *, credential=False, directory=False):
        if isinstance(path, int) or path is None:
            return
        raw = os.fsdecode(path)
        # Python subprocess uses the Windows null device for discarded output.
        if os.name == "nt" and raw.casefold() in ("nul", r"\\.\nul"):
            return
        p = physical_path(raw)
        if p.is_relative_to(self.root):
            return p
        if credential:
            if p in self.exact_control:
                return p
            if directory:
                if any(p.is_relative_to(r) or r.parent == p for r in self.credential_dirs):
                    return p
                if p.is_dir() and any(x.parent == p for x in self.exact_control):
                    return p
            if p.name.startswith(".hf14_") and any(x.name == "muse2api_managed_instance.json" and x.parent == p.parent for x in self.exact_control):
                return p
            if any(p.is_relative_to(r) for r in self.credential_dirs):
                if p.name.endswith((".dpapi", ".dpapi.lock")) or p.name.startswith(".managed-"):
                    return p
        raise PermissionError("D_STORAGE_OUTSIDE_WORKSPACE: " + raw)

    def audit(self, event, args):
        if event == "open":
            path, mode, flags = args
            writing = (isinstance(mode,str) and any(x in mode for x in "wax+")) or (
                isinstance(flags,int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)))
            if writing:
                self.check(path, credential=True)
        elif event == "sqlite3.connect":
            value = os.fsdecode(args[0])
            if value == ":memory:":
                return
            if value.startswith("file:"):
                u = urlsplit(value)
                # Explicit read-only URI is allowed; never authorize an
                # external writable SQLite destination from query parameters.
                # Read-only DBs can need sidecars in WAL mode: external DBs are
                # not active here, so require the file to be in the workspace.
                value = unquote(u.path)
                if os.name == "nt" and len(value)>2 and value[0]=="/" and value[2]==":":
                    value = value[1:]
                if u.netloc:
                    value = "//" + u.netloc + "/" + value.lstrip("/")
            self.check(value)
        elif event in ("os.mkdir", "os.rmdir", "os.remove", "os.chmod", "os.utime", "os.truncate"):
            self.check(args[0], credential=True, directory=event == "os.mkdir")
        elif event in ("os.rename", "os.link"):
            self.check(args[0], credential=True)
            self.check(args[1], credential=True)
        elif event == "os.symlink":
            self.check(args[1])
            src = Path(os.fsdecode(args[0]))
            if not src.is_absolute():
                src = Path(os.fsdecode(args[1])).parent / src
            self.check(src)

def check_output(path):
    """For native media and explicit export targets."""
    if _GUARD is not None:
        _GUARD.check(path)
    elif os.environ.get("HUNGPV_D_STORAGE_ROOT") and os.environ.get("HUNGPV_WORKSPACE_LAYOUT_ACTIVE") == "1":
        require_inside(path, os.environ["HUNGPV_D_STORAGE_ROOT"])
    return path

def configure_d_storage(source_root, policy, *, install_guard=True):
    global _GUARD
    root = physical_path(Path(source_root).parent)
    roots = active_roots(source_root)
    requested = os.environ.get("HUNGPV_MOVIE_HOME")
    if requested and physical_path(requested) != roots["data"]:
        raise PermissionError("D_STORAGE_ACTIVE_HOME_REQUIRED; legacy ORIGINAL is archive only")
    os.environ["HUNGPV_MOVIE_HOME"] = str(roots["data"])
    os.environ["HUNGPV_D_STORAGE_ROOT"] = str(root)
    os.environ["HUNGPV_WORKSPACE_LAYOUT_ACTIVE"] = "1"
    os.environ["HUNGPV_GATEWAY_LOG_ROOT"] = str(roots["gateway_logs"])
    # Respect explicit offline/acceptance overrides; normal launch follows saved auto flags.
    # Storage guard remains installed and existing gateway roots stay authoritative.
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(roots["runtime"])
    # Browser binaries already installed elsewhere remain readable.
    for key, name in (("HF_HOME","huggingface"),("TORCH_HOME","torch"),("XDG_CACHE_HOME","cache")):
        os.environ[key] = str(roots["runtime"] / name)
    import tempfile
    tempfile.tempdir = str(roots["runtime"])
    sys.dont_write_bytecode = True
    if install_guard and _GUARD is None:
        dirs, exact = credential_exceptions(policy["muse_home"])
        _GUARD = StorageGuard(root, dirs, exact)
        sys.addaudithook(_GUARD.audit)
    return roots
