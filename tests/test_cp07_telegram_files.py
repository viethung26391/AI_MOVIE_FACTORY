import hashlib
import json
import pytest
from app.cp07_telegram_files import stage_file,receive_one
from app.cp07_telegram_local import open_queue,accept_batch

def sample(tmp_path):
    home=tmp_path/'studio';home.mkdir()
    cache=tmp_path/'cache';cache.mkdir()
    src=cache/'incoming';src.write_bytes(b'hello')
    meta={'file_id':'fid','file_unique_id':'uniq','file_size':5,'file_name':'../../evil.exe'}
    receipt={'file_id':'fid','file_unique_id':'uniq','file_path':str(src),'file_size':5}
    return home,cache,meta,receipt

def test_stage(tmp_path):
    home,cache,meta,r=sample(tmp_path)
    m=stage_file(home,123,1,7,'DOCUMENT',meta,r,cache)
    assert m['sha256']==hashlib.sha256(b'hello').hexdigest()
    p=home/'telegram'/'quarantine'/'123'/'1'
    assert (p/'payload.bin').read_bytes()==b'hello'
    assert json.loads((p/'manifest.json').read_text(encoding='utf-8'))==m
    assert m['status']=='QUARANTINED_NOT_IMPORTED'
    with pytest.raises(ValueError):stage_file(home,123,1,7,'DOCUMENT',meta,r,cache)

def test_outside_cache(tmp_path):
    home,cache,meta,r=sample(tmp_path)
    secret=home/'private';secret.write_bytes(b'hello')
    r['file_path']=str(secret)
    with pytest.raises(ValueError):stage_file(home,123,1,7,'DOCUMENT',meta,r,cache)

def test_receipt_size(tmp_path):
    home,cache,meta,r=sample(tmp_path)
    r['file_size']=6
    with pytest.raises(ValueError):stage_file(home,123,1,7,'DOCUMENT',meta,r,cache)

def test_queue(tmp_path):
    home,cache,meta,r=sample(tmp_path)
    db=open_queue(home,123)
    u={'update_id':1,'message':{'date':100,'from':{'id':7,'is_bot':False},'chat':{'id':7,'type':'private'},'document':meta}}
    accept_batch(db,[u],{7},now=100)
    class Bot:
        def call(self,method,data):
            assert method=='getFile' and data=={'file_id':'fid'}
            return r
    assert receive_one(db,Bot(),home,123,cache,{7})
    assert db.execute('SELECT state FROM inbox').fetchone()==('FILE_QUARANTINED',)
    assert not receive_one(db,Bot(),home,123,cache,{7})
    db.close()
