"""Pure helpers shared by the gallery and visual workspace; no Qt dependency."""
from pathlib import Path
import math
from . import native
from .media import file_sha256

MIN_ZOOM=.10
MAX_ZOOM=3.0

def zoom_target(current, factor=1):
    value=float(current)*float(factor)
    if not math.isfinite(value) or value<=0:return 1.0
    return min(MAX_ZOOM,max(MIN_ZOOM,value))

def image_path(path, expected_hash=''):
    p=Path(path or '')
    if not p.is_file() or p.suffix.lower() not in ('.png','.jpg','.jpeg','.webp'):
        raise ValueError('Ảnh không tồn tại hoặc không hỗ trợ: '+str(p))
    if expected_hash and file_sha256(p)!=expected_hash:raise ValueError('Ảnh đã thay đổi SHA-256; không duyệt')
    from PIL import Image
    with Image.open(p) as im:
        im.verify()
    return str(p)

def master_record(store,pid,kind,owner,asset_id='',path=''):
    """Resolve a selected real record (never trust stale gallery metadata)."""
    if kind not in ('characters','environments'):raise ValueError('Sai loại Master')
    typ='character' if kind=='characters' else 'environment'
    obj=store.one(f'SELECT * FROM {kind} WHERE project_id=? AND id=?',(pid,owner))
    if not obj:raise ValueError('Master không thuộc dự án hiện tại')
    rec=store.asset(pid,asset_id) if asset_id else None
    if asset_id and (not rec or rec['owner_type']!=typ or rec['owner_id']!=owner):raise ValueError('Ảnh không thuộc đúng nhân vật/bối cảnh')
    chosen=image_path(rec['local_path'] if rec else path or obj['master_path'],rec['sha256'] if rec else '')
    # A legacy path may already be registered; keep its provenance and validate hash.
    if not rec:
        rec=next((a for a in store.assets(pid,typ,owner) if Path(a['local_path'])==Path(chosen)),None)
        if rec:image_path(chosen,rec['sha256'])
    return obj,rec,chosen

def approve_master_image(store,pid,kind,owner,asset_id='',path=''):
    obj,rec,chosen=master_record(store,pid,kind,owner,asset_id,path)
    typ='character' if kind=='characters' else 'environment'
    slots=[s for s in native.rows(store,pid) if s['owner_type']==typ and s['owner_id']==owner and s['role']=='master']
    from .asset_reuse import sync,active
    locked=[s for s in slots if s['selected_asset_id']]
    if locked:
        if rec and all(s['selected_asset_id']==rec['asset_id'] for s in locked):
            for s in locked:native.resolve(store,pid,s['slot_id'])
            return 'reused' if sync(store,pid,typ,owner) else 'already'
        raise ValueError('Master V7 đã khóa; không tự thay reference. Dùng quy trình sửa kế hoạch.')
    if rec:
        candidates=[s for s in slots if store.one('SELECT 1 FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,s['slot_id'],rec['asset_id']))]
        if len(candidates)>1:raise ValueError('Có nhiều slot ứng viên; chọn đúng slot')
        if candidates:
            native.select_candidate(store,pid,candidates[0]['slot_id'],rec['asset_id']);return 'native'
    if any(active(store,pid,s['slot_id']) for s in slots):raise ValueError('Còn job Master đang chạy hoặc chưa rõ kết quả')
    if obj['status']=='APPROVED' and obj['master_path']==chosen and rec and rec['approved']:
        return 'reused' if sync(store,pid,typ,owner) else 'already'
    if not rec:
        aid=store.register_media_asset(pid,typ,owner,chosen,'selected_master')
        rec=store.asset(pid,aid)
        # Same bytes can already exist at a different registered path.
        chosen=image_path(rec['local_path'],rec['sha256'])
    store.approve_master(pid,kind,owner,chosen)
    linked=sync(store,pid,typ,owner)
    return 'reused' if linked else 'legacy_unlocked' if slots else 'legacy'
