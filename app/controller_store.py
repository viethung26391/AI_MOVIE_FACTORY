"""Isolated controller state store with issue deduplication claims."""
from __future__ import annotations
import json,sqlite3,time
from pathlib import Path
from .controller_models import ControllerState
DDL='''CREATE TABLE IF NOT EXISTS controller_issues (fingerprint TEXT PRIMARY KEY, owner TEXT NOT NULL, repo TEXT NOT NULL, number INTEGER NOT NULL, updated_at TEXT NOT NULL, title TEXT NOT NULL, body_hash TEXT NOT NULL, task_kind TEXT NOT NULL, state TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated REAL NOT NULL); CREATE UNIQUE INDEX IF NOT EXISTS controller_issue_identity ON controller_issues(owner,repo,number,updated_at); CREATE TABLE IF NOT EXISTS controller_events (id INTEGER PRIMARY KEY AUTOINCREMENT, fingerprint TEXT NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL, created_at REAL NOT NULL);'''
class ControllerStore:
 def __init__(self,path):self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True);self.db=sqlite3.connect(self.path);self.db.executescript(DDL);self.db.commit()
 def close(self):self.db.close()
 def claim(self,issue):
  now=time.time();d=issue.safe_dict()
  try:
   with self.db:
    self.db.execute('INSERT INTO controller_issues VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(d['fingerprint'],d['owner'],d['repo'],d['number'],d['updated_at'],d['title'],d['body_hash'],d['task_kind'],ControllerState.ISSUE_SEEN.value,'',now,now));self.event(d['fingerprint'],ControllerState.ISSUE_SEEN.value,'issue claimed');return True
  except sqlite3.IntegrityError:return False
 def event(self,fingerprint,state,detail=''):
  self.db.execute('INSERT INTO controller_events(fingerprint,state,detail,created_at) VALUES(?,?,?,?)',(fingerprint,state,str(detail)[:500],time.time()))
 def transition(self,fingerprint,state,detail=''):
  if state not in {x.value for x in ControllerState}:raise ValueError('INVALID_CONTROLLER_STATE')
  with self.db:
   self.db.execute('UPDATE controller_issues SET state=?,summary=?,updated=? WHERE fingerprint=?',(state,str(detail)[:500],time.time(),fingerprint));self.event(fingerprint,state,detail)
 def issue(self,fingerprint):
  r=self.db.execute('SELECT * FROM controller_issues WHERE fingerprint=?',(fingerprint,)).fetchone();return dict(zip([x[0] for x in self.db.execute('PRAGMA table_info(controller_issues)')],r)) if r else None
 def events(self,fingerprint,limit=100):return [dict(x) for x in self.db.execute('SELECT * FROM controller_events WHERE fingerprint=? ORDER BY id DESC LIMIT ?',(fingerprint,limit)).fetchall()]
