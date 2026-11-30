import sqlite3
from app.cp07_telegram_delivery import queue_script,deliver_one
from app.cp07_telegram_local import open_queue,accept_batch
from app.cp07_telegram_projects import StudioReader

def test_script_delivery(tmp_path):
    path=tmp_path/'db.sqlite'
    with sqlite3.connect(path) as d:
        d.executescript("""
        CREATE TABLE projects(id TEXT,title TEXT,episodes INTEGER,target_sec INTEGER,revision INTEGER,created_at TEXT);
        INSERT INTO projects VALUES('MOV_1','Phim thử',1,30,2,'2026');
        CREATE TABLE scenes(project_id TEXT,id TEXT,episode_id TEXT,title TEXT,duration_sec INTEGER,script TEXT);
        INSERT INTO scenes VALUES('MOV_1','SC01','EP01','Cảnh 1',30,'Kịch bản thử');
        """)
    reader=StudioReader(tmp_path,path)
    db=open_queue(tmp_path,123)
    u={'update_id':1,'message':{'date':100,'from':{'id':7,'is_bot':False},'chat':{'id':7,'type':'private'},'text':'/scriptfile MOV_1'}}
    accept_batch(db,[u],{7},now=100,reader=reader)
    class Bot:
        calls=0
        def call(self,m,data):
            self.calls+=1
            assert m=='sendDocument'
            assert data['document'].startswith('file:')
            return {'message_id':5,'chat':{'id':7}}
    b=Bot()
    assert deliver_one(db,b,tmp_path,123,{7})
    assert not deliver_one(db,b,tmp_path,123,{7})
    assert b.calls==1
    assert db.execute('SELECT state FROM document_outbox').fetchone()==('SENT',)
    assert 'Kịch bản thử' in (tmp_path/'telegram/exports/123/1/MOV_1_script_r2.md').read_text(encoding='utf-8')
    db.close()

def test_ambiguous_and_revoked(tmp_path):
    import hashlib
    db=open_queue(tmp_path,123)
    raw=b'hi'
    for i in (1,2):db.execute("INSERT INTO document_outbox VALUES(?,?,?,?,?,'PENDING',NULL)",(i,7,'test.md',raw,hashlib.sha256(raw).hexdigest()))
    db.commit()
    class Bot:
        calls=0
        def call(self,*a):
            self.calls+=1
            raise TimeoutError()
    b=Bot()
    assert not deliver_one(db,b,tmp_path,123,{7})
    assert deliver_one(db,b,tmp_path,123,{8})
    assert b.calls==1
    assert db.execute('SELECT state FROM document_outbox ORDER BY update_id').fetchall()==[('UNKNOWN',),('CANCELLED_AUTH',)]
    db.close()
