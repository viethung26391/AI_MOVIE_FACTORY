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
    strict_root = managed_root()
    if item is None:
        if strict_root is not None:
            raise PermissionError("D_STORAGE_ACTIVE_HOME_REQUIRED")
        return legacy
    target = Path(item["outputs"]) / pid / kind
    if strict_root is not None:
        from .d_storage import physical_path, require_inside
        if physical_path(home) != strict_root / "02. DATA" / "LIVE_FILM":
            raise PermissionError("D_STORAGE_ACTIVE_HOME_REQUIRED")
        canonical = strict_root / "04. OUTPUTS" / "LIVE_FILM"
        if Path(item["outputs"]).absolute() != canonical or require_inside(canonical, strict_root) != canonical:
            raise PermissionError("D_STORAGE_OUTPUT_ROOT_INVALID")
        if physical_path(target) != target:
            raise PermissionError("D_STORAGE_OUTPUT_REPARSE")
        require_inside(target, canonical)
        expected_parent = (strict_root / "02. DATA" / "LIVE_FILM" / "r8" / pid
                           if kind == "records" else strict_root / "03. MEDIA" / "LIVE_FILM" / pid)
        if physical_path(legacy.parent) != expected_parent:
            raise PermissionError("D_STORAGE_OUTPUT_PARENT_REPARSE")
        if legacy.is_symlink() or (os.path.lexists(legacy) and not legacy.is_dir()):
            raise PermissionError("D_STORAGE_OUTPUT_ALIAS_INVALID")
    if os.path.lexists(legacy):
        if legacy.is_junction() and not same_path(legacy, target):
            raise ValueError("FILM_OUTPUT_ALIAS_MISMATCH")
        # Never move a preexisting directory while production is running.
        from .d_storage import check_output
        check_output(legacy)
        # Verified compatibility junction: write new records at the physical
        # destination. Retain existing ordinary legacy folders without moving
        # or splitting their records; they still need a controlled migration.
        if strict_root is not None and legacy.is_junction():
            return target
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
    return target if strict_root is not None else legacy

def output_folder(home, pid):
    return _routed_output(home, pid, "records")

def episode_output_folder(home, pid):
    return _routed_output(home, pid, "episodes")


def export_directory(home, kind="exports"):
    """Resolve the intended output at the source, before opening a save dialog.
    Never create a new active workspace or infer a profile from a filename.
    Non-managed/isolated runs retain their own existing home.
    """
    from .d_storage import physical_path, require_inside
    locations = {"exports": ("04. OUTPUTS", "EXPORTS"),
                 "backups": ("07. BACKUPS", "LIVE_FILM"),
                 "logs": ("08. LOGS", "LIVE_FILM")}
    if kind not in locations:
        raise ValueError("INVALID_EXPORT_KIND")
    root = os.environ.get("HUNGPV_D_STORAGE_ROOT")
    if not root:
        return Path(home)
    if os.environ.get("HUNGPV_WORKSPACE_LAYOUT_ACTIVE") != "1" or not Path(root).is_absolute():
        raise ValueError("D_STORAGE_EXPORT_POLICY_INCOMPLETE")
    root = physical_path(root)
    if os.name == "nt" and root.drive.upper() != "D:":
        raise PermissionError("D_STORAGE_PHYSICAL_DRIVE_REQUIRED")
    if physical_path(home) != require_inside(root / "02. DATA" / "LIVE_FILM", root):
        raise PermissionError("D_STORAGE_ACTIVE_HOME_REQUIRED")
    if kind == "logs":
        from .d_storage import diagnostics_root
        return diagnostics_root(root)
    dest = root.joinpath(*locations[kind])
    actual = require_inside(dest, root)
    if actual != dest or not dest.is_dir():
        raise ValueError("D_STORAGE_EXPORT_ROOT_INVALID")
    return dest


def export_suggestion(home, filename, kind="exports"):
    if not isinstance(filename, str) or not filename or filename in (".", "..") or any(x in filename for x in ("/", chr(92), ":")):
        raise ValueError("EXPORT_FILENAME_REQUIRED")
    return export_directory(home, kind) / filename


def validate_export_target(home, target, kind="exports"):
    """User may explicitly choose another folder in the managed D tree.
    Disallow source checkout, archived original, and escaped physical targets.
    Never silently substitute a different chosen destination.
    """
    from .d_storage import check_output, physical_path
    if not target:
        return target
    export_directory(home, kind)
    if os.environ.get("HUNGPV_D_STORAGE_ROOT"):
        root = physical_path(os.environ["HUNGPV_D_STORAGE_ROOT"])
        chosen = physical_path(target)
        from .d_storage import diagnostics_root
        allowed = (root / "04. OUTPUTS", root / "07. BACKUPS" / "LIVE_FILM", diagnostics_root(root))
        if not any(chosen.is_relative_to(p) for p in allowed):
            raise PermissionError("Chọn nơi xuất trong 04. OUTPUTS, 07. BACKUPS/LIVE_FILM hoặc 08. LOGS/LIVE_FILM.")
    check_output(target)
    return target


