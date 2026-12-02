import subprocess
from pathlib import Path
from PIL import Image
import pytest
from app import cp07_ufs_publish as p,media

@pytest.mark.parametrize('inputs,ep,n,expected',[
    ({},'E01',1,None),({'lich_chieu':'20:00 05/12'},'E01',1,'20:00 05/12'),
    ({'lich_chieu':'20:00 05/12'},'E02',3,None),
    ({'lich_chieu':'E01 = 20:00 05/12\nE02 = 19:00 06/12'},'E02',3,'19:00 06/12'),
    ({'lich_chieu':'E01 = 20:00 05/12'},'E02',3,None)])
def test_schedule_never_invents(inputs,ep,n,expected):
    assert p.schedule_for(inputs,ep,n)==expected

def test_ambiguous_schedule():
    with pytest.raises(ValueError,match='AMBIGUOUS'):p.schedule_for({'lich_chieu':'E01 = 20:00\nE01 = 21:00'},'E01',2)

def example_copy():
    return {k:'Nội dung thử nghiệm.' for k in p.COPY_FIELDS}|{'poster_hook':'Một bí mật chưa kể'}

@pytest.mark.parametrize('change',[{'poster_hook':'short'}, {'youtube_title':'X'*101}, {'facebook_caption':''},{'extra':'forbidden'}])
def test_invalid_copy(change):
    with pytest.raises(ValueError,match='UFS_PUBLICATION_COPY'):p.validate_copy(example_copy()|change)

def test_real_mp4_derivatives(tmp_path):
    src=tmp_path/'actual.mp4'
    subprocess.run([media._tool('ffmpeg'),'-v','error','-f','lavfi','-i','testsrc2=size=320x240:rate=12','-t','2','-c:v','libx264','-pix_fmt','yuv420p',str(src)],check=True)
    delivery={'primary':{'path':str(src),'sha256':media.file_sha256(src),'duration_ms':2000}}
    ctx={'title':'Chiếc ví kỳ diệu','episode':'E01','schedule':'20:00 05/12','channel':'Kênh thử nghiệm'}
    root=tmp_path/'publish';files=p.write_assets(root,delivery,ctx,example_copy())
    assert len(files)==9
    for name,size in p.SIZES.items():
        with Image.open(root/(name+'_thumbnail.png')) as im:assert im.size==size
    with Image.open(root/'premiere_poster.png') as im:assert im.size==(1080,1350)
    assert '20:00 05/12' in (root/'premiere_caption.txt').read_text(encoding='utf-8')
    assert '20:00 05/12' not in (root/'facebook_caption.txt').read_text(encoding='utf-8')
    assert files==p.write_assets(root,delivery,ctx,example_copy())
    (root/'premiere_poster.png').write_bytes(b'tampered')
    with pytest.raises(ValueError,match='FILE_CHANGED'):p.write_assets(root,delivery,ctx,example_copy())
    src.write_bytes(b'tampered')
    with pytest.raises(ValueError,match='SOURCE_HASH'):p.write_assets(root,delivery,ctx,example_copy())
