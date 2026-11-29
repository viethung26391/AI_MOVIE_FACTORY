"""P2-P4: owner-bound task intake, locally authorized self-tests and durable reports."""
from __future__ import annotations
import argparse
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
import uuid

REPO = 'viethung26391/AI_MOVIE_FACTORY'
OWNER_ID = 362676333
REPO_ID = 1476590570
TASK_ISSUE, REPORT_ISSUE = 5, 3
KINDS = frozenset({'STATUS','CHECK_PYTHON','CHECK_FFMPEG','GIT_STATUS','SOURCE_SYNC_STATUS','RUN_CONTROL_SELFTEST'})
BASE = 'repos/' + REPO
MAX_BODY = 4096
MAX_PAGES = 20
REMOTE = 'https://github.com/' + REPO + '.git'

class AgentError(Exception):
    pass

def now():
    return dt.datetime.now(dt.timezone.utc)

def uid(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[0-9a-f]{32}',value))

def state_home():
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home()/'.local'/'share')
    return base/'HungPV'/'AI_MOVIE_FACTORY_SYNC_V1'

@contextlib.contextmanager
def exclusive(path):
    with path.open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b'\0'); f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError: raise AgentError('AGENT_ALREADY_RUNNING') from None
        else:
            import fcntl
            try: fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError: raise AgentError('AGENT_ALREADY_RUNNING') from None
        try: yield
        finally:
            if os.name=='nt':
                f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def parse_comment(comment, agent, clock):
    """Ignore all natural language; only owner-authored targeted envelopes."""
    if not isinstance(comment,dict) or not isinstance(comment.get('user'),dict) or comment['user'].get('id')!=OWNER_ID:
        return None
    body=comment.get('body')
    if not isinstance(body,str) or len(body)>MAX_BODY: return None
    try:
        obj=json.loads(body)
    except (ValueError,RecursionError): return None
    if not isinstance(obj,dict) or obj.get('target')!=agent: return None
    if set(obj)!={'schema','id','target','kind','expires_at'} or type(obj['schema'])!=int or obj['schema']!=1 or not uid(obj['id']):
        raise AgentError('BAD_TASK_SCHEMA')
    if not isinstance(obj['kind'],str) or obj['kind'] not in KINDS:
        raise AgentError('TASK_NOT_ALLOWED')
    try:
        raw=obj['expires_at']
        if not isinstance(raw,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',raw): raise ValueError
        expires=dt.datetime.strptime(raw,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
    except (ValueError,TypeError): raise AgentError('BAD_EXPIRY') from None
    if not clock < expires <= clock+dt.timedelta(hours=24):
        raise AgentError('TASK_EXPIRED_OR_TOO_FAR')
    return obj

class Journal:
    def __init__(self,path):
        self.db=sqlite3.connect(path,timeout=10)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS seen(comment_id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,kind TEXT NOT NULL,state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT UNIQUE NOT NULL,payload TEXT NOT NULL,attempted INTEGER NOT NULL DEFAULT 0,delivered INTEGER NOT NULL DEFAULT 0);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO config VALUES('agent_id',?)",(uuid.uuid4().hex,))
        self.agent=self.db.execute("SELECT value FROM config WHERE key='agent_id'").fetchone()[0]
    def close(self): self.db.close()
    def event(self,state,task=None,kind=None,detail=None):
        eid=uuid.uuid4().hex
        payload={'schema':1,'event_id':eid,'agent':self.agent,'time':now().isoformat(),'state':state}
        if task: payload['task_id']=task
        if kind: payload['kind']=kind
        if detail is not None: payload['detail']=detail
        self.db.execute('INSERT INTO events(id,payload) VALUES(?,?)',(eid,json.dumps(payload,ensure_ascii=True,separators=(',',':'))))
        return eid
    def recover(self):
        with self.db:
            for row in self.db.execute("SELECT * FROM tasks WHERE state IN ('RECEIVED','RUNNING')").fetchall():
                self.db.execute("UPDATE tasks SET state='UNKNOWN' WHERE id=?",(row['id'],))
                self.event('UNKNOWN',row['id'],row['kind'],{'code':'INTERRUPTED_NO_AUTO_REPLAY'})
    def claim(self,comment):
        cid=comment.get('id')
        if type(cid)!=int or cid<=0: return None
        if self.db.execute('SELECT 1 FROM seen WHERE comment_id=?',(cid,)).fetchone(): return None
        with self.db:
            self.db.execute('INSERT INTO seen VALUES(?)',(cid,))
            try: task=parse_comment(comment,self.agent,now())
            except AgentError as exc:
                self.event('REJECTED',detail={'comment_id':cid,'code':str(exc)})
                return None
            if task is None: return None
            cursor=self.db.execute("INSERT OR IGNORE INTO tasks VALUES(?,?,'RECEIVED')",(task['id'],task['kind']))
            if not cursor.rowcount:
                self.event('DUPLICATE',task['id'],task['kind'],{'comment_id':cid})
                return None
            self.event('RECEIVED',task['id'],task['kind'])
            return task
    def transition(self,task,state,detail=None):
        with self.db:
            self.db.execute('UPDATE tasks SET state=? WHERE id=?',(state,task['id']))
            return self.event(state,task['id'],task['kind'],detail)

def executable(name):
    p=shutil.which(name+'.exe' if os.name=='nt' else name)
    if not p: raise AgentError('EXECUTABLE_MISSING')
    return str(Path(p).resolve())

def run_fixed(name,args,root,stdin=None,timeout=30):
    env=dict(os.environ,GH_PROMPT_DISABLED='1',GH_NO_UPDATE_NOTIFIER='1',GH_HOST='github.com',GIT_TERMINAL_PROMPT='0',GIT_OPTIONAL_LOCKS='0')
    result=subprocess.run([executable(name),*args],cwd=root,env=env,input=stdin,capture_output=True,timeout=timeout,shell=False)
    if result.returncode: raise AgentError('COMMAND_FAILED')
    if len(result.stdout)>8*1024*1024: raise AgentError('OUTPUT_LIMIT')
    return result.stdout

class GitHub:
    def __init__(self,root): self.root=root
    def api(self,path,body=None):
        args=['api','--hostname','github.com','--method','GET' if body is None else 'POST',path]
        if body is not None: args+=['--input','-']
        raw=run_fixed('gh',args,self.root,None if body is None else json.dumps(body).encode())
        return json.loads(raw)
    def verify(self):
        user=self.api('user')
        repo=self.api(BASE)
        if user.get('id')!=OWNER_ID or repo.get('id')!=REPO_ID or repo.get('private') is not True:
            raise AgentError('WRONG_GITHUB_IDENTITY')
        for number in (TASK_ISSUE,REPORT_ISSUE):
            issue=self.api(f'{BASE}/issues/{number}')
            if issue.get('number')!=number or issue.get('state')!='open' or 'pull_request' in issue:
                raise AgentError('ISSUE_CHANNEL_UNAVAILABLE')
    def comments(self,number):
        for page in range(1,MAX_PAGES+1):
            data=self.api(f'{BASE}/issues/{number}/comments?per_page=100&page={page}')
            if not isinstance(data,list): raise AgentError('INVALID_GITHUB_RESPONSE')
            yield from data
            if len(data)<100: return
        raise AgentError('CHANNEL_PAGE_LIMIT')
    def send(self,payload):
        return self.api(f'{BASE}/issues/{REPORT_ISSUE}/comments',{'body':payload})

def source_status(root,remote):
    from tools.source_sync import SyncError,sync_status
    try:
        return sync_status(root,remote)
    except SyncError as exc:
        return {'code':'SOURCE_SYNC_BLOCKED','reason':str(exc)}

def record_source_status(journal,detail):
    value=json.dumps(detail,sort_keys=True,separators=(',',':'))
    with journal.db:
        row=journal.db.execute("SELECT value FROM config WHERE key='last_source_status'").fetchone()
        if row and row[0]==value: return False
        journal.db.execute("INSERT OR REPLACE INTO config VALUES('last_source_status',?)",(value,))
        journal.event('SOURCE_SYNC_STATUS',detail=detail)
    return True

def diagnostics(kind,root,remote=None):
    if kind=='SOURCE_SYNC_STATUS':
        if remote is None: raise AgentError('GITHUB_REQUIRED')
        return source_status(root,remote)
    if kind=='STATUS':
        return {'code':'AGENT_RESPONSIVE','windows':os.name=='nt','source_present':(root/'app'/'main.py').is_file()}
    if kind=='CHECK_PYTHON':
        good=sys.version_info[:2]==(3,12) and struct.calcsize('P')==8
        return {'code':'PYTHON_OK' if good else 'PYTHON_MISMATCH','version':'.'.join(map(str,sys.version_info[:3])),'bits':struct.calcsize('P')*8}
    if kind=='CHECK_FFMPEG':
        line=run_fixed('ffmpeg',['-version'],root).splitlines()[0]
        match=re.match(rb'ffmpeg version ([0-9]+\.[0-9]+(?:\.[0-9]+)?)',line)
        return {'code':'FFMPEG_PRESENT','version':match.group(1).decode() if match else 'UNPARSED'}
    if kind=='GIT_STATUS':
        def git(*args): return run_fixed('git',['-c','core.fsmonitor=false',*args],root)
        origin=git('remote','get-url','origin').decode().strip()
        if origin not in (REMOTE,REMOTE[:-4], 'git@github.com:'+REPO+'.git'):
            raise AgentError('WRONG_SOURCE_REMOTE')
        head=git('rev-parse','HEAD').decode().strip()
        if not re.fullmatch(r'[0-9a-f]{40}',head): raise AgentError('BAD_HEAD')
        return {'code':'GIT_STATUS_OK','head':head,'dirty':bool(git('status','--porcelain=v1','--untracked-files=normal','--ignore-submodules=all'))}
    raise AgentError('TASK_NOT_ALLOWED')

def flush(journal,remote,limit=20):
    rows=journal.db.execute('SELECT * FROM events WHERE delivered=0 ORDER BY seq LIMIT ?',(limit,)).fetchall()
    known=None
    for row in rows:
        marker='<!-- HUNGPV-EVENT:'+row['id']+' -->'
        if row['attempted']:
            if known is None:
                known={m.group(1) for c in remote.comments(REPORT_ISSUE)
                       if (c.get('user') or {}).get('id')==OWNER_ID
                       for m in re.finditer(r'<!-- HUNGPV-EVENT:([0-9a-f]{32}) -->',c.get('body') or '')}
            if row['id'] in known:
                with journal.db: journal.db.execute('UPDATE events SET delivered=1 WHERE id=?',(row['id'],))
                continue
        with journal.db: journal.db.execute('UPDATE events SET attempted=1 WHERE id=?',(row['id'],))
        response=remote.send(marker+'\n\n'+'HUNGPV SYNC EVENT\n\n'+chr(96)*3+'json\n'+row['payload']+'\n'+chr(96)*3)
        if not isinstance(response,dict) or type(response.get('id'))!=int:
            raise AgentError('REPORT_RECEIPT_UNKNOWN')
        with journal.db: journal.db.execute('UPDATE events SET delivered=1 WHERE id=?',(row['id'],))

def execute_task(journal,remote,task,root,allow_selftests=False):
    from tools.remote_tasks import TASK,run_selftest
    kind=task['kind']
    if kind==TASK and not allow_selftests:
        journal.transition(task,'BLOCKED',{'code':'LOCAL_SELFTEST_DISABLED'})
        return
    started=journal.transition(task,'RUNNING')
    try:
        flush(journal,remote)
    except (AgentError,OSError,ValueError,subprocess.SubprocessError):
        journal.transition(task,'BLOCKED',{'code':'REPORT_UNAVAILABLE_NOT_EXECUTED'})
        raise
    if not journal.db.execute('SELECT delivered FROM events WHERE id=?',(started,)).fetchone()[0]:
        journal.transition(task,'BLOCKED',{'code':'REPORT_BACKLOG_NOT_EXECUTED'})
        return
    if now()>=dt.datetime.strptime(task['expires_at'],'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc):
        journal.transition(task,'BLOCKED',{'code':'TASK_EXPIRED_BEFORE_EXECUTION'})
        return
    try:
        detail=run_selftest(True) if kind==TASK else diagnostics(kind,root,remote)
        if kind==TASK:
            state='PASS' if detail['code']=='SELFTEST_PASS' else 'FAIL'
        else:
            state='FAIL' if detail['code'] in ('PYTHON_MISMATCH','SOURCE_SYNC_BLOCKED') else 'PASS'
        journal.transition(task,state,detail)
    except (AgentError,OSError,ValueError,IndexError,subprocess.SubprocessError):
        journal.transition(task,'FAIL',{'code':'TASK_FAILED'})

def serve(root,home,interval,once,allow_selftests=False):
    with exclusive(home/'agent.lock'):
        journal=Journal(home/'journal.sqlite3')
        remote=GitHub(root); online=False; verified=False; heartbeat=0.0; waiting=False; success=False
        try:
            journal.recover()
            with journal.db: journal.event('AGENT_STARTED')
            print('Agent ID:',journal.agent,flush=True)
            while True:
                try:
                    if not verified: remote.verify(); verified=True
                    if not online:
                        with journal.db: journal.event('CONNECTED')
                        online=True; waiting=False
                    if time.monotonic()-heartbeat>=300 or heartbeat==0:
                        with journal.db: journal.event('HEARTBEAT')
                        heartbeat=time.monotonic()
                    record_source_status(journal,source_status(root,remote))
                    flush(journal,remote)
                    for comment in remote.comments(TASK_ISSUE):
                        task=journal.claim(comment)
                        if not task: continue
                        execute_task(journal,remote,task,root,allow_selftests)
                        flush(journal,remote)
                    flush(journal,remote)
                    success=True
                except (AgentError,OSError,ValueError,subprocess.SubprocessError):
                    success=False
                    if online or verified:
                        with journal.db: journal.event('DISCONNECTED',detail={'code':'GITHUB_UNAVAILABLE'})
                    elif not waiting:
                        with journal.db: journal.event('WAITING_CONNECTION',detail={'code':'GITHUB_AUTH_OR_NETWORK'})
                    waiting=True
                    online=False;verified=False
                if once: break
                time.sleep(interval if online else max(interval,60))
        except KeyboardInterrupt:
            pass
        finally:
            with journal.db: journal.event('AGENT_STOPPED')
            if online:
                try: flush(journal,remote)
                except (AgentError,OSError,ValueError,subprocess.SubprocessError): pass
            journal.close()
        return success

def monitor(home,watch):
    path=home/'journal.sqlite3'
    if not path.exists(): raise AgentError('AGENT_NOT_INITIALIZED')
    last=0
    with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        while True:
            for seq,payload,delivered in db.execute('SELECT seq,payload,delivered FROM events WHERE seq>? ORDER BY seq',(last,)):
                print(payload,'SENT' if delivered else 'PENDING',flush=True);last=seq
            if not watch: return
            time.sleep(1)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['run','once','monitor','watch'])
    parser.add_argument('--interval',type=int,default=30)
    parser.add_argument('--allow-self-tests',action='store_true',help='Allow only the installed Control Center self-test suite; default off')
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    args=parser.parse_args()
    home=state_home().resolve();home.mkdir(parents=True,exist_ok=True)
    try:
        if args.mode in ('monitor','watch'): monitor(home,args.mode=='watch')
        else:
            if os.name!='nt' or sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:
                raise AgentError('WINDOWS_PYTHON_312_X64_REQUIRED')
            if not 15<=args.interval<=300: raise AgentError('INTERVAL_OUT_OF_RANGE')
            if not serve(args.root.resolve(),home,args.interval,args.mode=='once',args.allow_self_tests): return 1
    except KeyboardInterrupt: pass
    except AgentError as exc: print('SYNC_BLOCKED',str(exc));return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
