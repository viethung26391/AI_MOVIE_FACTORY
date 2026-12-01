"""Main-workspace path adapter. Legacy paths remain valid; no credential relocation here."""
from __future__ import annotations
import json
import os
import re
import subprocess
from pathlib import Path

SCHEMA = 1

def layout_file(source_root):
    return Path(source_root).absolute().parent / "02. DATA" / "workspace_layout.json"

def same_path(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False

def make_junction(link, target):
    link, target = Path(link), Path(target)
    if os.name != "nt":
        raise OSError("Windows directory junctions required")
    if not target.is_dir() or os.path.lexists(link):
        raise FileExistsError("JUNCTION_TARGET_OR_LINK_INVALID")
    link.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HUNGPV_JUNCTION_LINK=str(link.absolute()),
               HUNGPV_JUNCTION_TARGET=str(target.absolute()))
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    "$ErrorActionPreference='Stop'; New-Item -ItemType Junction "
                    "-Path $env:HUNGPV_JUNCTION_LINK -Target $env:HUNGPV_JUNCTION_TARGET | Out-Null"],
                   env=env, check=True, capture_output=True)
    if not link.is_junction() or not same_path(link, target):
        raise OSError("JUNCTION_VERIFY_FAILED")

def read_layout(source_root, *, active_only=False):
    p = layout_file(source_root)
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    if d.get("schema") != SCHEMA or d.get("state") != "READY":
        raise ValueError("WORKSPACE_LAYOUT_NOT_READY")
    if not same_path(d["source_root"], source_root):
        raise ValueError("WORKSPACE_SOURCE_MISMATCH")
    root = Path(source_root).absolute().parent
    from .d_storage import read_policy
    strict = read_policy(source_root)
    names = ("LIVE_FILM",) if strict is not None or active_only else ("ORIGINAL", "LIVE_FILM")
    for name in names:
        item = d["profiles"].get(name)
        if item is None:
            if name == "ORIGINAL" or strict is not None or active_only:
                raise ValueError("ACTIVE_WORKSPACE_REQUIRED")
            continue
        if not same_path(item["legacy"], root / "02. DATA" / name):
            raise ValueError("WORKSPACE_DATA_ALIAS_MISMATCH")
        if not (Path(item["legacy"]) / "studio.db").is_file():
            raise ValueError("WORKSPACE_DATABASE_MISSING")
        if not same_path(Path(item["legacy"]) / "media", root / "03. MEDIA" / name):
            raise ValueError("WORKSPACE_MEDIA_ALIAS_MISMATCH")
        if Path(item["outputs"]).absolute() != root / "04. OUTPUTS" / name:
            raise ValueError("WORKSPACE_OUTPUT_ROOT_MISMATCH")
        if not Path(item["outputs"]).is_dir():
            raise ValueError("WORKSPACE_OUTPUT_ROOT_MISSING")
    return d

def configure_launch(source_root):
    """Only select a verified production profile; don't affect isolated test homes."""
    if os.name != "nt" or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return
    d = read_layout(source_root)
    if d is None:
        if Path(source_root).name == "01. Muse Video" and Path(source_root).drive.upper() == "D:":
            raise ValueError("D_STORAGE_LAYOUT_REQUIRED")
        return
    from .d_storage import read_policy, configure_d_storage
    strict = read_policy(source_root)
    if strict is not None:
        # Existing gateway homes remain authoritative. Do not accept a stale
        # Control Center path override to a different gateway/account store.
        for key, name in (("HUNGPV_GPT_GATEWAY_ROOT", "gpt_source"),
                          ("HUNGPV_MUSE_GATEWAY_HOME", "muse_home"),
                          ("HUNGPV_MUSE_KEY_SOURCE_HOME", "muse_home")):
            os.environ[key] = d[name]
        if not same_path(strict["muse_home"], d["muse_home"]):
            raise ValueError("D_STORAGE_GATEWAY_HOME_MISMATCH")
        configure_d_storage(source_root, strict)
        return
    if Path(source_root).name == "01. Muse Video" and Path(source_root).drive.upper() == "D:":
        raise ValueError("D_STORAGE_ACTIVATION_REQUIRED; run ACTIVATE_D_STORAGE.py --apply")
    home = os.environ.get("HUNGPV_MOVIE_HOME")
    if home and not any(same_path(home, item["legacy"]) for item in d["profiles"].values()):
        return
    os.environ.setdefault("HUNGPV_MOVIE_HOME", d["profiles"]["ORIGINAL"]["legacy"])
    for key, name in (("HUNGPV_GPT_GATEWAY_ROOT", "gpt_source"),
                      ("HUNGPV_MUSE_GATEWAY_HOME", "muse_home"),
                      ("HUNGPV_MUSE_KEY_SOURCE_HOME", "muse_home")):
        os.environ.setdefault(key, d[name])
    os.environ["HUNGPV_WORKSPACE_LAYOUT_ACTIVE"] = "1"

def _routed_output(home, pid, kind):
    if kind == "records":
        legacy = Path(home) / "r8" / pid / "films"
    elif kind == "episodes":
        legacy = Path(home) / "media" / pid / "episodes"
    else:
        raise ValueError("INVALID_OUTPUT_KIND")
    if os.name != "nt" or os.environ.get("HUNGPV_WORKSPACE_LAYOUT_ACTIVE") != "1":
        return legacy
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", pid):
        raise ValueError("INVALID_PROJECT_ID")
    source = Path(__file__).resolve().parents[1]
    d = read_layout(source)
    if d is None:
        raise ValueError("WORKSPACE_LAYOUT_MISSING")
    item = next((v for v in d["profiles"].values() if same_path(home, v["legacy"])), None)
    if item is None:
        return legacy
    target = Path(item["outputs"]) / pid / kind
    if os.path.lexists(legacy):
        if legacy.is_junction() and not same_path(legacy, target):
            raise ValueError("FILM_OUTPUT_ALIAS_MISMATCH")
        # Never move a preexisting directory while production is running.
        from .d_storage import check_output
        check_output(legacy)
        return legacy
    if target.is_symlink() or target.is_junction() or target.parent.is_symlink() or target.parent.is_junction():
        raise ValueError("UNEXPECTED_OUTPUT_REPARSE")
    from .d_storage import check_output
    check_output(target)
    check_output(legacy)
    target.mkdir(parents=True, exist_ok=True)
    if any(target.iterdir()):
        raise ValueError("UNBOUND_FILM_OUTPUT_REVIEW_REQUIRED")
    make_junction(legacy, target)
    return legacy

def output_folder(home, pid):
    return _routed_output(home, pid, "records")

def episode_output_folder(home, pid):
    return _routed_output(home, pid, "episodes")
