import threading
from types import SimpleNamespace
import pytest
from app import cp07_unattended_music as m,hf16_fix01j as j
from app.media import file_sha256
from app.cp07_unified_router import RouteError

def engine():
    return SimpleNamespace(store=None,pid='P',production_runtime=object(),stop=threading.Event(),activity=lambda *a,**kw:None)

def test_internal_preview_opt_in_default(tmp_path):
    assert j.settings(tmp_path,'P')['cp07_auto_music_preview'] is False
    j.configure(tmp_path,'P',{'cp07_auto_music_preview':True})
    assert j.settings(tmp_path,'P')['cp07_auto_music_preview'] is True
    with pytest.raises(ValueError):j.configure(tmp_path,'P',{'cp07_auto_music_preview':'true'})

@pytest.mark.parametrize('fail',[False,True])
def test_music_completion_or_note(tmp_path,monkeypatch,fail):
    src=tmp_path/'picture.mp4';src.write_bytes(b'fixture picture')
    dst=tmp_path/'mixed.mp4';dst.write_bytes(b'fixture mix')
    rec={'picture':str(src),'sha256':file_sha256(src),'subtitles':{'en':{'path':'fixture.srt'}}}
    calls=[]
    def mix(*a,**kw):
        calls.append(kw)
        if fail:raise TimeoutError()
        return {'path':str(dst),'sha256':file_sha256(dst),'picture_sha256':rec['sha256']},{'rights_scope':'INTERNAL_PREVIEW_ONLY'}
    monkeypatch.setattr(m,'mix_current',mix)
    e=engine();out=m.finish_music(e,'E',rec)
    assert len(calls)==1 and calls[0]['permission'] and calls[0]['stop'] is e.stop
    assert out['state']==('MUSIC_NOTE' if fail else 'INTERNAL_PREVIEW_READY')
    assert out['approval']=='NOT_GRANTED' and file_sha256(src)==rec['sha256']

def test_stop_before_music(tmp_path,monkeypatch):
    e=engine();e.stop.set()
    monkeypatch.setattr(m,'mix_current',lambda *a,**kw:pytest.fail('No dispatch after stop'))
    with pytest.raises(RouteError,match='SAFE_STOP'):m.finish_music(e,'E',{})
