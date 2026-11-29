"""Allowlisted, explicit worktree operations; no push/merge/release commands."""
from __future__ import annotations
from pathlib import Path
import re,subprocess
from .controller_models import safe_slug

def branch_name(project,number,title):return 'controller/'+safe_slug(project,24)+'/'+str(int(number))+'-'+safe_slug(title,40)
def _git(root,args,runner=subprocess.run):
 allowed={'rev-parse','status','worktree','branch'}
 if not args or args[0] not in allowed:raise ValueError('GIT_COMMAND_NOT_ALLOWED')
 return runner(['git',*args],cwd=str(root),capture_output=True,text=True,timeout=30,check=False,shell=False)
def validate_destination(path,base):
 p=Path(path).resolve();b=Path(base).resolve()
 if not p.is_relative_to(b) or p.exists():raise ValueError('WORKTREE_DESTINATION_INVALID')
 return p
def plan(root,base,project,number,title):
 b=branch_name(project,number,title);dest=validate_destination(Path(base)/safe_slug(project,24)/str(number),base);return {'branch':b,'path':str(dest),'source_commit':_git(root,['rev-parse','HEAD']).stdout.strip()}
def create(root,spec,runner=subprocess.run):
 if not spec.get('source_commit') or not re.fullmatch(r'[0-9a-f]{40}',spec['source_commit']):raise ValueError('INVALID_SOURCE_COMMIT')
 p=Path(spec['path']);p.parent.mkdir(parents=True,exist_ok=True)
 cp=runner(['git','worktree','add','-b',spec['branch'],str(p),spec['source_commit']],cwd=str(root),capture_output=True,text=True,timeout=60,check=False,shell=False)
 if cp.returncode:raise ValueError('WORKTREE_CREATE_FAILED')
 return spec
