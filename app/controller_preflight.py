"""Read-only repository preflight; issue text is never executed."""
from __future__ import annotations
import hashlib,json,subprocess
from pathlib import Path

def run_git(root,args,runner=subprocess.run):
 allowed={'rev-parse','status','worktree','branch','remote','log'}
 if not args or args[0] not in allowed:raise ValueError('GIT_COMMAND_NOT_ALLOWED')
 cp=runner(['git',*args],cwd=str(root),capture_output=True,text=True,timeout=15,check=False,shell=False)
 if cp.returncode:
  if args[:3]==['remote','get-url','origin']:return ''
  raise ValueError('GIT_PREFLIGHT_FAILED')
 return cp.stdout[:20000]

def snapshot(root):
 root=Path(root).resolve()
 if not (root/'.git').exists():raise ValueError('NOT_GIT_REPOSITORY')
 data={'root':str(root),'head':run_git(root,['rev-parse','HEAD']).strip(),'branch':run_git(root,['branch','--show-current']).strip(),'status':run_git(root,['status','--porcelain=v1']),'remote':run_git(root,['remote','get-url','origin']).strip(),'worktrees':run_git(root,['worktree','list','--porcelain'])}
 data['clean']=not bool(data['status']);data['snapshot_sha256']=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest();return data
