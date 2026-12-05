"""One-shot, read-only Center connection check. No SDK copy or dispatch."""
import json
import os
import subprocess
import sys
from pathlib import Path
from .cp07_hub_boundary import (CENTER_SOURCE_COMMIT, CENTER_CONTRACT_VERSION,
    CENTER_SDK_VERSION, CENTER_PROVIDERS, TOOL_ID, HubNotReady)

EXPECTED_KEYS = frozenset(('connection','tool_id','contract_version','sdk_version',
    'hub_status','provider_scopes','provider_execution','production_ready',
    'dispatch_enabled','sdk_source_commit'))


def decode_report(raw):
    try:
        if not isinstance(raw,bytes) or not 0<len(raw)<=16384:
            raise ValueError()
        d=json.loads(raw.decode('utf-8'))
        if (not isinstance(d,dict) or set(d)!=EXPECTED_KEYS or
            d['connection']!='PREFLIGHT_VERIFIED' or d['tool_id']!=TOOL_ID or
            d['contract_version']!=CENTER_CONTRACT_VERSION or
            d['sdk_version']!=CENTER_SDK_VERSION or
            d['sdk_source_commit']!=CENTER_SOURCE_COMMIT or
            d['hub_status'] not in ('ONLINE','DEGRADED') or
            d['provider_execution']!='NOT_VERIFIED' or
            d['production_ready'] is not False or d['dispatch_enabled'] is not False):
            raise ValueError()
        scopes=d['provider_scopes']
        if (not isinstance(scopes,list) or
            any(not isinstance(x,str) for x in scopes) or
            len(scopes)!=len(set(scopes)) or
            not {'gpt','muse'}<=set(scopes)<=CENTER_PROVIDERS):
            raise ValueError()
        return d
    except (ValueError,TypeError,KeyError,UnicodeError):
        raise HubNotReady('CENTER_REPORT_NOT_VERIFIED') from None


def run_probe(sdk_root,credential):
    """Run the checked-in CLI in a separate Python process, never through shell.

    The CLI verifies actual Center source bytes, decrypts the scoped DPAPI
    credential there and returns only an allowlisted observation. No token or
    raw gateway response enters the Studio process. No automatic fallback.
    """
    root=Path(__file__).resolve().parents[1]
    sdk,cred=Path(sdk_root),Path(credential)
    if not sdk.is_absolute() or not cred.is_absolute():
        raise HubNotReady('CENTER_ABSOLUTE_PATH_REQUIRED')
    env=os.environ.copy()
    for name in ('PYTHONPATH','PYTHONHOME','PYTHONSTARTUP','PYTHONPYCACHEPREFIX'):
        env.pop(name,None)
    args=[sys.executable,'-E','-s','-B','-X','utf8',str(root/'CHECK_GATEWAY_CENTER.py'),
          '--sdk-root',str(sdk),'--credential',str(cred)]
    try:
        out=subprocess.run(args,cwd=root,env=env,stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=35,check=False,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if out.returncode!=0:raise HubNotReady('CENTER_PREFLIGHT_BLOCKED')
        return decode_report(out.stdout)
    except HubNotReady:
        raise
    except (OSError,subprocess.SubprocessError,ValueError):
        raise HubNotReady('CENTER_PREFLIGHT_BLOCKED') from None
