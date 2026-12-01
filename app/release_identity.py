"""Single source release label; Git source identity is not binary verification."""
from functools import lru_cache
from pathlib import Path
import re
import subprocess
import sys

RELEASE='MEGA10 BATCH B1 CANDIDATE'

@lru_cache(maxsize=1)
def release_label():
    root=Path(__file__).resolve().parent.parent
    if getattr(sys,'frozen',False) or not (root/'.git').exists():
        return RELEASE+' · SOURCE UNVERIFIED'
    try:
        commit=subprocess.check_output(['git','-C',str(root),'rev-parse','HEAD'],
            stderr=subprocess.DEVNULL,timeout=2,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).decode('ascii').strip()
        if re.fullmatch('[0-9a-f]{40}',commit):return RELEASE+' · SOURCE '+commit[:8]
    except (OSError,subprocess.SubprocessError,UnicodeError):pass
    return RELEASE+' · SOURCE UNVERIFIED'
