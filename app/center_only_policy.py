"""MEGA10 candidate guard. Activate only at the consolidated Center runtime entry.
Historical modules remain importable for offline tests and record inspection.
No transport, credential storage, provider routing or VM control is implemented here.
"""
import os

class CenterOnlyError(RuntimeError):
    pass

_active = False

def center_only():
    return _active or os.environ.get("HUNGPV_MOVIE_CENTER_ONLY") == "1"

def activate_center_only():
    global _active
    _active = True

def require_legacy_allowed(operation):
    if center_only():
        raise CenterOnlyError("CENTER_ONLY_DIRECT_PATH_DISABLED: " + operation)

def require_center_job(backend, *, status_only=False):
    """Never migrate or replay a legacy receipt as a Center job."""
    if backend == "HUB":
        return "HUB"
    if backend in (None, "LEGACY") and status_only is True:
        return "LOCAL_HISTORY_ONLY"
    raise CenterOnlyError("CENTER_ONLY_LEGACY_JOB_QUARANTINED")
