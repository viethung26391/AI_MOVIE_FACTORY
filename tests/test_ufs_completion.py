from copy import deepcopy
import subprocess
import pytest
from app import cp07_ufs_publish as p,media
from test_ufs_publication import example_copy


@pytest.fixture(scope='module')
def completed(tmp_path_factory):
    home=tmp_path_factory.mktemp('publication');root=home/'hf16'/'P'/'ufs_publication'/'S01E01'/'2'
    video=home/'film.mp4'
    subprocess.run([media._tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=12','-t','2','-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True)
    body={'project_id':'P','episode':'S01E01','revision':2,'state':'INTERNAL_PREVIEW_WITH_NOTES','primary':{'path':str(video),'sha256':media.file_sha256(video),'duration_ms':2000}}
    delivery=dict(body,sha256=p.digest(body))
    context={'title':'Film test','episode':'S01E01','schedule':None,'channel':''}
    files=p.write_assets(root,delivery,context,example_copy())
    manifest={'schema':p.VERSION,'source_delivery_sha256':delivery['sha256'],'files':files,'state':'PREMIERE_SCHEDULE_PENDING','approval':'NOT_GRANTED','uploaded':False}
    rec=dict(manifest,sha256=p.digest(manifest));p.link.save(root/'manifest.json',rec)
    return home,root,delivery,rec


def check(fixture,expected=None):
    home,root,delivery,rec=fixture
    return p.verify_completion(home,'P','S01E01',2,delivery,expected=expected)


def test_notes_and_missing_schedule_are_not_failure(completed):
    assert check(completed,completed[-1])==completed[-1]


def test_missing_manifest(completed):
    _,root,_,rec=completed;path=root/'manifest.json';path.unlink()
    try:
        with pytest.raises(ValueError,match='MANIFEST_REQUIRED'):check(completed)
    finally:p.link.save(path,rec)


@pytest.mark.parametrize('filename',['premiere_poster.png','facebook_caption.txt','youtube_thumbnail.png'])
def test_changed_or_missing_output(completed,filename):
    _,root,_,_=completed;path=root/filename;raw=path.read_bytes();path.unlink()
    try:
        with pytest.raises(ValueError,match='FILE_CHANGED'):check(completed)
        path.write_bytes(b'tampered')
        with pytest.raises(ValueError,match='FILE_CHANGED'):check(completed)
    finally:path.write_bytes(raw)


@pytest.mark.parametrize('changes,code',[({'approval':'APPROVED'},'SCOPE'),({'uploaded':True},'SCOPE'),({'state':'COMPLETE'},'STATE')])
def test_cannot_forge_publication_state(completed,changes,code):
    _,root,_,rec=completed;body={k:v for k,v in rec.items() if k!='sha256'}|changes
    p.link.save(root/'manifest.json',dict(body,sha256=p.digest(body)))
    try:
        with pytest.raises(ValueError,match=code):check(completed)
    finally:p.link.save(root/'manifest.json',rec)


def test_delivery_and_returned_receipt_binding(completed):
    home,_,delivery,rec=completed
    with pytest.raises(ValueError,match='COMPLETION_CHANGED'):check(completed,dict(rec,extra=True))
    with pytest.raises(ValueError,match='DELIVERY_REQUIRED'):p.verify_completion(home,'P','S01E01',2,dict(delivery,state='COMPLETE'))
    video=home/'film.mp4';raw=video.read_bytes();video.write_bytes(b'changed')
    try:
        with pytest.raises(ValueError,match='SOURCE_HASH'):check(completed)
    finally:video.write_bytes(raw)
