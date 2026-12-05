"""SQLite project repository. One writer (UI event loop), durable change tracking."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
import shutil
import hashlib
import os
import uuid
from .contracts import utcnow,ContractError,VALID_MODES

DDL='''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, idea TEXT NOT NULL,
  mode TEXT NOT NULL, style TEXT NOT NULL, language TEXT NOT NULL,
  subtitles TEXT NOT NULL, aspect TEXT NOT NULL, episodes INTEGER NOT NULL,
  target_sec INTEGER NOT NULL, revision INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS characters (
  project_id TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', master_path TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'DRAFT', revision INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(project_id,id), FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE TABLE IF NOT EXISTS environments (
  project_id TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '', master_path TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'DRAFT', revision INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(project_id,id), FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE TABLE IF NOT EXISTS scenes (
  project_id TEXT NOT NULL, id TEXT NOT NULL, episode_id TEXT NOT NULL,
  title TEXT NOT NULL, script TEXT NOT NULL, duration_sec INTEGER NOT NULL,
  character_ids TEXT NOT NULL DEFAULT '[]', environment_id TEXT NOT NULL DEFAULT '',
  dialogues TEXT NOT NULL DEFAULT '[]',
  script_rev INTEGER NOT NULL DEFAULT 1, board_rev INTEGER NOT NULL DEFAULT 1,
  video_rev INTEGER NOT NULL DEFAULT 1,
  a_rev INTEGER, b_rev INTEGER, c_rev INTEGER,
  scene_video TEXT NOT NULL DEFAULT '',
  storyboard_path TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(project_id,id), FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE TABLE IF NOT EXISTS shots (
  project_id TEXT NOT NULL, id TEXT NOT NULL, scene_id TEXT NOT NULL,
  position INTEGER NOT NULL, prompt TEXT NOT NULL, duration_sec INTEGER NOT NULL,
  character_ids TEXT NOT NULL DEFAULT '[]', environment_id TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'PLANNED', qc_note TEXT NOT NULL DEFAULT '',
  media_path TEXT NOT NULL DEFAULT '', media_hash TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(project_id,id),
  FOREIGN KEY(project_id,scene_id) REFERENCES scenes(project_id,id)
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, scene_id TEXT NOT NULL,
  gate TEXT NOT NULL, revision INTEGER NOT NULL, note TEXT NOT NULL,
  approved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS package_requests (
  request_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_type TEXT NOT NULL,
  base_revision INTEGER NOT NULL, path TEXT NOT NULL, status TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, request_id TEXT NOT NULL,
  base_revision INTEGER NOT NULL, data TEXT NOT NULL, source TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'STAGED', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS muse_accounts (
  project_id TEXT NOT NULL, email TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(project_id,email)
);
CREATE TABLE IF NOT EXISTS muse_jobs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, shot_id TEXT NOT NULL,
  account_email TEXT NOT NULL DEFAULT '', provider_jobid TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'video', status TEXT NOT NULL,
  asset_id TEXT NOT NULL DEFAULT '', media_path TEXT NOT NULL DEFAULT '',
  response_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
-- Non-secret last known proxy diagnostics, scoped by exact Muse2API Account ID.
CREATE TABLE IF NOT EXISTS muse_proxy_checks (
  account_id TEXT PRIMARY KEY,
  proxy_server TEXT NOT NULL,
  exit_ip TEXT NOT NULL DEFAULT '',
  proxy_reachable INTEGER NOT NULL,
  session_ok INTEGER,
  checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS muse_login_profiles (
  id TEXT PRIMARY KEY, label TEXT NOT NULL,
  proxy_server TEXT NOT NULL, proxy_username TEXT NOT NULL,
  gateway_account_id TEXT NOT NULL DEFAULT '',
  last_exit_ip TEXT NOT NULL DEFAULT '',
  last_state TEXT NOT NULL DEFAULT 'CHƯA ĐĂNG NHẬP',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS asset_library (
  asset_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
  owner_type TEXT NOT NULL, owner_id TEXT NOT NULL,
  role TEXT NOT NULL, local_path TEXT NOT NULL, sha256 TEXT NOT NULL,
  approved INTEGER NOT NULL DEFAULT 0,
  source_asset_key TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
  FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE INDEX IF NOT EXISTS idx_asset_owner ON asset_library(project_id,owner_type,owner_id);
CREATE TABLE IF NOT EXISTS workflow_progress (
  work_id TEXT PRIMARY KEY, project_id TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL, item_id TEXT NOT NULL DEFAULT '',
  label TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'Chuẩn bị',
  state TEXT NOT NULL DEFAULT 'QUEUED', percent INTEGER,
  done_units INTEGER, total_units INTEGER, account_id TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  finished_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_progress_project ON workflow_progress(project_id,updated_at);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL,
  kind TEXT NOT NULL, detail TEXT NOT NULL, time TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_shots_scene ON shots(project_id,scene_id,position);
CREATE INDEX IF NOT EXISTS idx_jobs_shot ON muse_jobs(project_id,shot_id,status);
CREATE TABLE IF NOT EXISTS ai_exchanges (
  exchange_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL DEFAULT '', provider TEXT NOT NULL, task TEXT NOT NULL,
  model TEXT NOT NULL DEFAULT '', request_id TEXT NOT NULL DEFAULT '', policy TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL, send_boundary INTEGER NOT NULL DEFAULT 0,
  request_sha256 TEXT NOT NULL, response_sha256 TEXT NOT NULL DEFAULT '',
  request_bytes INTEGER NOT NULL DEFAULT 0, response_bytes INTEGER NOT NULL DEFAULT 0,
  usage_json TEXT NOT NULL DEFAULT '{}', error_code TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, receive_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ai_exchanges_project_time ON ai_exchanges(project_id,created_at);
CREATE INDEX IF NOT EXISTS idx_ai_exchanges_provider_time ON ai_exchanges(provider,created_at);
CREATE INDEX IF NOT EXISTS idx_ai_exchanges_request ON ai_exchanges(provider,request_id,request_sha256);
'''

class Store:
    def __init__(self,path,recover_progress=True):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path)
        self.db.row_factory=sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA busy_timeout=5000')
        self.db.executescript(DDL)
        self._ensure_production_columns()
        from .native import install
        install(self)
        from .dialogue_r7 import install as install_r7
        install_r7(self)
        from .production_control import install as install_control
        install_control(self)
        # A restarted desktop cannot know which local background worker finished.
        # Never advertise a stale RUNNING task as genuinely still processing.
        if recover_progress:
          with self.db:
            self.db.execute("UPDATE workflow_progress SET state='INTERRUPTED', "
                            "detail='Ứng dụng đã đóng trước khi xác minh kết quả; cần kiểm tra lại', "
                            "percent=NULL,finished_at=? WHERE state='RUNNING'", (utcnow(),))
        # Preserve old R1 jobs, but prevent the new adapter polling non-Muse2API IDs.
        with self.db:
            self.db.execute("UPDATE muse_jobs SET status='LEGACY_REVIEW' "
                            "WHERE provider_jobid!='' AND provider_jobid NOT LIKE 'task_%' AND provider_jobid NOT LIKE 'img_%' AND provider_jobid NOT LIKE 'image_%' "
                            "AND status IN ('SUBMITTING','UNKNOWN','started','completed')")
    def _ensure_production_columns(self):
        # Preserve existing R1-R4.1 data: additive, idempotent SQLite migrations.
        cols={x['name'] for x in self.many('PRAGMA table_info(shots)')}
        with self.db:
            if 'production_json' not in cols:
                self.db.execute("ALTER TABLE shots ADD COLUMN production_json TEXT NOT NULL DEFAULT '{}'")
            if 'reference_asset_ids' not in cols:
                self.db.execute("ALTER TABLE shots ADD COLUMN reference_asset_ids TEXT NOT NULL DEFAULT '[]'")

    def start_progress(self,pid,category,label,item_id='',account_id='',work_id=None):
        from .progress import VALID_STATES
        if pid and not self.project(pid): raise ValueError('Dự án không tồn tại')
        work_id=work_id or 'WORK_'+uuid.uuid4().hex[:18].upper()
        now=utcnow()
        with self.transaction():
            self.db.execute('''INSERT INTO workflow_progress(work_id,project_id,category,item_id,label,stage,
                            state,percent,done_units,total_units,account_id,detail,created_at,updated_at)
                            VALUES(?,?,?,?,?,'Chuẩn bị','QUEUED',NULL,NULL,NULL,?,'',?,?)''',
                            (work_id,pid or '',str(category)[:80],str(item_id)[:140],
                             str(label)[:200],str(account_id)[:120],now,now))
        return work_id

    def set_progress(self,work_id,stage=None,state=None,percent=None,done=None,total=None,detail=None,
                     account_id=None,clear_percent=False):
        from .progress import VALID_STATES,units_percent,clean_progress_detail
        row=self.one('SELECT * FROM workflow_progress WHERE work_id=?',(work_id,))
        if not row:raise ValueError('Không tìm thấy task tiến độ')
        next_state=state or row['state']
        if next_state not in VALID_STATES:raise ValueError('Trạng thái tiến độ không hợp lệ')
        if done is not None or total is not None:
            if done is None or total is None:raise ValueError('Thiếu tử số/mẫu số tiến độ')
            percent=units_percent(done,total)
            if percent is None:raise ValueError('Giá trị tiến độ không hợp lệ')
        if percent is not None and (isinstance(percent,bool) or not isinstance(percent,int) or not 0<=percent<=100):
            raise ValueError('Phần trăm tiến độ không hợp lệ')
        # No stale percentages when the stage changes to an unknown-duration remote task.
        if clear_percent or (percent is None and stage is not None and stage!=row['stage']):
            shown_percent=None
        elif percent is None:
            shown_percent=row['percent']
        else:shown_percent=percent
        if next_state=='DONE':shown_percent=100
        if next_state in ('FAILED','INTERRUPTED','CANCELLED') and percent is None:
            shown_percent=None
        finished=utcnow() if next_state in ('DONE','FAILED','INTERRUPTED','CANCELLED') else ''
        with self.transaction():
            self.db.execute('''UPDATE workflow_progress SET stage=?,state=?,percent=?,done_units=?,total_units=?,
                            detail=?,account_id=?,updated_at=?,finished_at=? WHERE work_id=?''',
                            (str(stage if stage is not None else row['stage'])[:160],next_state,shown_percent,
                             done if done is not None else row['done_units'],
                             total if total is not None else row['total_units'],
                             clean_progress_detail(detail if detail is not None else row['detail']),
                             str(account_id if account_id is not None else row['account_id'])[:120],
                             utcnow(),finished,work_id))

    def progress_rows(self,pid='',limit=100):
        limit=max(1,min(500,int(limit)))
        if pid:
            return self.many('SELECT * FROM workflow_progress WHERE project_id=? ORDER BY updated_at DESC LIMIT ?',
                             (pid,limit))
        return self.many('SELECT * FROM workflow_progress ORDER BY updated_at DESC LIMIT ?',(limit,))

    def assets(self,pid,owner_type=None,owner_id=None):
        sql='SELECT * FROM asset_library WHERE project_id=?'
        args=[pid]
        if owner_type:
            sql+=' AND owner_type=?';args.append(owner_type)
        if owner_id:
            sql+=' AND owner_id=?';args.append(owner_id)
        return self.many(sql+' ORDER BY created_at,asset_id',tuple(args))

    def asset(self,pid,assetid):
        return self.one('SELECT * FROM asset_library WHERE project_id=? AND asset_id=?',(pid,assetid))

    def register_media_asset(self,pid,kind,owner_id,path,role='muse_download'):
        if kind=='prop':
            from .cp07_ufs_prop_master import ROLE,read_slot
            from .cp07_studio_candidate import read_owner
            slot=self.one('SELECT * FROM native_slots WHERE project_id=? AND owner_type=? AND owner_id=? AND role=?',(pid,kind,owner_id,ROLE))
            if not slot or role!=ROLE:raise ValueError('UFS_PROP_MASTER_SLOT_REQUIRED')
            read_slot(self,pid,read_owner(self.path.parent,pid),json.loads(slot['spec'])['ufs_prop'])
        elif kind not in ('character','environment','storyboard','keyframe'):
            raise ValueError('Sai loại ảnh')
        src=Path(path)
        if not src.is_file() or src.suffix.lower() not in ('.png','.jpg','.jpeg','.webp'):
            raise ValueError('File ảnh không tồn tại/không hỗ trợ')
        with src.open('rb') as f: h=hashlib.file_digest(f,'sha256').hexdigest()
        old=self.one('SELECT * FROM asset_library WHERE project_id=? AND owner_type=? AND owner_id=? AND sha256=?',
                     (pid,kind,owner_id,h))
        if old:return old['asset_id']
        aid='AST_'+uuid.uuid4().hex[:14].upper()
        with self.transaction():
            self.db.execute('INSERT INTO asset_library VALUES(?,?,?,?,?,?,?,?,?,?)',
                (aid,pid,kind,owner_id,role,str(src),h,0,'',utcnow()))
        return aid

    def approve_gallery_asset(self,pid,asset_id):
        asset=self.asset(pid,asset_id)
        if not asset:raise ValueError('Không tìm thấy ảnh')
        if asset['owner_type']=='prop':raise ValueError('UFS_PROP_MASTER_REVIEW_REQUIRED · Khóa qua slot AUTO có kiểm định')
        if not Path(asset['local_path']).is_file():raise ValueError('Ảnh không còn tồn tại')
        if asset['owner_type'] in ('character','environment'):
            table={'character':'characters','environment':'environments'}[asset['owner_type']]
            row=self.one(f'SELECT * FROM {table} WHERE project_id=? AND id=?', (pid,asset['owner_id']))
            if not row or row['status']!='APPROVED':
                raise ValueError('Chỉ duyệt ảnh phụ sau khi đã duyệt Master chính')
        with self.transaction():
            self.db.execute('UPDATE asset_library SET approved=1 WHERE asset_id=?',(asset_id,))
            self._event(pid,'IMAGE_REFERENCE_APPROVED',asset_id)

    def ai_exchange_begin(self,record):
        """Additive audit projection; no prompt/response/secrets are stored."""
        required=('exchange_id','provider','task','request_sha256')
        if any(not isinstance(record.get(k),str) or not record[k] for k in required):raise ValueError('AI exchange identity incomplete')
        with self.transaction():
            self.db.execute('''INSERT OR IGNORE INTO ai_exchanges(exchange_id,project_id,provider,task,model,request_id,policy,state,send_boundary,request_sha256,request_bytes,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',(record['exchange_id'],str(record.get('project_id') or ''),record['provider'],record['task'],str(record.get('model') or ''),str(record.get('request_id') or ''),str(record.get('policy') or ''),str(record.get('state','SUBMIT_PENDING')),int(bool(record.get('send_boundary'))),record['request_sha256'],int(record.get('request_bytes') or 0),utcnow(),utcnow()))
        return self.one('SELECT * FROM ai_exchanges WHERE exchange_id=?',(record['exchange_id'],))
    def ai_exchange_finish(self,exchange_id,state,response_sha256='',response_bytes=0,usage=None,error_code=''):
        if state not in ('RECEIVED','FAILED','UNKNOWN','REFUSED'):raise ValueError('Invalid AI exchange terminal state')
        with self.transaction():self.db.execute('UPDATE ai_exchanges SET state=?,response_sha256=?,response_bytes=?,usage_json=?,error_code=?,receive_at=?,updated_at=? WHERE exchange_id=?',(state,response_sha256,int(response_bytes or 0),json.dumps(usage or {},ensure_ascii=False,sort_keys=True),str(error_code or '')[:120],utcnow(),utcnow(),exchange_id))
        return self.one('SELECT * FROM ai_exchanges WHERE exchange_id=?',(exchange_id,))
    def ai_exchanges(self,pid='',limit=100):
        if pid:return self.many('SELECT * FROM ai_exchanges WHERE project_id=? ORDER BY created_at DESC LIMIT ?',(pid,limit))
        return self.many('SELECT * FROM ai_exchanges ORDER BY created_at DESC LIMIT ?',(limit,))

    def close(self): self.db.close()
    @contextmanager
    def transaction(self):
        with self.db:
            yield
    def many(self,sql,args=()): return [dict(x) for x in self.db.execute(sql,args).fetchall()]
    def one(self,sql,args=()):
        x=self.db.execute(sql,args).fetchone()
        return dict(x) if x else None
    def _event(self,project,kind,detail):
        self.db.execute('INSERT INTO events(project_id,kind,detail,time) VALUES(?,?,?,?)',(project,kind,detail,utcnow()))
    def _bump(self,project,kind,detail):
        self.db.execute('UPDATE projects SET revision=revision+1 WHERE id=?',(project,))
        self._event(project,kind,detail)
    def projects(self): return self.many('SELECT * FROM projects ORDER BY created_at DESC')
    def project(self,pid):return self.one('SELECT * FROM projects WHERE id=?',(pid,))
    def _insert_project(self,title,idea,mode,style,language,subtitles,aspect,episodes,target_sec,ufs_setup):
        if mode not in VALID_MODES: raise ValueError('Chế độ sai')
        if not title.strip() or not idea.strip():raise ValueError('Cần nhập tên phim và ý tưởng')
        if not 1<=int(episodes)<=1000 or not 10<=int(target_sec)<=20000:raise ValueError('Số tập hoặc thời lượng không hợp lệ')
        if ufs_setup is not None:
            from .cp07_ufs_setup import verify_project_inputs
            verify_project_inputs(ufs_setup['recipe_id'],ufs_setup['recipe_inputs'],episodes)
        pid='MOV_'+uuid.uuid4().hex[:10].upper()
        self.db.execute('INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (pid,title.strip(),idea.strip(),mode,style,language,subtitles,aspect,int(episodes),int(target_sec),0,utcnow()))
        self._event(pid,'PROJECT_CREATED',title)
        if ufs_setup is not None:
            from .cp07_ufs_setup import save_selection
            from .cp07_ufs_master_seed import seed_new_project
            save_selection(self.path.parent,pid,ufs_setup)
            seed_new_project(self,pid,ufs_setup)
        return pid
    def create_project(self,title,idea,mode='ANIMATED_REELS',style='3D Animation',language='vi-VN',subtitles='VI+EN',aspect='9:16',episodes=1,target_sec=60,*,ufs_setup=None):
        if ufs_setup is not None:
            from .cp07_ufs_batch import count
            if count(ufs_setup['recipe_inputs'])!=1:raise ValueError('UFS_BATCH_USE_CREATE_PROJECT_BATCH')
        with self.transaction():
            return self._insert_project(title,idea,mode,style,language,subtitles,aspect,episodes,target_sec,ufs_setup)
    def create_project_batch(self,rows,prepared,mode,style,language,subtitles,aspect,target_sec,*,dialogue_mode='auto',buffer_percent=100/3):
        from .cp07_ufs_batch import child_setups,persist
        from .cp07_ufs_setup import prepare,cache_path
        from .film_skill_recipe import read_pinned_bundle
        from .dialogue_r7 import MODES
        from .hf12_director import configure
        from .hf16_fix01j import configure as configure_j
        rows,children=child_setups(prepared,rows)
        if dialogue_mode not in MODES:raise ValueError('Chế độ thoại sai')
        raw=read_pinned_bundle(cache_path(self.path.parent))
        children=[prepare(self.path.parent,raw,c['recipe_id'],c['recipe_inputs']) for c in children]
        projects=[]
        with self.transaction():
            for row,setup in zip(rows,children):
                pid=self._insert_project(row['title'],row['idea'],mode,style,language,subtitles,aspect,row['episodes'],target_sec,setup)
                selected='silent' if language=='none' else dialogue_mode
                minimum,maximum=MODES[selected];exception=selected not in ('silent','auto')
                # Exact initialization semantics of dialogue_r7.set_policy,
                # inside the outer transaction rather than nested commit.
                self.db.execute('INSERT OR REPLACE INTO r7_policy VALUES(?,?)',(pid,selected))
                self.db.execute('INSERT OR REPLACE INTO r7_coverage_policy VALUES(?,?,?,?)',(pid,minimum,maximum,int(exception)))
                self._bump(pid,'DIALOGUE_POLICY',f'{selected}: {minimum}–{maximum}%; exception={exception}')
                configure(self,pid,buffer_percent)
                if buffer_percent==100:configure_j(self.path.parent,pid,{'enabled':True,'shot_expansion':True})
                projects.append(self.project(pid))
            return persist(self.path.parent,projects,children)
    def delete_project(self, pid, backup_dir):
        """Conservative, recoverable project deletion; leave media paths and Muse accounts untouched.

        Reject unresolved tasks. Back up the complete database before any deletion, including WAL state.
        Referential constraints are honored by deleting descendants before parents.
        """
        import datetime
        p = self.project(pid)
        if not p:
            raise ValueError('Dự án không tồn tại hoặc đã bị xóa.')
        active = self.one("""SELECT COUNT(*) AS n FROM muse_jobs WHERE project_id=?
            AND LOWER(status) IN ('submitting','unknown','pending','queued','running',
                                  'processing','in_progress','started','canceling')""", (pid,))
        if active['n']:
            raise ValueError(f'Dự án có {active["n"]} tác vụ Muse chưa kết thúc/chưa rõ trạng thái. '
                             'Không xóa để tránh mất theo dõi job đang chạy.')
        backup_dir=Path(backup_dir)
        backup_dir.mkdir(parents=True,exist_ok=True)
        stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
        backup=backup_dir/f'BEFORE_DELETE_{pid}_{stamp}.sqlite3'
        if backup.exists():raise ValueError('Trùng đường dẫn sao lưu; hủy thao tác.')
        dest=sqlite3.connect(backup)
        try:
            self.db.backup(dest)
        finally:
            dest.close()
        # The project deletion always removes database associations but NEVER touches disk media.
        with self.transaction():
            self.db.execute('DELETE FROM r8_identity_conflicts WHERE job_id IN (SELECT id FROM muse_jobs WHERE project_id=?)',(pid,))
            self.db.execute('DELETE FROM r8_output_options WHERE project_id=?',(pid,))
            self.db.execute('DELETE FROM r8_import_history WHERE project_id=?',(pid,))
            self.db.execute('DELETE FROM r8_job_identity WHERE job_id IN (SELECT id FROM muse_jobs WHERE project_id=?)',(pid,))
            self.db.execute('DELETE FROM r8_control_events WHERE project_id=?',(pid,))
            for table in ('r7_voice','r7_policy','r7_audio','r7_repairs','native_attempts','native_slots','workflow_progress','muse_jobs','approvals','shots','asset_library','scenes','characters','environments',
                          'package_requests','proposals','muse_accounts','events'):
                self.db.execute(f'DELETE FROM {table} WHERE project_id=?',(pid,))
            self.db.execute('DELETE FROM projects WHERE id=?',(pid,))
            self._event('__SYSTEM__','PROJECT_DELETED',pid)
        return {'project_id':pid,'database_backup':str(backup),
                'media_files_deleted':0}

    def proxy_check(self, account_id):
        return self.one('SELECT * FROM muse_proxy_checks WHERE account_id=?',(str(account_id),))

    def save_proxy_check(self, account_id, server, result):
        """Only persist tests that the gateway explicitly says used SAVED proxy."""
        if result.get('tested_saved_proxy') is not True:
            return False
        reach=result.get('proxy_reachable')
        if not isinstance(reach,bool):
            return False
        session=result.get('session_ok')
        session_value=(int(session) if isinstance(session,bool) else None)
        # Do not retain stale IP if current test failed or no IP was returned.
        exit_ip=str(result.get('exit_ip') or '').strip() if reach else ''
        with self.transaction():
            self.db.execute("""INSERT INTO muse_proxy_checks
                  (account_id,proxy_server,exit_ip,proxy_reachable,session_ok,checked_at)
                  VALUES(?,?,?,?,?,?)
                  ON CONFLICT(account_id) DO UPDATE SET
                  proxy_server=excluded.proxy_server, exit_ip=excluded.exit_ip,
                  proxy_reachable=excluded.proxy_reachable,
                  session_ok=excluded.session_ok, checked_at=excluded.checked_at
                  """,(str(account_id),str(server),exit_ip,int(reach),session_value,utcnow()))
        return True

    def set_proxy_session(self, account_id, session_ok):
        """Remember an explicit session result without inventing a proxy test."""
        if not isinstance(session_ok,bool):
            return False
        with self.transaction():
            self.db.execute('UPDATE muse_proxy_checks SET session_ok=?,checked_at=? '
                            'WHERE account_id=?',(int(session_ok),utcnow(),str(account_id)))
        return True

    def invalidate_proxy_check(self, account_id, server=''):
        """Explicitly invalidate prior result after a proxy save, even if IP is unchanged."""
        with self.transaction():
            self.db.execute("""INSERT INTO muse_proxy_checks
                (account_id,proxy_server,exit_ip,proxy_reachable,session_ok,checked_at)
                VALUES(?,?,'',-1,NULL,?)
                ON CONFLICT(account_id) DO UPDATE SET
                    proxy_server=excluded.proxy_server,exit_ip='',proxy_reachable=-1,
                    session_ok=NULL,checked_at=excluded.checked_at""",
                (str(account_id),str(server),utcnow()))

    def clear_proxy_check(self, account_id):
        with self.transaction():
            self.db.execute('DELETE FROM muse_proxy_checks WHERE account_id=?',(str(account_id),))

    def login_profiles(self):
        return self.many('SELECT * FROM muse_login_profiles ORDER BY created_at,id')

    def login_profile(self, profile_id):
        return self.one('SELECT * FROM muse_login_profiles WHERE id=?',(profile_id,))

    def add_login_profile(self, label, proxy_server, proxy_username):
        from .login_manager import normalize_http_proxy
        label=str(label or '').strip()
        if not label or len(label)>70:
            raise ValueError('Nhãn Muse phải từ 1 đến 70 ký tự')
        server=normalize_http_proxy(proxy_server,proxy_username)
        if len(self.login_profiles())>=20:
            raise ValueError('Giới hạn giao diện quản lý 20 Muse; không tạo slot mới.')
        profile_id='MPL_'+uuid.uuid4().hex[:12].upper()
        with self.transaction():
            self.db.execute('INSERT INTO muse_login_profiles '
                            '(id,label,proxy_server,proxy_username,created_at) VALUES(?,?,?,?,?)',
                            (profile_id,label,server,proxy_username.strip(),utcnow()))
        return profile_id

    def set_login_status(self,profile_id,state,account_id='',exit_ip=''):
        if not self.login_profile(profile_id):raise ValueError('Profile Muse không tồn tại')
        with self.transaction():
            self.db.execute('UPDATE muse_login_profiles SET last_state=?, '
                            'gateway_account_id=CASE WHEN ? != "" THEN ? ELSE gateway_account_id END, '
                            'last_exit_ip=CASE WHEN ? != "" THEN ? ELSE last_exit_ip END '
                            'WHERE id=?',(state,account_id,account_id,exit_ip,exit_ip,profile_id))

    def remove_login_profile(self,profile_id):
        if not self.login_profile(profile_id):raise ValueError('Không tìm thấy Chrome Profile')
        with self.transaction():
            self.db.execute('DELETE FROM muse_login_profiles WHERE id=?',(profile_id,))
        # Caller removes Windows proxy secret separately. Do not delete browser folder.

    def characters(self,pid):return self.many('SELECT * FROM characters WHERE project_id=? ORDER BY id',(pid,))
    def environments(self,pid):return self.many('SELECT * FROM environments WHERE project_id=? ORDER BY id',(pid,))
    def scenes(self,pid):return self.many('SELECT * FROM scenes WHERE project_id=? ORDER BY episode_id,id',(pid,))
    def shots(self,pid,scene_id=None):
        if scene_id: return self.many('SELECT * FROM shots WHERE project_id=? AND scene_id=? ORDER BY position,id',(pid,scene_id))
        return self.many('SELECT * FROM shots WHERE project_id=? ORDER BY scene_id,position,id',(pid,))
    def scene(self,pid,sid):return self.one('SELECT * FROM scenes WHERE project_id=? AND id=?',(pid,sid))
    def shot(self,pid,sid):return self.one('SELECT * FROM shots WHERE project_id=? AND id=?',(pid,sid))
    def account_list(self,pid):return self.many('SELECT * FROM muse_accounts WHERE project_id=? ORDER BY email',(pid,))
    def jobs(self,pid):return self.many('SELECT * FROM muse_jobs WHERE project_id=? ORDER BY created_at DESC',(pid,))
    def add_account(self,pid,email):
        email=email.strip()
        if '@' not in email or len(email)>254:raise ValueError('Email chưa hợp lệ')
        with self.transaction():
            self.db.execute('INSERT OR REPLACE INTO muse_accounts VALUES(?,?,1)',(pid,email))
            self._bump(pid,'ACCOUNT_ADDED',email)
    def _next_id(self,table,pid,prefix,digits=3):
        rows=self.many(f'SELECT id FROM {table} WHERE project_id=? AND id LIKE ?',(pid,prefix+'%'))
        nums=[int(x['id'][len(prefix):]) for x in rows if x['id'][len(prefix):].isdigit()]
        return prefix + str(max(nums,default=0)+1).zfill(digits)
    def _require_scene(self,pid,sid):
        s=self.scene(pid,sid)
        if not s:raise ValueError('Không tìm thấy Scene')
        return s
    def add_character(self,pid,name,description,master_path=''):
        cid=self._next_id('characters',pid,'CHAR_',3)
        with self.transaction():
            self.db.execute('INSERT INTO characters(project_id,id,name,description,master_path) VALUES(?,?,?,?,?)',(pid,cid,name,description,master_path))
            self._bump(pid,'CHARACTER_DRAFT',cid)
        return cid
    def add_environment(self,pid,name,description,master_path=''):
        eid=self._next_id('environments',pid,'LOC_',3)
        with self.transaction():
            self.db.execute('INSERT INTO environments(project_id,id,name,description,master_path) VALUES(?,?,?,?,?)',(pid,eid,name,description,master_path))
            self._bump(pid,'ENVIRONMENT_DRAFT',eid)
        return eid
    def approve_master(self,pid,table,itemid,master_path=None):
        if table not in ('characters','environments'):raise ValueError('Sai bảng master')
        row=self.one(f'SELECT * FROM {table} WHERE project_id=? AND id=?',(pid,itemid))
        if not row:raise ValueError('Master không tồn tại')
        path=str(master_path if master_path is not None else row['master_path'])
        # Physical reference is required for identity/location lock, not only text.
        if not path or not Path(path).is_file():raise ValueError('Phải chọn ảnh Master tồn tại trước khi duyệt')
        with self.transaction():
            self.db.execute(f'UPDATE {table} SET master_path=?,status=?,revision=revision+1 WHERE project_id=? AND id=?',(path,'APPROVED',pid,itemid))
            self.db.execute('UPDATE asset_library SET approved=1 WHERE project_id=? AND '
                            'owner_type=? AND owner_id=? AND local_path=?',
                            (pid,'character' if table=='characters' else 'environment',itemid,path))
            # Board approvals downstream need re-review when a master changes.
            rows=self.scenes(pid)
            for s in rows:
                linked=(itemid in json.loads(s['character_ids']) or s['environment_id']==itemid)
                if linked:self.db.execute('UPDATE scenes SET board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',(pid,s['id']))
            self._bump(pid,'MASTER_APPROVED',f'{table}:{itemid}')
    def set_master_image(self,pid,kind,itemid,path):
        if kind not in ('characters','environments'):raise ValueError('Sai loại Master')
        if not Path(path).is_file():raise ValueError('File ảnh không tồn tại')
        row=self.one(f'SELECT * FROM {kind} WHERE project_id=? AND id=?',(pid,itemid))
        if not row:raise ValueError('Master ID không tồn tại')
        with self.transaction():
            self.db.execute(f'UPDATE {kind} SET master_path=?,status=?,revision=revision+1 WHERE project_id=? AND id=?',
                            (str(path),'DRAFT',pid,itemid))
            for scene in self.scenes(pid):
                if itemid in json.loads(scene['character_ids']) or scene['environment_id']==itemid:
                    self.db.execute('UPDATE scenes SET board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',(pid,scene['id']))
            self._bump(pid,'MASTER_IMAGE_ATTACHED',kind+':'+itemid)

    def add_scene(self,pid,episode_id,title,script,duration_sec,character_ids=None,environment_id='',dialogues=None):
        if not re_episode(episode_id):raise ValueError('Episode ID phải dạng S01E01')
        sid=self._next_id('scenes',pid,episode_id+'_SC',3)
        cids=character_ids or []
        if not title.strip() or not 1<=int(duration_sec)<=10800:raise ValueError('Scene không hợp lệ')
        self.validate_refs(pid,cids,environment_id,dialogues or [])
        with self.transaction():
            self.db.execute('INSERT INTO scenes(project_id,id,episode_id,title,script,duration_sec,character_ids,environment_id,dialogues) VALUES(?,?,?,?,?,?,?,?,?)',
                (pid,sid,episode_id,title,script,int(duration_sec),json.dumps(cids),environment_id,json.dumps(dialogues or [],ensure_ascii=False)))
            self._bump(pid,'SCENE_DRAFT',sid)
        return sid
    def validate_refs(self,pid,cids,environment_id,dialogues):
        known={x['id'] for x in self.characters(pid)}
        for cid in cids:
            if cid not in known:raise ValueError(f'Nhân vật chưa tồn tại: {cid}')
        if environment_id and environment_id not in {x['id'] for x in self.environments(pid)}:
            raise ValueError('Bối cảnh chưa tồn tại')
        for d in dialogues:
            if d.get('speaker_char_id') not in cids:
                raise ValueError('Người nói không thuộc Scene')
    def revise_scene(self,pid,sid,title,script,duration_sec):
        s=self._require_scene(pid,sid)
        if s['title']==title and s['script']==script and s['duration_sec']==int(duration_sec):return
        with self.transaction():
            self.db.execute('''UPDATE scenes SET title=?,script=?,duration_sec=?,script_rev=script_rev+1,
                board_rev=board_rev+1,video_rev=video_rev+1,a_rev=NULL,b_rev=NULL,c_rev=NULL
                WHERE project_id=? AND id=?''',(title,script,int(duration_sec),pid,sid))
            self._bump(pid,'SCENE_REVISED',sid)
    def set_storyboard(self,pid,sceneid,path):
        self._require_scene(pid,sceneid)
        file=Path(path)
        if file.suffix.lower() not in ('.png','.jpg','.jpeg','.webp','.pdf','.mp4') or not file.is_file():
            raise ValueError('Storyboard phải là ảnh/PDF/MP4 tồn tại')
        with self.transaction():
            self.db.execute('UPDATE scenes SET storyboard_path=?,board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',
                            (str(file),pid,sceneid))
            self._bump(pid,'STORYBOARD_ATTACHED',sceneid)

    def add_shot(self,pid,scene_id,prompt,duration_sec,character_ids=None,environment_id=''):
        s=self._require_scene(pid,scene_id)
        if not prompt.strip() or not 1<=int(duration_sec)<=180:raise ValueError('Prompt/thời lượng Shot không hợp lệ')
        cids=character_ids if character_ids is not None else json.loads(s['character_ids'])
        env=environment_id or s['environment_id']
        self.validate_refs(pid,cids,env,[])
        id_=self._next_id('shots',pid,scene_id+'_SH',3)
        pos=len(self.shots(pid,scene_id))+1
        with self.transaction():
            self.db.execute('INSERT INTO shots(project_id,id,scene_id,position,prompt,duration_sec,character_ids,environment_id) VALUES(?,?,?,?,?,?,?,?)',
                (pid,id_,scene_id,pos,prompt,int(duration_sec),json.dumps(cids),env))
            self.db.execute('UPDATE scenes SET board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',(pid,scene_id))
            self._bump(pid,'SHOT_DRAFT',id_)
        return id_
    def gates(self,s):
        a=s['a_rev']==s['script_rev']
        b=a and s['b_rev']==s['board_rev']
        c=b and s['c_rev']==s['video_rev'] and bool(s['scene_video']) and Path(s['scene_video']).is_file()
        return {'A':a,'B':b,'C':c}
    def approve(self,pid,scene_id,gate,note):
        s=self._require_scene(pid,scene_id)
        g=self.gates(s)
        if gate not in ('A','B','C'):raise ValueError('Gate phải là A, B, C')
        if gate=='A' and not s['script'].strip():raise ValueError('Kịch bản Scene đang trống')
        if gate=='B':
            if not g['A']:raise ValueError('Phải duyệt A trước B')
            shots=self.shots(pid,scene_id)
            if not shots:raise ValueError('Scene chưa có Shot')
            if not s['storyboard_path'] or not Path(s['storyboard_path']).is_file():raise ValueError('Cần gắn storyboard/previs thật đã xem trước khi duyệt Gate B')
            # Respect approved reference requirements.
            for cid in json.loads(s['character_ids']):
                ch=self.one('SELECT * FROM characters WHERE project_id=? AND id=?',(pid,cid))
                if not ch or ch['status']!='APPROVED' or not Path(ch['master_path']).is_file():raise ValueError(f'Character Master chưa duyệt: {cid}')
            for shot in shots:
                from .native import shot_assets
                shot_assets(self,pid,shot)
                for aid in json.loads(shot.get('reference_asset_ids') or '[]'):
                    a=self.asset(pid,aid)
                    if not a or not Path(a['local_path']).is_file():
                        raise ValueError('Ảnh reference của Shot không tồn tại: '+aid)
                    if a['owner_type'] in ('character','environment') and not a['approved']:
                        raise ValueError('Ảnh reference cần duyệt trong Gallery trước Gate B: '+aid)
                    if a['owner_type']=='storyboard' and a['owner_id']!=scene_id:
                        raise ValueError('Shot dùng storyboard từ Scene khác')
                for cid in json.loads(shot['character_ids']):
                    ch=self.one('SELECT * FROM characters WHERE project_id=? AND id=?',(pid,cid))
                    if not ch or ch['status']!='APPROVED' or not Path(ch['master_path']).is_file():
                        raise ValueError(f'Character Master của Shot chưa duyệt: {cid}')
                if shot['environment_id']:
                    enshot=self.one('SELECT * FROM environments WHERE project_id=? AND id=?',(pid,shot['environment_id']))
                    if not enshot or enshot['status']!='APPROVED' or not Path(enshot['master_path']).is_file():
                        raise ValueError(f'Environment Master của Shot chưa duyệt: {shot["environment_id"]}')
            if s['environment_id']:
                en=self.one('SELECT * FROM environments WHERE project_id=? AND id=?',(pid,s['environment_id']))
                if not en or en['status']!='APPROVED' or not Path(en['master_path']).is_file():raise ValueError('Environment Master chưa duyệt')
        if gate=='C':
            if not g['B']:raise ValueError('Phải duyệt B trước C')
            if not s['scene_video'] or not Path(s['scene_video']).is_file():raise ValueError('Chưa có MP4 Scene để xem/nghe')
        col={'A':'a_rev','B':'b_rev','C':'c_rev'}[gate]
        rev={'A':'script_rev','B':'board_rev','C':'video_rev'}[gate]
        with self.transaction():
            self.db.execute(f'UPDATE scenes SET {col}={rev} WHERE project_id=? AND id=?',(pid,scene_id))
            if gate=='B':
                from .native import shot_assets
                for shot in self.shots(pid,scene_id):
                    refs=shot_assets(self,pid,shot)
                    if refs is not None:
                        self.db.execute('UPDATE shots SET reference_asset_ids=? WHERE project_id=? AND id=?',(json.dumps([a['asset_id'] for a in refs]),pid,shot['id']))
                self.db.execute('UPDATE asset_library SET approved=1 WHERE project_id=? AND owner_type=? AND owner_id=?',
                                (pid,'storyboard',scene_id))
            self.db.execute('INSERT INTO approvals VALUES(?,?,?,?,?,?,?)',(uuid.uuid4().hex,pid,scene_id,gate,s[rev],note,utcnow()))
            self._bump(pid,'GATE_APPROVED',f'{scene_id} {gate} revision={s[rev]}: {note}')
    def set_shot_media(self,pid,shotid,path,hashval=''):
        shot=self.shot(pid,shotid)
        if not shot:raise ValueError('Shot không tồn tại')
        if not Path(path).is_file():raise ValueError('Video không tồn tại')
        with self.transaction():
            self.db.execute('UPDATE shots SET media_path=?,media_hash=?,status=?,qc_note=? WHERE project_id=? AND id=?',(str(path),hashval,'QC_PENDING','',pid,shotid))
            self.db.execute('UPDATE scenes SET video_rev=video_rev+1,c_rev=NULL WHERE project_id=? AND id=?',(pid,shot['scene_id']))
            self._bump(pid,'SHOT_VIDEO_ATTACHED',shotid)
    def mark_shot_qc(self,pid,shotid,passed,note):
        sh=self.shot(pid,shotid)
        if not sh or not sh['media_path'] or not Path(sh['media_path']).is_file():raise ValueError('Shot chưa có MP4')
        with self.transaction():
            self.db.execute('UPDATE shots SET status=?,qc_note=? WHERE project_id=? AND id=?',('QC_PASS' if passed else 'QC_FAIL',note,pid,shotid))
            self.db.execute('UPDATE scenes SET video_rev=video_rev+1,c_rev=NULL WHERE project_id=? AND id=?',(pid,sh['scene_id']))
            self._bump(pid,'SHOT_QC',shotid+' '+('PASS' if passed else 'FAIL'))
    def set_scene_video(self,pid,sid,path):
        self._require_scene(pid,sid)
        if not Path(path).is_file():raise ValueError('Scene video chưa tồn tại')
        with self.transaction():
            self.db.execute('UPDATE scenes SET scene_video=?,video_rev=video_rev+1,c_rev=NULL WHERE project_id=? AND id=?',(str(path),pid,sid))
            self._bump(pid,'SCENE_RENDERED',sid)
    def create_package(self,pid,request_id,task,base_rev,path):
        with self.transaction():
            self.db.execute('INSERT INTO package_requests VALUES(?,?,?,?,?,?,?)',(request_id,pid,task,base_rev,str(path),'EXPORTED',utcnow()))
            self._event(pid,'REQUEST_EXPORTED',request_id)
    def stage(self,pid,request_id,base_revision,data,source):
        pr=self.project(pid)
        if not pr or pr['revision']!=base_revision:raise ContractError('Dữ liệu tool đã thay đổi kể từ khi xuất request. Không được ghi đè; cần xuất lại ZIP mới.')
        if source in ('CHATGPT_WEB','GPT2API','MUSE2API'):
            req=self.one('SELECT * FROM package_requests WHERE request_id=?',(request_id,))
            if not req or req['project_id']!=pid or req['base_revision']!=base_revision or req['task_type']!=data['task_type']:
                raise ContractError('Không khớp REQUEST.ZIP do tool đã xuất')
        existing=self.one('SELECT * FROM proposals WHERE project_id=? AND request_id=?',(pid,request_id))
        if existing:raise ContractError('request_id đã được nhập trước đó. Chọn bản nháp cũ để kiểm tra/sửa Episode; không nhập lặp.')
        prop='PROP_'+uuid.uuid4().hex[:12].upper()
        with self.transaction():
            self.db.execute('INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?)',(prop,pid,request_id,base_revision,json.dumps(data,ensure_ascii=False),source,'STAGED',utcnow()))
            self._event(pid,'RESULT_STAGED',prop)
            if data.get('_episode_repair'):self._event(pid,'EPISODE_REPAIR',prop+' '+json.dumps(data['_episode_repair']))
        return prop
    def proposals(self,pid):return self.many('SELECT id,project_id,request_id,base_revision,source,status,created_at FROM proposals WHERE project_id=? ORDER BY created_at DESC',(pid,))
    def apply_proposal(self,pid,propid):
        prop=self.one('SELECT * FROM proposals WHERE id=? AND project_id=?',(propid,pid))
        if not prop or prop['status']!='STAGED':raise ContractError('Đề xuất không còn ở trạng thái STAGED')
        if self.project(pid)['revision']!=prop['base_revision']:raise ContractError('Dữ liệu đã thay đổi sau lúc import. Không ghi đè; hãy export request mới.')
        data=json.loads(prop['data']);from .contracts import validate_result
        validate_result(data)
        prod=data.get('_production_source')
        native=bool(prod and prod.get('version')=='3.0')
        copied_assets={}
        if prod:
            if data.get('task_type')!='PRODUCTION_PACKAGE':
                raise ContractError('Production files chỉ dùng với Production Package')
            from .production import _check_member, _hash_stream
            staging=Path(prod['staging_dir']).resolve()
            allowed=(self.path.parent/'packages'/'incoming'/pid).resolve()
            if allowed not in staging.parents:
                raise ContractError('Staging path không thuộc workspace hiện tại')
            from .workspace_paths import media_directory
            destroot=media_directory(self.path.parent,pid,'production')
            for a in data['assets']:
                _check_member(a['path'])
                src=(staging/a['path']).resolve()
                if staging not in src.parents or not src.is_file() or src.is_symlink():
                    raise ContractError('Ảnh staging thiếu hoặc không an toàn')
                with src.open('rb') as f:
                    n,digest=_hash_stream(f)
                if digest!=a['sha256']:
                    raise ContractError('Ảnh đã thay đổi trước khi apply: '+a['path'])
                final=destroot/(digest+src.suffix.lower())
                final.parent.mkdir(parents=True,exist_ok=True)
                if final.exists():
                    with final.open('rb') as f: _,existing_digest=_hash_stream(f)
                    if existing_digest!=digest: raise ContractError('Asset trùng tên hash nhưng khác nội dung')
                else:
                    tmp=final.with_suffix(final.suffix+'.tmp_'+uuid.uuid4().hex)
                    try:
                        shutil.copyfile(src,tmp)
                        os.replace(tmp,final)
                    finally:
                        tmp.unlink(missing_ok=True)
                copied_assets[a['asset_key']]=str(final)
        mapping={};scenemap={};shotmap={}
        with self.transaction():
            for kind,table,prefix in [('characters','characters','CHAR_'),('environments','environments','LOC_')]:
                for item in data.get(kind,[]):
                    existing_id=item.get('existing_id')
                    if existing_id:
                        row=self.one(f'SELECT * FROM {table} WHERE project_id=? AND id=?',(pid,existing_id))
                        if not row:raise ContractError(f'Không tìm thấy {existing_id}')
                        if native:
                            mapping[item['key']]=existing_id
                            continue
                        if row['status']=='APPROVED':raise ContractError(f'Không tự ghi đè master đã duyệt: {existing_id}')
                        rid=existing_id
                        self.db.execute(f'UPDATE {table} SET name=?,description=?,revision=revision+1 WHERE project_id=? AND id=?',
                            (item['name'],item.get('description',''),pid,rid))
                    else:
                        rid=self._next_id(table,pid,prefix)
                        self.db.execute(f'INSERT INTO {table}(project_id,id,name,description) VALUES(?,?,?,?)',(pid,rid,item['name'],item.get('description','')))
                    mapping[item['key']]=rid
            def mapchar(k):
                if k in mapping:return mapping[k]
                if self.one('SELECT id FROM characters WHERE project_id=? AND id=?',(pid,k)):return k
                raise ContractError(f'Không biết nhân vật {k}')
            def mapenv(k):
                if not k:return ''
                if k in mapping:return mapping[k]
                if self.one('SELECT id FROM environments WHERE project_id=? AND id=?',(pid,k)):return k
                raise ContractError(f'Không biết bối cảnh {k}')
            for item in data.get('scenes',[]):
                existing_id=item.get('existing_id')
                cids=[mapchar(c) for c in item.get('character_keys',[])]
                env=mapenv(item.get('environment_key',''))
                dialogs=[]
                for d in item.get('dialogues',[]):
                    sp=mapchar(d['speaker_key'])
                    if sp not in cids:raise ContractError('Người nói không nằm trong Scene')
                    dialogs.append({'dialogue_id':d.get('dialogue_id') if native else uuid.uuid4().hex[:12].upper(), 'speaker_char_id':sp,'text':d['text'],
                                   'language':d.get('language',''), 'subtitle_vi':d.get('subtitle_vi',''), 'subtitle_en':d.get('subtitle_en',''),
                                   'start_ms':d.get('start_ms'), 'end_ms':d.get('end_ms'), **{k:d[k] for k in ('shot_start_ms','shot_end_ms','units_per_second','delivery','pause_ms') if k in d}})
                if existing_id:
                    s=self.scene(pid,existing_id)
                    if not s:raise ContractError('Scene cần sửa không tồn tại')
                    if self.gates(s)['A']:raise ContractError('Scene đã duyệt A: cần nhánh revision riêng, không tự ghi đè')
                    sid=existing_id
                    self.db.execute('''UPDATE scenes SET title=?,script=?,duration_sec=?,character_ids=?,environment_id=?,dialogues=?,
                        script_rev=script_rev+1,board_rev=board_rev+1,video_rev=video_rev+1,a_rev=NULL,b_rev=NULL,c_rev=NULL
                        WHERE project_id=? AND id=?''',(item['title'],item.get('script',''),int(item.get('estimated_seconds',60)),json.dumps(cids),env,json.dumps(dialogs,ensure_ascii=False),pid,sid))
                else:
                    if not re_episode(item['episode_id']):raise ContractError('episode_id phải dạng S01E01')
                    sid=self._next_id('scenes',pid,item['episode_id']+'_SC')
                    self.db.execute('INSERT INTO scenes(project_id,id,episode_id,title,script,duration_sec,character_ids,environment_id,dialogues) VALUES(?,?,?,?,?,?,?,?,?)',
                        (pid,sid,item['episode_id'],item['title'],item.get('script',''),int(item.get('estimated_seconds',60)),json.dumps(cids),env,json.dumps(dialogs,ensure_ascii=False)))
                scenemap[item['key']]=sid
            asset_key_to_id={}
            if prod:
                first_master=set()
                first_storyboard=set()
                for a in data['assets']:
                    owner_type=a['owner_type']; owner_key=a['owner_key']
                    if owner_type in ('character','environment'):
                        owner_id=mapping[owner_key]
                    else:
                        owner_id=scenemap[owner_key]
                    aid='AST_'+uuid.uuid4().hex[:14].upper()
                    local=copied_assets[a['asset_key']]
                    self.db.execute('INSERT INTO asset_library VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (aid,pid,owner_type,owner_id,a['role'],local,a['sha256'],0,a['asset_key'],utcnow()))
                    asset_key_to_id[a['asset_key']]=aid
                    if owner_type in ('character','environment') and owner_id not in first_master:
                        table='characters' if owner_type=='character' else 'environments'
                        self.db.execute(f'UPDATE {table} SET master_path=?,status=? WHERE project_id=? AND id=?',
                                        (local,'DRAFT',pid,owner_id))
                        first_master.add(owner_id)
                    if owner_type=='storyboard' and owner_id not in first_storyboard:
                        self.db.execute('UPDATE scenes SET storyboard_path=?,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',
                                        (local,pid,owner_id))
                        first_storyboard.add(owner_id)
            for item in data.get('shots',[]):
                sk=item['scene_key']
                sid=scenemap.get(sk)
                if not sid and self.scene(pid,sk):sid=sk
                if not sid:raise ContractError(f'Shot trỏ Scene không tồn tại: {sk}')
                s=self.scene(pid,sid)
                cids=[mapchar(k) for k in item.get('character_keys',[])]
                if not native and not cids:cids=json.loads(s['character_ids'])
                env=mapenv(item.get('environment_key','')) or s['environment_id']
                id_=self._next_id('shots',pid,sid+'_SH')
                pos=len(self.shots(pid,sid))+1
                self.db.execute('INSERT INTO shots(project_id,id,scene_id,position,prompt,duration_sec,character_ids,environment_id) VALUES(?,?,?,?,?,?,?,?)',
                    (pid,id_,sid,pos,item['prompt'],int(item.get('estimated_seconds',10)),json.dumps(cids),env))
                shotmap[item['key']]=id_
                if prod:
                    refs=[] if native else [asset_key_to_id[k] for k in item['reference_asset_keys']]
                    direction={k:v for k,v in item.items() if k not in
                               ('key','scene_key','character_keys','environment_key','prompt','estimated_seconds','reference_asset_keys')}
                    direction['source_skill_report']='skills/skill_report.json'
                    self.db.execute('UPDATE shots SET reference_asset_ids=?,production_json=? WHERE project_id=? AND id=?',
                                    (json.dumps(refs),json.dumps(direction,ensure_ascii=False),pid,id_))
                self.db.execute('UPDATE scenes SET board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',(pid,sid))
            if native:
                from .native import add_slots
                add_slots(self,pid,data,mapping,scenemap,shotmap)
            self.db.execute('UPDATE proposals SET status=? WHERE id=?',('APPLIED',propid))
            self._bump(pid,'RESULT_APPLIED',f'{propid}; {len(data.get("scenes",[]))} scenes, {len(data.get("shots",[]))} shots')
        return {'characters':len(data.get('characters',[])),'environments':len(data.get('environments',[])),
                'scenes':len(data.get('scenes',[])),'shots':len(data.get('shots',[]))}
    def save_job(self,pid,shotid,email,kind='video',*,backend=None):
        if backend not in (None,'HUB','LEGACY'):raise ValueError('INVALID_JOB_BACKEND')
        jobid='J_'+uuid.uuid4().hex[:12].upper()
        with self.transaction():
            self.db.execute('INSERT INTO muse_jobs(id,project_id,shot_id,account_email,kind,status,created_at,updated_at,response_json) VALUES(?,?,?,?,?,?,?,?,?)',
                (jobid,pid,shotid,email,kind,'SUBMITTING',utcnow(),utcnow(),json.dumps({'backend':backend} if backend else {})))
            self._event(pid,'MUSE_SUBMITTING',jobid)
        return jobid
    def update_job(self,job_id,status,provider_jobid=None,asset_id=None,media_path=None,raw=None,error=None):
        old=self.one('SELECT * FROM muse_jobs WHERE id=?',(job_id,))
        if not old:raise ValueError('Job không tồn tại')
        from .center_engine_media import preserve_job_backend
        raw=preserve_job_backend(old,raw)
        payload=(status,provider_jobid if provider_jobid is not None else old['provider_jobid'],
                 asset_id if asset_id is not None else old['asset_id'],
                 media_path if media_path is not None else old['media_path'],
                 json.dumps(raw,ensure_ascii=False) if raw is not None else old['response_json'],
                 error if error is not None else old['error'],utcnow(),job_id)
        with self.transaction():
            self.db.execute('UPDATE muse_jobs SET status=?,provider_jobid=?,asset_id=?,media_path=?,response_json=?,error=?,updated_at=? WHERE id=?',payload)
            self._event(old['project_id'],'MUSE_JOB',job_id+' '+status)
    def active_job_for_shot(self,pid,shotid):
        return self.one("SELECT * FROM muse_jobs WHERE project_id=? AND shot_id=? AND LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed','downloaded') ORDER BY created_at DESC LIMIT 1",(pid,shotid))
    def events(self,pid,limit=100):return self.many('SELECT * FROM events WHERE project_id=? ORDER BY id DESC LIMIT ?',(pid,limit))

def re_episode(v):
    import re
    return isinstance(v,str) and bool(re.fullmatch(r'S\d{2}E\d{2}',v))