def pick_export_file(parent, home, caption, filename, file_filter, kind="exports"):
    from PySide6.QtWidgets import QFileDialog
    suggested = export_suggestion(home, filename, kind)
    target, _ = QFileDialog.getSaveFileName(parent, caption, str(suggested), file_filter)
    return validate_export_target(home, target, kind)


def pick_export_directory(parent, home, caption, kind="exports"):
    from PySide6.QtWidgets import QFileDialog
    dest = export_directory(home, kind)
    target = QFileDialog.getExistingDirectory(parent, caption, str(dest))
    return validate_export_target(home, target, kind)


def managed_root():
    """Resolve the existing verified D workspace, never infer a new data home."""
    from .d_storage import physical_path
    value = os.environ.get("HUNGPV_D_STORAGE_ROOT")
    if not value:
        return None
    if os.environ.get("HUNGPV_WORKSPACE_LAYOUT_ACTIVE") != "1" or not Path(value).is_absolute():
        raise ValueError("D_STORAGE_ROUTE_POLICY_INCOMPLETE")
    root = physical_path(value)
    if os.name == "nt" and root.drive.upper() != "D:":
        raise PermissionError("D_STORAGE_PHYSICAL_DRIVE_REQUIRED")
    return root


def media_directory(home, pid, *parts):
    """Physical destination for new managed media. Existing receipt paths are untouched."""
    from .d_storage import physical_path, require_inside
    root = managed_root()
    if root is None:
        return Path(home).joinpath("media", pid, *parts)
    if physical_path(home) != root / "02. DATA" / "LIVE_FILM":
        raise PermissionError("D_STORAGE_ACTIVE_HOME_REQUIRED")
    for item in (pid, *parts):
        if not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", item):
            raise ValueError("INVALID_MEDIA_PATH_COMPONENT")
    media = root / "03. MEDIA" / "LIVE_FILM"
    if require_inside(media, root) != media or not media.is_dir():
        raise ValueError("D_STORAGE_MEDIA_ROOT_INVALID")
    if not same_path(Path(home) / "media", media):
        raise ValueError("D_STORAGE_MEDIA_ALIAS_MISMATCH")
    dest = media.joinpath(pid, *parts)
    if require_inside(dest, media) != dest:
        raise PermissionError("D_STORAGE_MEDIA_REPARSE")
    return dest


def runtime_directory(kind="STUDIO_TEMP"):
    """Explicit temp directory for managed processes; legacy/test homes unchanged."""
    from .d_storage import require_inside
    root = managed_root()
    if root is None:
        return None
    if kind not in ("STUDIO_TEMP", "FFMPEG_TEMP", "GATEWAY_TEMP", "PYCACHE"):
        raise ValueError("INVALID_RUNTIME_KIND")
    base = root / "06. RUNTIME"
    dest = base / kind
    if require_inside(base, root) != base or not base.is_dir() or require_inside(dest, base) != dest:
        raise PermissionError("D_STORAGE_RUNTIME_REPARSE")
    dest.mkdir(exist_ok=True)
    return dest


def gateway_environment():
    """Environment for newly started children only. Do not relocate existing state."""
    env = dict(os.environ)
    temp = runtime_directory("GATEWAY_TEMP")
    if temp is not None:
        env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
                   PYTHONPYCACHEPREFIX=str(runtime_directory("PYCACHE")))
    return env


# MEGA10: explicit setup/build routes. These entrypoints run before Studio,
# so read the installed policy rather than assuming its environment is set.
DEFAULT_ASR_MODEL = "faster-whisper-small"
MODEL_FILES = ("model.bin", "config.json", "tokenizer.json", "vocabulary.json")


def setup_workspace(source_root):
    from .d_storage import read_policy, physical_path, active_roots
    source = Path(source_root).absolute()
    policy = read_policy(source)
    if policy is None:
        if os.name == "nt" and source.name == "01. Muse Video" and source.drive.upper() == "D:":
            raise ValueError("D_STORAGE_ACTIVATION_REQUIRED")
        return None
    root = physical_path(source.parent)
    if physical_path(source) != root / source.name:
        raise PermissionError("D_STORAGE_SETUP_SOURCE_REPARSE")
    active_roots(source)
    return root


