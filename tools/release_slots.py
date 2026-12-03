"""P5 local version registry. Never modifies or launches the production checkout."""
from __future__ import annotations
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile

HEX = re.compile(r'[0-9a-f]{64}')
MAX_FILES = 12000
MAX_BYTES = 1024**3
MANIFEST = 'SMART_RELEASE.json'

class SlotError(ValueError):
    pass

def require(ok, code):
    if not ok: raise SlotError(code)

def plain(path, directory=False):
    st = path.lstat()
    require(not (getattr(st,'st_file_attributes',0) & 1024), 'REPARSE_POINT')
    require(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode), 'SPECIAL_FILE')
    return st

def safe_path(name):
    require(isinstance(name,str) and len(name)<=240 and re.fullmatch(r'[A-Za-z0-9_./-]+',name), 'BAD_PATH')
    parts=name.split('/')
    for p in parts:
        require(p and p not in ('.','..') and not p.endswith('.') and p.lower() not in {'.git','.venv','.env','__pycache__','local_backups'}, 'BAD_PATH')
        require(not re.fullmatch(r'(?i)CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]',p.split('.')[0]),'BAD_PATH')
    require(Path(name).suffix.lower() not in {'.db','.sqlite','.sqlite3','.log'}, 'PRIVATE_FILE')
    return parts

def hash_file(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def inspect_release(root, approved):
    require(isinstance(approved,str) and HEX.fullmatch(approved), 'APPROVAL_REQUIRED')
    plain(root,True); mp=root/MANIFEST
    require(plain(mp).st_size<=4*1024**2,'MANIFEST_LIMIT')
    raw=mp.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==approved,'MANIFEST_HASH_MISMATCH')
    data=json.loads(raw)
    require(isinstance(data,dict) and type(data.get('schema')) is int and data['schema']==1,'MANIFEST_SCHEMA')
    files=data.get('files')
    require(isinstance(files,dict) and 0<len(files)<=MAX_FILES and {'app/main.py','requirements.txt'}<=set(files),'MANIFEST_INCOMPLETE')
    require(MANIFEST.casefold() not in {n.casefold() for n in files} and len({n.casefold() for n in files})==len(files),'CASE_COLLISION')
    total=0
    for name, expected in files.items():
        parts=safe_path(name); p=root
        for part in parts[:-1]: p=p/part;plain(p,True)
        p=p/parts[-1]; total+=plain(p).st_size
        require(total<=MAX_BYTES,'RELEASE_LIMIT')
        require(isinstance(expected,str) and HEX.fullmatch(expected) and hash_file(p)==expected,'FILE_HASH_MISMATCH')
    return files,raw

class Slots:
    """SQLite durable pointer. An external launcher/health gate is still required."""
    def __init__(self, home):
        self.home=Path(home).absolute();self.home.mkdir(parents=True,exist_ok=True);plain(self.home,True)
        self.releases=self.home/'releases';self.releases.mkdir(exist_ok=True);plain(self.releases,True)
        self.db=sqlite3.connect(self.home/'slots.sqlite3',isolation_level=None,timeout=10)
        self.db.executescript('''PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS slots(id INTEGER PRIMARY KEY CHECK(id=1),active TEXT,previous TEXT,pending TEXT);
        INSERT OR IGNORE INTO slots(id) VALUES(1);
        CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,action TEXT NOT NULL,release TEXT NOT NULL);''')
    def close(self): self.db.close()
    @contextlib.contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try: yield
        except BaseException:
            self.db.rollback();raise
        else: self.db.commit()
    def status(self):
        return dict(zip(('active','previous','pending'),self.db.execute('SELECT active,previous,pending FROM slots WHERE id=1').fetchone()))
    def event(self,action,release): self.db.execute('INSERT INTO events(action,release) VALUES(?,?)',(action,release))
    def verify(self,release):
        require(isinstance(release,str) and HEX.fullmatch(release),'BAD_RELEASE_ID')
        inspect_release(self.releases/release,release)
    def prepare(self,source,approval):
        source=Path(source).absolute(); files,raw=inspect_release(source,approval)
        with self.tx():
            target=self.releases/approval
            if target.exists(): self.verify(approval);return approval
            temp=Path(tempfile.mkdtemp(prefix='prepare-',dir=self.releases))
            try:
                for name in files:
                    dst=temp.joinpath(*safe_path(name));dst.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source/name,dst)
                    with dst.open('r+b') as f: os.fsync(f.fileno())
                with (temp/MANIFEST).open('xb') as f: f.write(raw);f.flush();os.fsync(f.fileno())
                inspect_release(temp,approval)
                os.rename(temp,target)
                self.event('PREPARED',approval)
            finally:
                if temp.exists():shutil.rmtree(temp)
        return approval
    def select(self,release,expected_active):
        """Prepare pending pointer; does NOT change active or start anything."""
        with self.tx():
            s=self.status();require(s['pending'] is None,'PENDING_REVIEW_REQUIRED')
            require(s['active']==expected_active,'ACTIVE_CHANGED')
            require(release!=s['active'],'ALREADY_ACTIVE');self.verify(release)
            if s['active']: self.verify(s['active'])
            self.db.execute('UPDATE slots SET pending=? WHERE id=1',(release,));self.event('PENDING',release)
    def confirm(self,release):
        """Local explicit decision, not evidence of successful application startup."""
        with self.tx():
            s=self.status();require(s['pending']==release and release is not None,'PENDING_MISMATCH')
            self.verify(release)
            if s['active']: self.verify(s['active'])
            self.db.execute('UPDATE slots SET previous=active,active=pending,pending=NULL WHERE id=1');self.event('POINTER_COMMITTED',release)
    def abort(self,release):
        with self.tx():
            require(self.status()['pending']==release and release is not None,'PENDING_MISMATCH')
            self.db.execute('UPDATE slots SET pending=NULL WHERE id=1');self.event('PENDING_ABORTED',release)
    def rollback(self,expected_active):
        with self.tx():
            s=self.status();require(s['pending'] is None and s['active']==expected_active,'STATE_CHANGED')
            require(s['previous'] is not None,'NO_PREVIOUS_RELEASE');self.verify(s['previous'])
            self.db.execute('UPDATE slots SET active=previous,previous=active WHERE id=1');self.event('POINTER_ROLLED_BACK',s['previous'])
            return s['previous']
