"""Shared read-only project queries for Telegram and future UI adapters.
Do not instantiate Store: its startup repairs and migrations write to the DB.
No raw paths, prompt, credentials, job error text or arbitrary SQL exposed.
"""
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3

PID=re.compile(r'[A-Za-z0-9_-]{1,100}\Z')
REPLY_LIMIT=3500

def clean(value,limit=180):
    return ''.join(c if c.isprintable() or c=='\n' else ' ' for c in str(value))[:limit]

def bounded(text):
    if len(text)<=REPLY_LIMIT:return text
    return text[:REPLY_LIMIT-80]+'\n[Đã rút gọn; chưa hỗ trợ gửi toàn bộ dưới dạng file.]'

class StudioReader:
    def __init__(self,home,path):
        self.home=Path(home).resolve()
        self.path=Path(path).absolute()
        self._check()
        with self.connection() as db:
            db.execute('SELECT id,title,revision FROM projects LIMIT 1').fetchall()
    def _check(self):
        if (self.path.resolve()!=self.path or self.home not in self.path.parents
            or not self.path.is_file() or self.home/'telegram' in self.path.parents):
            raise ValueError('STUDIO_DB_SCOPE')
    @contextmanager
    def connection(self):
        self._check()
        db=sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=3)
        db.row_factory=sqlite3.Row
        try:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            yield db
        finally:db.close()
    def projects(self):
        with self.connection() as db:
            rows=db.execute('SELECT id,title,episodes,target_sec,revision FROM projects ORDER BY created_at DESC,id LIMIT 21').fetchall()
            return {'projects':[dict(r) for r in rows[:20]],'truncated':len(rows)>20}
    def _project(self,db,pid):
        if not isinstance(pid,str) or not PID.fullmatch(pid):raise ValueError('PROJECT_ID_INVALID')
        row=db.execute('SELECT id,title,episodes,target_sec,revision FROM projects WHERE id=?',(pid,)).fetchone()
        if row is None:raise ValueError('PROJECT_NOT_FOUND')
        return dict(row)
    def progress(self,pid):
        with self.connection() as db:
            project=self._project(db,pid)
            def counts(table):
                # table is an internal constant, never from command input.
                rows=db.execute('SELECT status,COUNT(*) AS n FROM '+table+' WHERE project_id=? GROUP BY status ORDER BY status',(pid,)).fetchall()
                return {r['status']:r['n'] for r in rows}
            scene_count=db.execute('SELECT COUNT(*) FROM scenes WHERE project_id=?',(pid,)).fetchone()[0]
            result={'project':project,'scenes':scene_count,'shots':counts('shots'),'media_jobs':counts('muse_jobs'),
                    'source':'LOCAL_SQLITE_SNAPSHOT','live_provider_verified':False}
            return result
    def script(self,pid):
        with self.connection() as db:
            project=self._project(db,pid)
            rows=db.execute('SELECT id,episode_id,title,duration_sec,substr(script,1,3200) AS script,length(script) AS chars FROM scenes WHERE project_id=? ORDER BY episode_id,id LIMIT 21',(pid,)).fetchall()
            return {'project':project,'scenes':[dict(r) for r in rows[:20]],
                    'truncated':len(rows)>20 or any(r['chars']>3200 for r in rows),
                    'source':'STORED_SCENE_SCRIPT','approval_verified':False}

def reply_for(reader,command):
    parts=command.split()
    try:
        if parts==['/projects']:
            data=reader.projects()
            lines=['DỰ ÁN (dữ liệu Studio cục bộ)']
            for p in data['projects']:
                lines.append(clean(p['id'],100)+' | '+clean(p['title'])+' | '+str(p['episodes'])+' tập')
            if not data['projects']:lines.append('Chưa có dự án.')
            if data['truncated']:lines.append('Chỉ hiển thị 20 dự án mới nhất.')
            return bounded('\n'.join(lines))
        if len(parts)!=2 or parts[0] not in ('/progress','/script') or not PID.fullmatch(parts[1]):
            return 'Cú pháp: /projects hoặc /progress PROJECT_ID hoặc /script PROJECT_ID'
        pid=parts[1]
        if parts[0]=='/progress':
            d=reader.progress(pid)
            lines=[clean(d['project']['title']),pid,'Revision: '+str(d['project']['revision']),
                   'Scene: '+str(d['scenes']),'Shot: '+str(sum(d['shots'].values()))]
            for k,v in d['shots'].items():lines.append('Shot '+clean(k,80)+': '+str(v))
            for k,v in d['media_jobs'].items():lines.append('Media job '+clean(k,80)+': '+str(v))
            lines.append('Snapshot SQLite; không xác nhận Muse đang online hoặc Job đang chạy thực tế.')
            return bounded('\n'.join(lines))
        d=reader.script(pid)
        lines=[clean(d['project']['title']),pid,'Kịch bản Scene đã lưu — chưa xác minh duyệt.']
        for r in d['scenes']:
            lines.extend([clean(r['episode_id'],100)+' / '+clean(r['id'],100)+' — '+clean(r['title'])+' ('+str(r['duration_sec'])+'s)',clean(r['script'],3200)])
        if not d['scenes']:lines.append('Chưa có Scene đã nhập vào Studio.')
        if d['truncated']:lines.append('Đã rút gọn.')
        return bounded('\n'.join(lines))
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):
        return 'Không đọc được dữ liệu Studio hoặc Project ID không hợp lệ. Không có thao tác ghi dữ liệu.'
