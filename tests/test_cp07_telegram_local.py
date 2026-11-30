import pytest
from app.cp07_telegram_local import LocalBot,open_queue,accept_batch,next_offset,send_one

def msg(i,user=7,text='/status',date=100):
    return {'update_id':i,'message':{'date':date,'from':{'id':user,'is_bot':False},
        'chat':{'id':user,'type':'private'},'text':text}}

def test_local_only():
    with pytest.raises(ValueError):
        LocalBot('https://api.telegram.org','123456:'+'x'*30)

def test_durable_authorized_only(tmp_path):
    db=open_queue(tmp_path,123)
    accept_batch(db,[msg(1),msg(2,8,'secret'),msg(3,7,'idea')],{7},now=100)
    accept_batch(db,[msg(1),msg(3)],{7},now=100)
    assert next_offset(db)==4
    assert db.execute('SELECT update_id,state FROM inbox ORDER BY update_id').fetchall()==[(1,'LOCAL_READ_ONLY'),(3,'REVIEW_REQUIRED')]
    db.close()
    db=open_queue(tmp_path,123)
    assert next_offset(db)==4
    db.close()

def test_no_auto_retry_after_unknown(tmp_path):
    db=open_queue(tmp_path,123)
    accept_batch(db,[msg(1)],{7},now=100)
    class Broken:
        calls=0
        def call(self,*a):
            self.calls+=1
            raise TimeoutError()
    bot=Broken()
    assert not send_one(db,bot)
    assert not send_one(db,bot)
    assert bot.calls==1
    assert db.execute('SELECT state FROM outbox').fetchone()==('UNKNOWN',)
    db.close()

def test_stale_and_group_rejected(tmp_path):
    db=open_queue(tmp_path,123)
    group=msg(2)
    group['message']['chat']['type']='group'
    accept_batch(db,[msg(1,date=0),group],{7},now=100000)
    assert db.execute('SELECT COUNT(*) FROM inbox').fetchone()==(0,)
    db.close()
