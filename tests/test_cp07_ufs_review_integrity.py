"""Execute the actual Master review helper with real media and a fake Muse response."""
import json
from pathlib import Path
from threading import Event
import pytest
from PIL import Image
from app import cp07_ufs_auto_master as m,cp07_ufs_prop_master as p
from app.media import file_sha256
from test_cp07_ufs_prop_master import store,OWNER,PROP,candidate

class Muse:
    def __init__(self,sha,mutate=None):self.sha=sha;self.calls=[];self.mutate=mutate
    def run(self,path,prompt,kind,root):
        self.calls.append(Path(path));assert kind=='ANALYSIS'
        with Image.open(path) as im:assert im.format in ('PNG','JPEG')
        if self.mutate:self.mutate(Path(path))
        return json.dumps({'candidate_sha256':self.sha,'decision':'USE','reason':'fixture visual decision'}),{}

def setup(store,extension):
    slot=p.read_slot(store,'P',OWNER,PROP,create=True);asset=candidate(store,extension)
    store.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',('JOB_A','P',slot['slot_id'],'{}',asset['asset_id']));store.db.commit()
    root=store.path.parent/'hf16'/'P'/'ufs_master_review'/slot['slot_id']/asset['asset_id']
    return slot,asset,root

@pytest.mark.parametrize('extension',['png','jpg','webp'])
def test_actual_review_and_reuse(store,extension):
    slot,asset,root=setup(store,extension);muse=Muse(asset['sha256'])
    assert m.review_candidate(store,'P',slot,asset,muse,Event())['decision']=='USE'
    receipt=p.assert_review(store,'P',slot,asset)
    assert receipt['attachment_sha256']==file_sha256(muse.calls[0])
    if extension=='webp':assert receipt['attachment_sha256']!=asset['sha256']
    assert m.review_candidate(store,'P',slot,asset,muse,Event())['decision']=='USE'
    assert len(muse.calls)==1

def test_converted_attachment_tamper_after_receipt(store):
    slot,asset,root=setup(store,'webp');muse=Muse(asset['sha256'])
    m.review_candidate(store,'P',slot,asset,muse,Event())
    Image.new('RGB',(96,96),'blue').save(root/'candidate.png')
    with pytest.raises(ValueError,match='CONVERSION_CHANGED'):p.assert_review(store,'P',slot,asset)
    with pytest.raises(ValueError,match='CONVERSION_CHANGED'):m.review_candidate(store,'P',slot,asset,muse,Event())
    assert len(muse.calls)==1

def test_attachment_changes_during_remote_review(store):
    slot,asset,root=setup(store,'webp');muse=Muse(asset['sha256'],lambda path:Image.new('RGB',(96,96),'blue').save(path))
    with pytest.raises(ValueError,match='CONVERSION_CHANGED'):m.review_candidate(store,'P',slot,asset,muse,Event())
    assert not (root/'review.json').exists()
    assert len(muse.calls)==1

def test_missing_converted_file_does_not_resend(store):
    slot,asset,root=setup(store,'webp');muse=Muse(asset['sha256'])
    m.review_candidate(store,'P',slot,asset,muse,Event());(root/'candidate.png').unlink()
    with pytest.raises(ValueError,match='ATTACHMENT_MISSING'):m.review_candidate(store,'P',slot,asset,muse,Event())
    assert len(muse.calls)==1
