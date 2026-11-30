"""Local Bot API getFile -> bounded immutable quarantine, never auto import.
Only server-returned paths inside the configured dedicated cache are read.
A failed/crashed intake requires review; no execution or archive extraction.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

MAX_BYTES=2_000_000_000
CHUNK=1024*1024
KINDS=('DOCUMENT','PHOTO','VIDEO','AUDIO','VOICE')

def canonical_path(p):
    p=Path(p).absolute()
    if p.resolve()!=p:raise ValueError('TELEGRAM_FILE_PATH_LINK')
    return p

def safe_label(s):
    return ''.join(c for c in str(s) if c.isprintable())[:180]

def stage_file(home,bot_id,uid,user,kind,meta,receipt,file_root):
    if any(type(n) is not int or n<0 for n in (bot_id,uid,user)) or kind not in KINDS:
        raise ValueError('TELEGRAM_FILE_IDENTITY')
    if not isinstance(meta,dict) or not isinstance(receipt,dict):raise ValueError('TELEGRAM_FILE_METADATA')
    fid=meta.get('file_id')
    if (not isinstance(fid,str) or not 1<=len(fid)<=1024 or receipt.get('file_id')!=fid
        or not isinstance(receipt.get('file_unique_id'),str)
        or (meta.get('file_unique_id') and receipt['file_unique_id']!=meta['file_unique_id'])):
        raise ValueError('TELEGRAM_FILE_RECEIPT_IDENTITY')
    cache=canonical_path(file_root)
    if not cache.is_dir():raise ValueError('TELEGRAM_CACHE_ROOT')
    # Relative/HTTP paths are not supported; never fetch external URLs.
    value=receipt.get('file_path')
    if not isinstance(value,str) or not Path(value).is_absolute():
        raise ValueError('TELEGRAM_LOCAL_PATH_REQUIRED')
    src=canonical_path(value)
    if cache not in src.parents or not src.is_file():
        raise ValueError('TELEGRAM_FILE_OUTSIDE_CACHE')
    before=src.stat()
    size=before.st_size
    if not 0<size<=MAX_BYTES:raise ValueError('TELEGRAM_FILE_SIZE')
    for reported in (meta.get('file_size'),receipt.get('file_size')):
        if reported is not None and (type(reported) is not int or reported!=size):
            raise ValueError('TELEGRAM_FILE_SIZE_MISMATCH')
    root=canonical_path(Path(home).resolve()/'telegram'/'quarantine'/str(bot_id))
    if root==cache or cache in root.parents or root in cache.parents:
        raise ValueError('TELEGRAM_CACHE_OVERLAP')
    root.mkdir(parents=True,exist_ok=True)
    target=root/str(uid)
    if target.exists() or target.is_symlink():raise ValueError('TELEGRAM_FILE_ALREADY_STAGED_REVIEW')
    if shutil.disk_usage(root).free < size+64*1024*1024:
        raise ValueError('TELEGRAM_DISK_SPACE')
    temp=Path(tempfile.mkdtemp(prefix='.incoming_',dir=root))
    try:
        h=hashlib.sha256();total=0
        with src.open('rb') as inp,(temp/'payload.bin').open('xb') as out:
            opened=os.fstat(inp.fileno())
            if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns)!=(before.st_dev,before.st_ino,size,before.st_mtime_ns):
                raise ValueError('TELEGRAM_FILE_CHANGED')
            while True:
                chunk=inp.read(CHUNK)
                if not chunk:break
                total+=len(chunk)
                if total>size:raise ValueError('TELEGRAM_FILE_CHANGED')
                h.update(chunk);out.write(chunk)
            after=os.fstat(inp.fileno())
            if total!=size or after.st_size!=size or after.st_mtime_ns!=before.st_mtime_ns:
                raise ValueError('TELEGRAM_FILE_CHANGED')
            out.flush();os.fsync(out.fileno())
        manifest={'schema':'CP07_TELEGRAM_QUARANTINE_V1','bot_id':bot_id,'update_id':uid,'user_id':user,
                  'kind':kind,'original_name':safe_label(meta.get('file_name','')),
                  'mime_type':safe_label(meta.get('mime_type','')),'bytes':total,'sha256':h.hexdigest(),
                  'status':'QUARANTINED_NOT_IMPORTED','payload':'payload.bin'}
        with (temp/'manifest.json').open('x',encoding='utf-8') as out:
            json.dump(manifest,out,ensure_ascii=False,sort_keys=True,indent=2);out.flush();os.fsync(out.fileno())
        if target.exists():raise ValueError('TELEGRAM_FILE_ALREADY_STAGED_REVIEW')
        os.rename(temp,target)
        return manifest
    finally:
        if temp.exists():shutil.rmtree(temp)

def receive_one(db,bot,home,bot_id,file_root,allowed):
    with db:
        row=db.execute("SELECT update_id,user_id,chat_id,kind,body FROM inbox WHERE state='REVIEW_REQUIRED' AND kind IN ('DOCUMENT','PHOTO','VIDEO','AUDIO','VOICE') ORDER BY update_id LIMIT 1").fetchone()
        if not row:return False
        uid,user,chat,kind,body=row
        if user not in allowed or user!=chat:
            db.execute("UPDATE inbox SET state='CANCELLED_AUTH' WHERE update_id=?",(uid,))
            return True
        if db.execute("UPDATE inbox SET state='FILE_CLAIMED' WHERE update_id=? AND state='REVIEW_REQUIRED'",(uid,)).rowcount!=1:return False
    try:
        meta=json.loads(body)
        if not isinstance(meta,dict) or not isinstance(meta.get('file_id'),str):raise ValueError('TELEGRAM_FILE_METADATA')
        size=meta.get('file_size')
        if size is not None and (type(size) is not int or not 0<size<=MAX_BYTES):raise ValueError('TELEGRAM_FILE_SIZE')
        receipt=bot.call('getFile',{'file_id':meta['file_id']})
        m=stage_file(home,bot_id,uid,user,kind,meta,receipt,file_root)
        reply='Đã lưu file '+str(m['bytes'])+' byte. SHA-256: '+m['sha256']+'\nChờ xác định dự án và duyệt import.'
        state='FILE_QUARANTINED'
    except Exception:
        # No raw provider error/path/token in user-facing reply.
        reply='Chưa xác minh được file. Đã đưa vào trạng thái cần kiểm tra; không tự import.'
        state='FILE_REVIEW_REQUIRED'
    with db:
        db.execute("UPDATE inbox SET state=? WHERE update_id=? AND state='FILE_CLAIMED'",(state,uid))
        db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?,'PENDING',NULL)",(uid,chat,reply))
    return True
