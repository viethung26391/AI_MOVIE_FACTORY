"""Reuse ONLY the current reviewed Master of a project owner. No synthetic attempts.
Logical request slots remain distinct so existing shot bindings never change.
"""
import json, sqlite3, tempfile, os, time
from pathlib import Path
from . import native

TYPES=('character','environment')
TERMINAL={'failed','error','cancelled','canceled','downloaded'}

def is_master(s):
    return s['owner_type'] in TYPES and s['role']=='master'

def owner(store,pid,typ,oid):
    return store.one(f'SELECT * FROM {native.KINDS[typ]} WHERE project_id=? AND id=?',(pid,oid))

def reviewed_master(store,pid,typ,oid):
    """Exact registered path + owner + approval + hash + decodable image. No name matching."""
    from .canvas_actions import image_path
    o=owner(store,pid,typ,oid)
    if not o or o['status']!='APPROVED' or not o['master_path']:return None
    records=[a for a in store.assets(pid,typ,oid) if a['approved'] and a['local_path']==o['master_path']]
    if len(records)!=1:return None
    a=records[0]
    try:
        native.verify_asset(store,pid,a,master=True)
        image_path(a['local_path']) # verify_asset above already hashes the same file
    except (ValueError,RuntimeError,OSError):return None
    return a

def active(store,pid,sid):
    return any(j['status'].lower() not in TERMINAL for j in store.many('SELECT status FROM muse_jobs WHERE project_id=? AND shot_id=?',(pid,sid)))