def setup_directory(root, *parts, create=False):
    """Exact physical destination; reject even intra-workspace redirection."""
    from .d_storage import physical_path, require_inside
    root = Path(root)
    if not parts or any(not isinstance(p, str) or not p or p in (".", "..")
                        or "/" in p or chr(92) in p or ":" in p for p in parts):
        raise ValueError("INVALID_SETUP_PATH")
    dest = root.joinpath(*parts)
    if physical_path(root) != root or require_inside(dest, root) != dest:
        raise PermissionError("D_STORAGE_SETUP_REPARSE")
    if create:
        dest.mkdir(parents=True, exist_ok=True)
        if physical_path(dest) != dest:
            raise PermissionError("D_STORAGE_SETUP_REPARSE")
    return dest


def setup_environment(source_root):
    """Child-only settings for explicit installs/builds. No OS sandbox claim."""
    root = setup_workspace(source_root)
    env = dict(os.environ)
    if root is None:
        return env
    temp = setup_directory(root, "06. RUNTIME", "STUDIO_TEMP", "SETUP", create=True)
    cache = setup_directory(root, "06. RUNTIME", "SETUP_CACHE", create=True)
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
               PIP_CACHE_DIR=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "pip", create=True)),
               HF_HOME=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "hf", create=True)),
               TORCH_HOME=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "torch", create=True)),
               XDG_CACHE_HOME=str(cache), PYTHONDONTWRITEBYTECODE="1",
               HF_HUB_CACHE=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "hf", "hub", create=True)),
               HF_ASSETS_CACHE=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "hf", "assets", create=True)),
               HF_XET_CACHE=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "hf", "xet", create=True)),
               PIP_NO_INPUT="1", PYINSTALLER_CONFIG_DIR=str(setup_directory(root, "06. RUNTIME", "SETUP_CACHE", "pyinstaller", create=True)))
    return env


def asr_model_candidates(source_root):
    """Read historical models first; also recognize the new physical install root."""
    source = Path(source_root).resolve()
    runtime = source.parent / "06. RUNTIME"
    return (source / "models" / DEFAULT_ASR_MODEL,
            runtime / "MODELS" / DEFAULT_ASR_MODEL,
            runtime / "MODELS_MANAGED" / DEFAULT_ASR_MODEL)


def model_install_destination(source_root):
    """Return (path, download_needed). Never repair a legacy model in place."""
    from .d_storage import physical_path, require_inside
    source = Path(source_root).resolve()
    root = setup_workspace(source)
    candidates = asr_model_candidates(source)
    if root is None:
        model = candidates[0]
        return model, not all((model / f).is_file() for f in MODEL_FILES)
    for model in candidates:
        if not all((model / f).is_file() for f in MODEL_FILES):
            continue
        actual = require_inside(model, root)
        # Only the documented runtime MODELS alias to source/models is known.
        if actual not in (candidates[0], candidates[1], candidates[2]):
            raise PermissionError("D_STORAGE_MODEL_READ_ALIAS_INVALID")
        for f in MODEL_FILES:
            if physical_path(actual / f) != actual / f:
                raise PermissionError("D_STORAGE_MODEL_FILE_REPARSE")
        return actual, False
    runtime = setup_directory(root, "06. RUNTIME")
    old = runtime / "MODELS"
    name = "MODELS"
    if physical_path(old) != old:
        if physical_path(old) != source / "models":
            raise PermissionError("D_STORAGE_MODEL_ALIAS_INVALID")
        name = "MODELS_MANAGED"
    dest = setup_directory(root, "06. RUNTIME", name, DEFAULT_ASR_MODEL)
    # A partial new installation may be resumed only if it contains no links.
    if dest.exists():
        if not dest.is_dir():
            raise PermissionError("D_STORAGE_MODEL_DEST_INVALID")
        for parent, dirs, files in os.walk(dest, followlinks=False):
            for n in dirs + files:
                p = Path(parent) / n
                if physical_path(p) != p:
                    raise PermissionError("D_STORAGE_MODEL_FILE_REPARSE")
    return dest, True


def build_destinations(source_root, run_id):
    source = Path(source_root).resolve()
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", run_id):
        raise ValueError("INVALID_BUILD_RUN_ID")
    root = setup_workspace(source)
    if root is None:
        return source / "build", source / "dist"
    work = setup_directory(root, "06. RUNTIME", "BUILD", run_id)
    dist = setup_directory(root, "04. OUTPUTS", "EXPORTS", "BUILDS", run_id)
    if os.path.lexists(work) or os.path.lexists(dist):
        raise FileExistsError("BUILD_RUN_ALREADY_EXISTS")
    return work, dist
