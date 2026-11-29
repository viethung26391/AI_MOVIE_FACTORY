"""Optional internal-preview music continuation; never promote to release."""
from .cp07_studio_remaining import mix_current
from .media import file_sha256
from .cp07_unified_router import RouteError

def finish_music(engine,ep,rec):
    if engine.stop.is_set():raise RouteError('SAFE_STOP')
    try:
        mix,entry=mix_current(engine.store,engine.pid,ep,engine.production_runtime,rec,
             lambda x:engine.activity('MUSE_EDIT',ep,detail=x),permission=True,stop=engine.stop)
        if (mix.get('picture_sha256')!=rec['sha256'] or file_sha256(mix['path'])!=mix['sha256'] or
            entry.get('rights_scope')!='INTERNAL_PREVIEW_ONLY'):
            raise RouteError('CP07_MIX_IDENTITY')
        if engine.stop.is_set():raise RouteError('SAFE_STOP')
        return {'state':'INTERNAL_PREVIEW_READY','path':mix['path'],'sha256':mix['sha256'],
                'picture_sha256':rec['sha256'],'rights':'INTERNAL_PREVIEW_ONLY','approval':'NOT_GRANTED',
                'subtitles':rec.get('subtitles',{})}
    except Exception as exc:
        if engine.stop.is_set() or file_sha256(rec['picture'])!=rec['sha256']:raise
        # Existing music receipts own any uncertain calls. Never make a new
        # logical request or replace the picture to recover from an error.
        return {'state':'MUSIC_NOTE','picture_sha256':rec['sha256'],'error_type':type(exc).__name__,
                'approval':'NOT_GRANTED'}
