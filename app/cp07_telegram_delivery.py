"""Explicit script export through Local Bot API; no arbitrary path commands.
Queue immutable SQLite bytes and hash before sending; preserve UNKNOWN on lost ACK.
"""
import hashlib
import os
import re
from pathlib import Path
MAX_SCRIPT=8_000_000

def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS document_outbox(
        update_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL,
        filename TEXT NOT NULL, payload BLOB NOT NULL, sha256 TEXT NOT NULL,
        state TEXT NOT NULL, telegram_message_id INTEGER)""")
    db.commit()

def make_script(reader,pid):
    from .cp07_telegram_projects import PID
    if not PID.fullmatch(pid):raise ValueError('PROJECT_ID_INVALID')
    with reader.connection() as db:
        p=reader._project(db,pid)
        lines=['# '+p['title'],'Project: '+pid,'Revision: '+str(p['revision']),
               'Source: stored scene script; approval not verified','']
        cursor=db.execute('SELECT episode_id,id,title,duration_sec,script FROM scenes WHERE project_id=? ORDER BY episode_id,id',(pid,))
        chunks=[('\n'.join(lines)+'\n').encode('utf-8')]
        total=len(chunks[0]); count=0
        for r in cursor:
            chunk=('\n## '+r['episode_id']+' / '+r['id']+' — '+r['title']+' ('+str(r['duration_sec'])+'s)\n'+r['script']+'\n').encode('utf-8')
            total+=len(chunk);count+=1
            if total>MAX_SCRIPT or count>10000:raise ValueError('SCRIPT_EXPORT_LIMIT')
            chunks.append(chunk)
        if not count:raise ValueError('SCRIPT_EMPTY')
        return b''.join(chunks),pid+'_script_r'+str(p['revision'])+'.md'

def queue_script(db,reader,uid,chat,pid):
    payload,name=make_script(reader,pid)
    db.execute("INSERT OR IGNORE INTO document_outbox VALUES(?,?,?,?,?,'PENDING',NULL)",
               (uid,chat,name,payload,hashlib.sha256(payload).hexdigest()))

def deliver_one(db,bot,home,bot_id,allowed):
    with db:
        row=db.execute("SELECT update_id,chat_id,filename,payload,sha256 FROM document_outbox WHERE state='PENDING' ORDER BY update_id LIMIT 1").fetchone()
        if not row:return False
        uid,chat,name,raw,sha=row
        if chat not in allowed:
            db.execute("UPDATE document_outbox SET state='CANCELLED_AUTH' WHERE update_id=?",(uid,))
            return True
        if db.execute("UPDATE document_outbox SET state='SENDING' WHERE update_id=? AND state='PENDING'",(uid,)).rowcount!=1:return False
    sent=False
    try:
        if (type(bot_id) is not int or bot_id<=0 or type(uid) is not int or uid<0
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,140}\.md',name)
            or not isinstance(raw,bytes) or not 0<len(raw)<=MAX_SCRIPT
            or hashlib.sha256(raw).hexdigest()!=sha):raise ValueError('DOCUMENT_INTEGRITY')
        root=Path(home).resolve()/'telegram'/'exports'/str(bot_id)/str(uid)
        if root.resolve()!=root.absolute():raise ValueError('EXPORT_SCOPE')
        root.mkdir(parents=True,exist_ok=True)
        p=root/name
        if p.resolve()!=p.absolute():raise ValueError('EXPORT_LINK')
        if p.exists():
            if not p.is_file() or p.stat().st_size!=len(raw) or p.read_bytes()!=raw:raise ValueError('EXPORT_CHANGED')
        else:
            with p.open('xb') as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
        sent=True
        r=bot.call('sendDocument',{'chat_id':chat,'document':p.as_uri(),
                                  'caption':'Kịch bản đã lưu; chưa xác minh duyệt. SHA-256: '+sha})
        mid=r.get('message_id')
        if type(mid) is not int or mid<=0 or r.get('chat',{}).get('id')!=chat:raise ValueError('DOCUMENT_RECEIPT')
        with db:db.execute("UPDATE document_outbox SET state='SENT',telegram_message_id=? WHERE update_id=? AND state='SENDING'",(mid,uid))
        return True
    except Exception:
        with db:db.execute("UPDATE document_outbox SET state=? WHERE update_id=? AND state='SENDING'",('UNKNOWN' if sent else 'REVIEW_REQUIRED',uid))
        return False