def independent(s):
    spec=json.loads(s['spec'])
    return not any(spec.get(k) for k in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys'))

def backup_once(store,pid):
    """Local consistent SQLite snapshot before first repair, never in a write transaction."""
    root=store.path.parent/'backups'/'before_master_reuse';root.mkdir(parents=True,exist_ok=True)
    dest=root/(pid+'.sqlite3')
    if dest.is_file():return
    if store.db.in_transaction:raise RuntimeError('Không đồng bộ Master trong transaction đang mở')
    fd,name=tempfile.mkstemp(prefix='reuse_',suffix='.sqlite3',dir=root);os.close(fd)
    try:
        b=sqlite3.connect(name)
        try:
            deadline=time.monotonic()+30
            def progress(status,remaining,total):
                if time.monotonic()>deadline:raise TimeoutError('SQLite snapshot timeout')
            store.db.backup(b,pages=128,progress=progress,sleep=.05)
        finally:b.close()
        # Publish without overwriting a snapshot made by another worker.
        try:os.link(name,dest)
        except FileExistsError:pass
    finally:Path(name).unlink(missing_ok=True)

def groups_for(store,pid,typ=None,oid=None):
    groups={}
    for s in native.rows(store,pid):
        if is_master(s) and (typ is None or s['owner_type']==typ) and (oid is None or s['owner_id']==oid):
            groups.setdefault((s['owner_type'],s['owner_id']),[]).append(s)
    return groups

def file_stamp(path):
    try:
        st=Path(path).stat()
        return (st.st_size,st.st_mtime_ns,st.st_ctime_ns,st.st_ino)
    except OSError:return None

def eligible(store,pid,t,o,slots):
    """Metadata only. No image decode or SHA-256 on the UI commit path."""
    pending=[s for s in slots if not s['selected_asset_id'] and independent(s)]
    if not pending:return None
    record=owner(store,pid,t,o)
    if not record or record['status']!='APPROVED' or not record['master_path']:return None
    assets=[a for a in store.assets(pid,t,o) if a['approved'] and a['local_path']==record['master_path']]
    if len(assets)!=1:return None
    a=assets[0]
    if any(s['selected_asset_id'] and s['selected_asset_id']!=a['asset_id'] for s in slots):return None
    if any(active(store,pid,s['slot_id']) for s in slots) or active(store,pid,o):return None
    return record,a,pending

def prepare_links(store,pid,typ=None,oid=None,previous=None,backup=True):
    """Verify and back up on a separate read connection for automatic reuse.
    previous is a per-project cache of unsuccessful/unchanged verification inputs.
    """
    prepared=[];seen={}
    for (t,o),slots in groups_for(store,pid,typ,oid).items():
        e=eligible(store,pid,t,o,slots)
        if not e:continue
        record,a,pending=e;stamp=file_stamp(a['local_path'])
        token=(record['revision'],a['asset_id'],a['sha256'],a['local_path'],stamp,tuple((s['slot_id'],s['spec'],s['selected_asset_id']) for s in slots))
        # Cache only verification failures; a prepared result may become stale before commit.
        if previous is not None and previous.get((t,o))==token:
            seen[t,o]=token;continue
        valid=reviewed_master(store,pid,t,o) if stamp else None
        if not valid or valid['asset_id']!=a['asset_id'] or file_stamp(a['local_path'])!=stamp:
            seen[t,o]=token;continue
        prepared.append((t,o,record,a,slots,stamp))
    if prepared and backup:backup_once(store,pid)
    return prepared,seen

def commit_links(store,pid,prepared):
    """One short UI-writer transaction. Recheck all DB identities and file stamp.
    Production submission independently verifies actual SHA-256 again.
    """
    if not prepared:return []
    if store.db.in_transaction:raise RuntimeError('Không đồng bộ Master trong transaction đang mở')
    if not (store.path.parent/'backups'/'before_master_reuse'/(pid+'.sqlite3')).is_file():raise RuntimeError('Thiếu bản sao lưu Master')
    linked=[]
    with store.transaction():
        store.db.execute('BEGIN IMMEDIATE')
        groups=groups_for(store,pid)
        for t,o,record,a,old_slots,stamp in prepared:
            slots=groups.get((t,o),[])
            if slots!=old_slots:continue
            e=eligible(store,pid,t,o,slots)
            if not e or e[0]!=record or e[1]!=a or file_stamp(a['local_path'])!=stamp:continue
            for s in e[2]:
                spec=json.loads(s['spec']);spec['master_reuse']={'asset_id':a['asset_id'],'sha256':a['sha256'],'source':'APPROVED_OWNER_MASTER'}
                cur=store.db.execute("UPDATE native_slots SET selected_asset_id=?,spec=? WHERE project_id=? AND slot_id=? AND selected_asset_id=''",(a['asset_id'],json.dumps(spec,ensure_ascii=False),pid,s['slot_id']))
                if cur.rowcount:
                    store._event(pid,'MASTER_REUSED',s['slot_id']+' -> '+a['asset_id']);linked.append(s['slot_id'])
    return linked

def readonly_store(path):
    # Do not call Store.__init__ on a worker: it runs migrations/recovery writes.
    from .storage import Store
    store=Store.__new__(Store);store.path=Path(path)
    store.db=sqlite3.connect(store.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
    store.db.row_factory=sqlite3.Row
    store.db.execute('PRAGMA query_only=ON')
    return store

def scan_background(path,pid,previous=None):
    store=readonly_store(path)
    try:
        store.db.execute('BEGIN')
        prepared,failed=prepare_links(store,pid,previous=previous,backup=False)
        store.db.rollback() # End read snapshot before SQLite backup.
        if prepared:backup_once(store,pid)
        return prepared,failed
    finally:store.close()

def sync(store,pid,typ=None,oid=None):
    """Explicit non-Canvas operations retain synchronous validation and approval."""
    prepared,_=prepare_links(store,pid,typ,oid)
    return commit_links(store,pid,prepared)

def master_block(store,pid,s,slots=None):
    """Read-only protection before planning/submission; approved owner never auto-regenerated."""
    if not is_master(s) or s['selected_asset_id']:return ''
    o=owner(store,pid,s['owner_type'],s['owner_id'])
    peers=[x for x in (slots if slots is not None else native.rows(store,pid)) if is_master(x) and x['owner_type']==s['owner_type'] and x['owner_id']==s['owner_id']]
    if o and o['status']=='APPROVED':return 'Master đã duyệt. Đồng bộ ảnh gốc hoặc kiểm tra SHA-256/khóa cũ; không tạo lại.'
    if any(x['selected_asset_id'] for x in peers):return 'Đã có Master khóa. Kiểm tra liên kết; không tự thay ảnh.'
    if active(store,pid,s['owner_id']) or any(active(store,pid,x['slot_id']) for x in peers if x['slot_id']!=s['slot_id']):return 'Master đang được sản xuất ở tác vụ khác; không gửi trùng.'
    if peers and peers[0]['slot_id']!=s['slot_id']:return 'Dùng chung Master đang chờ ở slot đầu tiên: '+peers[0]['slot_id']
    return ''

def inventory(store,pid,locked):
    """Metadata for GPT; no local path, no secrets. One current Master per owner."""
    by={(a['owner_type'],a['owner_id']):a for a in locked}
    result=[]
    for t,rows in [('character',store.characters(pid)),('environment',store.environments(pid))]:
        for o in rows:
            a=by.get((t,o['id']))
            result.append(dict(owner_type=t,owner_id=o['id'],name=o['name'],description=o['description'],status=o['status'],master_asset_id=a['asset_id'] if a else '',master_sha256=a['sha256'] if a else '',reuse_ready=bool(a),scope='PROJECT_ALL_SEASONS_EPISODES',version_policy='CURRENT_APPROVED_MASTER_ONLY'))
    return result


def request_master_inventory(store,pid,*,text_only=False):
    """Existing reviewed registry, either native manual ZIP or text-only AI context.

    No binary bytes or absolute paths are sent to the text compiler. The actual
    media path is resolved again by the existing native import/production gate.
    """
    inventory=[];files={}
    for typ,owners in [('character',store.characters(pid)),('environment',store.environments(pid))]:
        for o in owners:
            a=reviewed_master(store,pid,typ,o['id'])
            if not a:continue
            item={k:a[k] for k in ('asset_id','owner_type','owner_id','sha256','role')}
            if text_only:item['storage']='LOCAL_NATIVE_REGISTRY'
            else:
                p=Path(a['local_path']);rel='assets/locked/'+a['asset_id']+p.suffix.lower()
                files[rel]=p;item['path']=rel
            inventory.append(item)
    return inventory,files
