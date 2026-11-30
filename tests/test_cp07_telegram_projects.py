import sqlite3
import pytest
from app.cp07_telegram_projects import StudioReader,reply_for
from app.cp07_telegram_local import open_queue,accept_batch,send_one

@pytest.fixture
def reader(tmp_path):
    path=tmp_path/'studio.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE projects(id TEXT,title TEXT,episodes INTEGER,target_sec INTEGER,revision INTEGER,created_at TEXT);
        INSERT INTO projects VALUES('MOV_1','Phim thử',1,30,2,'2026-11-30');
        CREATE TABLE scenes(project_id TEXT,id TEXT,episode_id TEXT,title TEXT,duration_sec INTEGER,script TEXT);
        INSERT INTO scenes VALUES('MOV_1','SC01','EP01','Cảnh 1',30,'Kịch bản thử');
        CREATE TABLE shots(project_id TEXT,status TEXT);
        INSERT INTO shots VALUES('MOV_1','PLANNED');
        CREATE TABLE muse_jobs(project_id TEXT,status TEXT);
        INSERT INTO muse_jobs VALUES('MOV_1','UNKNOWN');
        """)
    return StudioReader(tmp_path,path)

def test_queries(reader):
    assert reader.projects()['projects'][0]['id']=='MOV_1'
    assert reader.progress('MOV_1')['shots']=={'PLANNED':1}
    assert not reader.progress('MOV_1')['live_provider_verified']
    assert 'Kịch bản thử' in reply_for(reader,'/script MOV_1')
    assert 'UNKNOWN' in reply_for(reader,'/progress MOV_1')
    assert 'không hợp lệ' in reply_for(reader,'/progress MOV_2')
    assert 'Cú pháp' in reply_for(reader,'/script ../other')

def test_readonly(reader):
    with reader.connection() as db:
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM projects")
    assert len(reader.projects()['projects'])==1

def test_telegram_dispatch(reader,tmp_path):
    db=open_queue(tmp_path,123)
    u={'update_id':1,'message':{'date':100,'from':{'id':7,'is_bot':False},'chat':{'id':7,'type':'private'},'text':'/progress MOV_1'}}
    accept_batch(db,[u],{7},now=100,reader=reader)
    assert 'Scene: 1' in db.execute('SELECT body FROM outbox').fetchone()[0]
    class Bot:
        def call(self,*args):raise AssertionError('Revoked user must not receive')
    assert send_one(db,Bot(),allowed={8})
    assert db.execute('SELECT state FROM outbox').fetchone()==('CANCELLED_AUTH',)
    db.close()
