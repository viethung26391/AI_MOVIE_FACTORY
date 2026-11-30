"""Local Bot API transport and durable authorized inbox.

Opt-in standalone service foundation; no cloud fallback, no shell, no AI
dispatch, and no production mutation. Secrets are supplied via environment.
"""
import argparse
import json
import os
import re
import sqlite3
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

MAX_TEXT=16384
MAX_RESPONSE=8_000_000

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

class LocalBot:
    def __init__(self,base,token):
        u=urlsplit(base)
        if (u.scheme!='http' or u.hostname not in ('127.0.0.1','::1','localhost')
            or u.username or u.password or u.query or u.fragment or u.path not in ('','/')
            or not u.port):
            raise ValueError('TELEGRAM_LOCAL_LOOPBACK_REQUIRED')
        if not re.fullmatch(r'[0-9]{5,20}:[A-Za-z0-9_-]{20,100}',token):
            raise ValueError('TELEGRAM_TOKEN_FORMAT')
        self._url=base.rstrip('/')+'/bot'+token+'/'
        self._opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def call(self,method,data):
        if method not in ('getMe','getUpdates','sendMessage','getFile','sendDocument'):
            raise ValueError('TELEGRAM_METHOD_NOT_ALLOWED')
        req=urllib.request.Request(self._url+method,
            data=json.dumps(data,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'},method='POST')
        try:
            with self._opener.open(req,timeout=1800 if method=='sendDocument' else 35) as r:
                raw=r.read(MAX_RESPONSE+1)
            if len(raw)>MAX_RESPONSE:
                raise ValueError('oversize')
            obj=json.loads(raw)
            if obj.get('ok') is not True:
                raise ValueError('api error')
            return obj['result']
        except Exception:
            # Do not print the URL, token, response body or exception chain.
            raise RuntimeError('TELEGRAM_LOCAL_API_REQUEST_FAILED') from None

def open_queue(home,bot_id):
    if type(bot_id) is not int or bot_id<=0:
        raise ValueError('TELEGRAM_BOT_ID')
    root=Path(home).resolve()/'telegram'
    if root.resolve()!=root.absolute():
        raise ValueError('TELEGRAM_QUEUE_SCOPE')
    root.mkdir(parents=True,exist_ok=True)
    path=root/('bot_'+str(bot_id)+'.sqlite3')
    if path.is_symlink():
        raise ValueError('TELEGRAM_QUEUE_LINK')
    db=sqlite3.connect(path,timeout=10)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=FULL')
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cursor_state (id INTEGER PRIMARY KEY CHECK(id=1), next_offset INTEGER NOT NULL);
    INSERT OR IGNORE INTO cursor_state VALUES(1,0);
    CREATE TABLE IF NOT EXISTS inbox (
      update_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
      kind TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL, received INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS outbox (
      update_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, body TEXT NOT NULL,
      state TEXT NOT NULL, telegram_message_id INTEGER);
    """)
    from .cp07_telegram_delivery import install
    install(db)
    return db

def next_offset(db):
    return db.execute('SELECT next_offset FROM cursor_state WHERE id=1').fetchone()[0]

def accept_batch(db,updates,allowed,now=None,*,reader=None):
    """Atomic cursor and queue; unauthorized content is never persisted."""
    if not allowed or any(type(x) is not int or x<=0 for x in allowed):
        raise ValueError('TELEGRAM_ALLOWLIST_REQUIRED')
    if not isinstance(updates,list) or len(updates)>100:
        raise ValueError('TELEGRAM_BATCH')
    now=int(time.time()) if now is None else now
    for u in updates:
        if not isinstance(u,dict) or type(u.get('update_id')) is not int or u['update_id']<0:
            raise ValueError('TELEGRAM_UPDATE_ID')
    with db:
        offset=next_offset(db)
        for u in sorted(updates,key=lambda x:x['update_id']):
            uid=u['update_id']
            if uid<offset:
                continue
            m=u.get('message')
            if isinstance(m,dict):
                sender=m.get('from') or {}; chat=m.get('chat') or {}
                user_id=sender.get('id'); chat_id=chat.get('id')
                if (type(user_id) is int and type(chat_id) is int
                    and user_id==chat_id and user_id in allowed and chat.get('type')=='private'
                    and sender.get('is_bot') is False and type(m.get('date')) is int
                    and 0<=now-m['date']<=86400):
                    text=m.get('text')
                    kind='TEXT'; body=text if isinstance(text,str) else ''
                    if not body:
                        # File metadata only; no path trust, download, or import yet.
                        for k in ('document','photo','video','audio','voice'):
                            value=m.get(k)
                            if isinstance(value,list) and value:value=value[-1]
                            if isinstance(value,dict) and isinstance(value.get('file_id'),str):
                                kind=k.upper();body=json.dumps({n:value[n] for n in ('file_id','file_unique_id','file_size','file_name','mime_type') if n in value},ensure_ascii=False)
                                break
                    if body and len(body.encode())<=MAX_TEXT:
                        command=body.strip() if kind=='TEXT' else ''
                        state='REVIEW_REQUIRED'
                        if command in ('/start','/help','/status'):
                            state='LOCAL_READ_ONLY'
                            reply=('AI MOVIE FACTORY — Local Bot API đã nhận lệnh. '
                                   'Nền tảng inbox đang hoạt động; chưa điều khiển sản xuất.'
                                   if command=='/status' else
                                   'Lệnh cơ bản: /status, /help. Khi đã nối DB: /projects, /progress ID, /script ID, /scriptfile ID. Ý tưởng và file lưu chờ xem xét; chưa tự sản xuất.')
                            db.execute('INSERT OR IGNORE INTO outbox VALUES(?,?,?,\'PENDING\',NULL)',(uid,chat_id,reply))
                        elif reader is not None and kind=='TEXT' and command.split(maxsplit=1)[0:1] in (['/projects'],['/progress'],['/script']):
                            from .cp07_telegram_projects import reply_for
                            reply=reply_for(reader,command)
                            state='LOCAL_READ_ONLY'
                            db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?,'PENDING',NULL)",(uid,chat_id,reply))
                        elif reader is not None and kind=='TEXT' and command.split(maxsplit=1)[0:1]==['/scriptfile']:
                            from .cp07_telegram_delivery import queue_script
                            parts=command.split()
                            state='LOCAL_READ_ONLY'
                            try:
                                if len(parts)!=2:raise ValueError('SYNTAX')
                                queue_script(db,reader,uid,chat_id,parts[1])
                            except (ValueError, OSError, sqlite3.Error):
                                db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?,'PENDING',NULL)",(uid,chat_id,'Không tạo được file. Cú pháp: /scriptfile PROJECT_ID; cần có Scene đã lưu.'))
                        db.execute('INSERT OR IGNORE INTO inbox VALUES(?,?,?,?,?,?,?)',(uid,chat_id,user_id,kind,body,state,now))
            offset=max(offset,uid+1)
        db.execute('UPDATE cursor_state SET next_offset=? WHERE id=1',(offset,))
    return offset

def send_one(db,bot,*,allowed=None):
    """Claim before send; a lost acknowledgment is UNKNOWN, never auto-resend."""
    with db:
        row=db.execute("SELECT update_id,chat_id,body FROM outbox WHERE state='PENDING' ORDER BY update_id LIMIT 1").fetchone()
        if not row:return False
        uid,chat,body=row
        if allowed is not None and chat not in allowed:
            db.execute("UPDATE outbox SET state='CANCELLED_AUTH' WHERE update_id=? AND state='PENDING'",(uid,))
            return True
        claimed=db.execute("UPDATE outbox SET state='SENDING' WHERE update_id=? AND state='PENDING'",(uid,)).rowcount
    if claimed!=1:return False
    try:
        result=bot.call('sendMessage',{'chat_id':chat,'text':body})
        mid=result.get('message_id')
        if type(mid) is not int or mid<=0:raise ValueError('bad receipt')
    except Exception:
        with db:db.execute("UPDATE outbox SET state='UNKNOWN' WHERE update_id=? AND state='SENDING'",(uid,))
        return False
    with db:db.execute("UPDATE outbox SET state='SENT',telegram_message_id=? WHERE update_id=? AND state='SENDING'",(mid,uid))
    return True

def run(home,base,token,allowed,once=False,*,reader=None,file_root=None):
    from filelock import FileLock
    bot=LocalBot(base,token)
    me=bot.call('getMe',{})
    if me.get('is_bot') is not True or type(me.get('id')) is not int:
        raise RuntimeError('TELEGRAM_BOT_IDENTITY')
    root=Path(home).resolve()/'telegram'
    root.mkdir(parents=True,exist_ok=True)
    if root.resolve()!=root.absolute():raise ValueError('TELEGRAM_QUEUE_SCOPE')
    with FileLock(str(root/('bot_'+str(me['id'])+'.lock')),timeout=0):
        db=open_queue(home,me['id'])
        try:
            with db:
                db.execute("UPDATE outbox SET state='UNKNOWN' WHERE state='SENDING'")
                db.execute("UPDATE inbox SET state='FILE_REVIEW_REQUIRED' WHERE state='FILE_CLAIMED'")
                db.execute("UPDATE document_outbox SET state='UNKNOWN' WHERE state='SENDING'")
            while True:
                updates=bot.call('getUpdates',{'offset':next_offset(db),'timeout':0 if once else 25,'limit':100,'allowed_updates':['message']})
                accept_batch(db,updates,allowed,reader=reader)
                if file_root is not None:
                    from .cp07_telegram_files import receive_one
                    receive_one(db,bot,home,me['id'],file_root,allowed)
                while send_one(db,bot,allowed=allowed):pass
                from .cp07_telegram_delivery import deliver_one
                deliver_one(db,bot,home,me['id'],allowed)
                if once:return
        finally:db.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',required=True)
    p.add_argument('--once',action='store_true')
    p.add_argument('--studio-db',help='Explicit existing Studio SQLite file under --home; read only')
    p.add_argument('--local-file-root',help='Explicit existing Bot API cache root; enables quarantine intake')
    a=p.parse_args()
    allowed={int(x.strip()) for x in os.environ['HUNGPV_TELEGRAM_ALLOWED_USER_IDS'].split(',') if x.strip()}
    if not allowed or any(x<=0 for x in allowed):
        raise ValueError('TELEGRAM_ALLOWLIST_REQUIRED')
    reader=None
    if a.studio_db:
        from .cp07_telegram_projects import StudioReader
        reader=StudioReader(a.home,a.studio_db)
    run(a.home,os.environ.get('HUNGPV_TELEGRAM_LOCAL_URL','http://127.0.0.1:8081'),os.environ['HUNGPV_TELEGRAM_BOT_TOKEN'],allowed,a.once,reader=reader,file_root=a.local_file_root)

if __name__=='__main__':
    main()
