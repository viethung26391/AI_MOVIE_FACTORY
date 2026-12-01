"""FIX02B: exact project reconnection and explicit shared installation roots.

No automatic paid requests, no credential persistence, no revision or gate mutation.
A project owner is authoritative, not the most recently selected UI model.
"""
import os
from pathlib import Path
from .cp07_unified_router import RouteError,digest

VERSION='MEGA05 FIX02B'

def configured_root(name,default,*,environ=None):
    env=os.environ if environ is None else environ
    value=env.get(name)
    if not value:return Path(default)
    root=Path(value)
    if not root.is_absolute():raise ValueError(name+'_ABSOLUTE_REQUIRED')
    return root.resolve()

def locked_gpt_selection(owner,accounts,efforts):
    saved=owner['connections']['GPT']
    model=saved['model_id'];matches=[]
    for account in accounts:
        if not account.get('connected') or model not in [m[0] for m in account.get('models',[])]:continue
        for effort in efforts:
            if 'GPT_'+digest({'account':account['id'],'model':model,'effort':effort})[:32]==saved['connection_id']:
                matches.append((account['id'],model,effort))
    if len(matches)!=1:raise RouteError('CP07_LOCKED_GPT_UNAVAILABLE · Cần đúng tài khoản/model/Reasoning đã khóa: '+model+'; không fallback')
    return matches[0]

def restore_runtime(panel,pid):
    """Reconstruct exact existing gateway/pool runtime, not an authorization to send.
    Legacy direct keys must still be entered through the existing explicit dialog.
    """
    from .cp07_studio_candidate import read_owner,bound_runtime
    from .cp07_studio_ui import assemble_runtime,legacy_direct,DIRECT
    owner=read_owner(panel.home,pid)
    if legacy_direct(owner):raise RouteError('CP07_LEGACY_DIRECT_RECONNECT_REQUIRED')
    policy=owner['policy']
    models={p:owner['connections'][p]['model_id'] for p in DIRECT if p in policy['enabled_providers']}
    runtime=assemble_runtime(panel,Path(panel.home).resolve(),pid,policy,models,previous=owner,
        studio_intelligence=owner.get('studio_intelligence',False),
        native_screenplay=bool(owner.get('native_output_version')),
        creative_markdown=bool(owner.get('creative_output_version')))
    bound_runtime(panel.home,pid,runtime)
    panel.cp07_sessions[pid]=runtime
    return runtime
