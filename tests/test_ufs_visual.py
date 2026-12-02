import json
import subprocess
import threading
import pytest
from app import cp07_ufs_visual as v, cp07_ufs_publish as p, media

@pytest.fixture
def source(tmp_path):
    path=tmp_path/'source.mp4'
    subprocess.run([media._tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=12','-t','2','-c:v','libx264','-pix_fmt','yuv420p',str(path)],check=True)
    return {'primary':{'path':str(path),'sha256':media.file_sha256(path),'duration_ms':2000}}

class Muse:
    def __init__(self,response=None):self.response=response;self.calls=[]
    def run(self,path,prompt,mode,folder):
        self.calls.append((path,prompt,mode))
        if self.response is None:raise TimeoutError('unknown')
        return json.dumps(self.response),[]

CTX={'title':'Phim','episode':'E01','recipe_id':'GENERAL_FILM','guidance':'Choose meaningful frames.','schedule':None,'channel':''}

def test_valid_frame_selection_used_and_cached(tmp_path,source):
    report={'sha256':source['primary']['sha256'],'status':'PASS','thumbnail_ms':300,'poster_ms':1200,'reason':'Observed frame choice.'}
    m=Muse(report);root=tmp_path/'pub';got=v.choose(root,source,CTX,m)
    assert got['state']=='MUSE_FRAME_SELECTION_RECEIVED'
    assert got['thumbnail_ms']==300 and got['poster_ms']==1200
    assert v.choose(root,source,CTX,m)==got and len(m.calls)==1
    assert m.calls[0][0]==source['primary']['path'] and m.calls[0][2]=='ANALYSIS'
    copy={k:'Test caption' for k in p.COPY_FIELDS}|{'poster_hook':'Một bí mật chưa kể'}
    files=p.write_assets(root,source,CTX,copy,visual=got)
    assert len(files)==9
    assert files==p.write_assets(root,source,CTX,copy,visual=got)
    with pytest.raises(ValueError,match='CHANGED_NO_RESEND'):v.choose(root,source,dict(CTX,title='Changed'),m)
    assert len(m.calls)==1

def test_unknown_visual_keeps_explicit_fallback_and_no_resend(tmp_path,source):
    m=Muse();root=tmp_path/'pub';got=v.choose(root,source,CTX,m)
    assert got['state']=='LOCAL_FALLBACK_NOT_VISUALLY_VERIFIED' and 'TIMEOUTERROR' in got['note']
    assert v.choose(root,source,CTX,m)==got and len(m.calls)==1

def test_safe_stop_does_not_send(tmp_path,source):
    m=Muse();stop=threading.Event();stop.set()
    with pytest.raises(ValueError,match='SAFE_STOP'):v.choose(tmp_path/'pub',source,CTX,m,stop)
    assert not m.calls

@pytest.mark.parametrize('change',[{'thumbnail_ms':2000},{'poster_ms':True},{'sha256':'bad'}, {'status':'UNCERTAIN'},{'reason':''}])
def test_invalid_report(change):
    report={'sha256':'a'*64,'status':'PASS','thumbnail_ms':300,'poster_ms':1200,'reason':'Observed.'}
    with pytest.raises(ValueError,match='UFS_VISUAL_'):v.validate_report(report|change,'a'*64,2000)
