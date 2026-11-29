"""P3: compare source and publish an explicitly reviewed commit to a review ref only."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

REPO = 'viethung26391/AI_MOVIE_FACTORY'
BASE = 'repos/' + REPO
REMOTE = 'https://github.com/' + REPO + '.git'
SHA = re.compile(r'[0-9a-f]{40}')
MAX_FILE = 512 * 1024
MAX_TOTAL = 4 * 1024 * 1024
MAX_FILES = 100

class SyncError(ValueError):
    pass

def require(ok, code):
    if not ok:
        raise SyncError(code)

def valid_sha(value):
    require(isinstance(value, str) and SHA.fullmatch(value), 'INVALID_COMMIT')
    return value

def git(root, *args):
    exe = shutil.which('git.exe' if os.name == 'nt' else 'git')
    require(exe, 'GIT_MISSING')
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    p = subprocess.run([exe,'--literal-pathspecs','-c','core.fsmonitor=false',*args],
                       cwd=root, env=env, capture_output=True, timeout=30, shell=False)
    require(p.returncode == 0, 'GIT_READ_FAILED')
    require(len(p.stdout) <= MAX_TOTAL, 'GIT_OUTPUT_LIMIT')
    return p.stdout

def local_state(root):
    root = Path(root).resolve()
    actual = Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').rstrip(b'\r\n'))).resolve()
    require(actual == root, 'SOURCE_ROOT_MISMATCH')
    origin = git(root,'remote','get-url','origin').decode().strip()
    require(origin in (REMOTE, REMOTE[:-4], 'git@github.com:'+REPO+'.git'), 'WRONG_SOURCE_REMOTE')
    head = valid_sha(git(root,'rev-parse','HEAD').decode().strip())
    dirty = bool(git(root,'status','--porcelain=v1','--untracked-files=normal','--ignore-submodules=all'))
    return head, dirty

def remote_main(remote):
    return valid_sha(remote.api(BASE+'/git/ref/heads/main')['object']['sha'])

def sync_status(root, remote):
    head, dirty = local_state(root)
    upstream = remote_main(remote)
    code = 'SOURCE_DIRTY' if dirty else 'SYNCED' if head == upstream else 'DIVERGED_OR_AHEAD_BEHIND'
    return {'code':code,'local_head':head,'github_main':upstream,'dirty':dirty}

def safe_path(path):
    require(isinstance(path,str) and len(path)<=180 and re.fullmatch(r'[A-Za-z0-9_./-]+',path), 'PATH_NOT_ALLOWED')
    parts=path.split('/')
    require(all(p and p not in ('.','..') and not p.startswith('.') for p in parts), 'PATH_NOT_ALLOWED')
    require(not re.search(r'(?i)(secret|credential|password|cookie|token|profile|backup|export|cache)',path), 'PRIVATE_PATH')
    suffix=Path(path).suffix.lower()
    require((len(parts)>1 and parts[0] in {'app','tools','tests','docs','PROJECT_MEMORY'} and suffix in {'.py','.md','.txt','.bat','.ps1'}) or
            (len(parts)==1 and (path in {'requirements.txt','launch.py','AGENTS.md','CLAUDE.md'} or re.fullmatch(r'[A-Z0-9_]+\.bat',path))), 'PATH_NOT_ALLOWED')
    return path

SECRET = re.compile(r'''(?ix) (?:-----BEGIN[ ](?:RSA[ ]|EC[ ]|OPENSSH[ ])?PRIVATE[ ]KEY-----|\b(?:ghp_|github_pat_|gho_|ghs_|sk-[a-z0-9_-]{12})[a-z0-9_-]*|\bAKIA[A-Z0-9]{16}\b|\bAIza[a-z0-9_-]{30,}|\b\d{7,12}:[a-z0-9_-]{30,}|(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*["'][^"'\r\n]{12,}["'])''')

def make_plan(root, remote):
    head, dirty = local_state(root)
    require(not dirty, 'SOURCE_DIRTY_REVIEW_REQUIRED')
    base = remote_main(remote)
    require(head != base, 'NOTHING_TO_PUBLISH')
    parents = git(root,'rev-list','--parents','-n','1',head).decode().split()
    require(parents == [head,base], 'REBASE_OR_REVIEW_REQUIRED')
    paths = git(root,'diff','--no-ext-diff','--no-textconv','--no-renames','--name-only','-z',base,head).split(b'\0')
    paths = [safe_path(p.decode('utf-8')) for p in paths if p]
    require(0 < len(paths) <= MAX_FILES, 'FILE_COUNT_LIMIT')
    require(len({p.casefold() for p in paths})==len(paths), 'CASE_COLLISION')
    entries=[]; total=0
    for path in sorted(paths):
        raw=git(root,'ls-tree','-z',head,'--',path)
        require(raw.endswith(b'\0') and raw.count(b'\0')==1, 'DELETE_OR_SPECIAL_FILE_REVIEW_REQUIRED')
        meta, name = raw[:-1].split(b'\t',1)
        mode, typ, blob = meta.decode().split()
        require(name.decode()==path and typ=='blob' and mode in ('100644','100755'), 'SPECIAL_FILE')
        valid_sha(blob)
        size=int(git(root,'cat-file','-s',blob))
        total+=size
        require(size<=MAX_FILE and total<=MAX_TOTAL, 'SOURCE_SIZE_LIMIT')
        data=git(root,'cat-file','blob',blob)
        require(len(data)==size and b'\0' not in data, 'BINARY_OR_CHANGED')
        content=data.decode('utf-8')
        require(not SECRET.search(content), 'POTENTIAL_SECRET_REVIEW_REQUIRED')
        entries.append({'path':path,'mode':mode,'sha256':hashlib.sha256(data).hexdigest(),'content':content})
    summary={'base':base,'head':head,'files':[{k:v for k,v in e.items() if k!='content'} for e in entries]}
    digest=hashlib.sha256(json.dumps(summary,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return summary,digest,entries

def publish(root, remote, approval):
    summary,digest,entries=make_plan(root,remote)
    require(digest==approval, 'APPROVAL_MISMATCH')
    require(remote_main(remote)==summary['base'], 'REMOTE_CHANGED')
    parent=remote.api(BASE+'/git/commits/'+summary['base'])
    base_tree=valid_sha(parent['tree']['sha'])
    tree=remote.api(BASE+'/git/trees',{'base_tree':base_tree,'tree':[
        {'path':e['path'],'mode':e['mode'],'type':'blob','content':e['content']} for e in entries]})
    tree_sha=valid_sha(tree['sha'])
    require(tree_sha==valid_sha(git(root,'rev-parse',summary['head']+'^{tree}').decode().strip()), 'REMOTE_TREE_MISMATCH')
    commit=remote.api(BASE+'/git/commits',{'message':'Reviewed Windows source snapshot '+summary['head'],
                                          'tree':tree_sha,'parents':[summary['base']]})
    commit_sha=valid_sha(commit['sha'])
    require(remote_main(remote)==summary['base'], 'REMOTE_CHANGED_BEFORE_REF')
    ref='refs/heads/sync/windows-review/'+summary['head']+'-'+digest[:12]
    try:
        result=remote.api(BASE+'/git/refs',{'ref':ref,'sha':commit_sha})
        require(result.get('ref')==ref and result.get('object',{}).get('sha')==commit_sha, 'PUBLISH_RECEIPT_UNKNOWN')
    except Exception:
        # An uncertain write is reconciled, never force-pushed or retried blindly.
        try:
            existing=remote.api(BASE+'/git/ref/'+ref.removeprefix('refs/'))
            existing_sha=valid_sha(existing['object']['sha'])
            existing_commit=remote.api(BASE+'/git/commits/'+existing_sha)
            require(existing_commit['tree']['sha']==tree_sha and [x['sha'] for x in existing_commit['parents']]==[summary['base']], 'REVIEW_REF_CONFLICT')
        except Exception:
            raise SyncError('PUBLISH_RECEIPT_UNKNOWN_NO_AUTO_RETRY') from None
        commit_sha=existing_sha
    return {'code':'REVIEW_BRANCH_CONFIRMED','ref':ref,'commit':commit_sha,'file_count':len(entries),'plan_sha256':digest}

def main():
    from tools.sync_agent import GitHub, Journal, state_home, AgentError
    import struct, sys
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['status','plan','publish'])
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--approve-sha256')
    a=p.parse_args()
    if sys.platform!='win32' or sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:
        print('WINDOWS_PYTHON_312_X64_REQUIRED');return 1
    root=a.root.resolve(); home=state_home().resolve();home.mkdir(parents=True,exist_ok=True)
    j=Journal(home/'journal.sqlite3'); remote=GitHub(root)
    try:
        with j.db:j.event('SOURCE_SYNC_STARTED',detail={'mode':a.mode})
        remote.verify()
        if a.mode=='status': detail=sync_status(root,remote);print(json.dumps(detail))
        elif a.mode=='plan':
            summary,digest,_=make_plan(root,remote)
            print(json.dumps(summary,indent=2));print('APPROVAL_SHA256:',digest)
            detail={'code':'PLAN_READY','plan_sha256':digest,'file_count':len(summary['files'])}
        else:
            require(isinstance(a.approve_sha256,str) and re.fullmatch(r'[0-9a-f]{64}',a.approve_sha256),'LOCAL_APPROVAL_REQUIRED')
            detail=publish(root,remote,a.approve_sha256);print(json.dumps(detail))
        with j.db:j.event('SOURCE_SYNC_RESULT',detail=detail)
        return 0
    except (SyncError,AgentError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as ex:
        code=str(ex) if isinstance(ex,SyncError) else 'SOURCE_SYNC_BLOCKED'
        with j.db:j.event('SOURCE_SYNC_BLOCKED',detail={'code':code,'mode':a.mode})
        print(code);return 1
    finally:j.close()

if __name__=='__main__':raise SystemExit(main())
