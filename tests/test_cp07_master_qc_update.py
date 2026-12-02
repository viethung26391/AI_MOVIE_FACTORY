from app.cp07_ufs_source_retrieval import select,complete_sections
from app.cp07_monitor_time import timing
from app.cp07_master_qc_worker import NoSend
import pytest

def test_complete_retrieval_drops_old_conflict_and_metadata():
    path='AI_MOVIE_FACTORY_SKILL_HANDOFF/02_NGUON_GOC_MAY/DirectorSKILL/blocking.md'
    doc=('Load this file when a scene requires blocking and staging of characters.\n\n'
         'Use one speaker per clip regardless of the scene and dialogue requirements.\n\n'
         'Blocking establishes visible actor positions and spatial relationships; choose eye contact and screen direction for the scene.')
    r=select({path:doc.encode()},'GENERAL_FILM',('masters',),{},budget=16000,quality=True)
    assert r['selected_sections']==1
    v=r['sections'][0]
    assert v['text'].startswith('Blocking establishes')
    assert doc[v['start_char']:v['end_char']]==v['text']

def test_monitor_no_invented_time():
    assert timing({'created_at':'2026-12-02T09:48:51+00:00','updated_at':1796204985})[0]=='02/12 16:48:51'
    assert timing({'updated_at':1796204985})[:2]==('—','—')
    assert timing({'created_at':'2026-12-02 09:48:51'})[0]=='—'

def test_main_thread_recheck_cannot_send():
    with pytest.raises(ValueError,match='NO_RESEND'):NoSend().run('candidate','prompt','ANALYSIS','folder')


def test_independent_worker_does_not_select_or_mutate_db(tmp_path,monkeypatch):
    import sqlite3,threading
    from types import SimpleNamespace
    from app import cp07_master_qc_worker as qc
    from concurrent.futures import ThreadPoolExecutor
    path=tmp_path/'studio.db'
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE fixture(x)')
    started=threading.Event();release=threading.Event();closed=[]
    def review(store,pid,slot,asset,muse,stop):
        assert store.db.execute('PRAGMA query_only').fetchone()[0]==1
        with pytest.raises(sqlite3.OperationalError):store.db.execute('INSERT INTO fixture VALUES(1)')
        started.set();assert release.wait(5)
        return {'decision':'USE'}
    monkeypatch.setattr(qc,'review_candidate',review)
    cl=SimpleNamespace(session=SimpleNamespace(close=lambda:closed.append(True)))
    with ThreadPoolExecutor(max_workers=1) as ex:
        future=ex.submit(qc.review_batch,path,'P',{'slot_id':'S'},[{'asset_id':'A'}],cl,threading.Event())
        try:
            assert started.wait(5) and not future.done()
            with sqlite3.connect(path) as db:assert db.execute('SELECT COUNT(*) FROM fixture').fetchone()[0]==0
        finally:release.set()
        assert future.result()==('USE','A')
    assert closed==[True]

def test_media_timing_bound_to_remote_id():
    import json
    from app.cp07_monitor_time import media_evidence,duration
    raw={'id':'task_x','media_recovery':{'protocol':'HF16_MEDIA_RECOVERY_V1','history':[
        {'stage':'SESSION_RENEW','at':1796204931,'account_id':'a'},
        {'stage':'MEDIA_RECEIVED','at':1796204985,'account_id':'b'}]}}
    row={'provider_jobid':'task_x','response_json':json.dumps({'gateway_raw':raw})}
    out=media_evidence(row)
    assert out['account_id']=='b' and duration(out)=='00:00:54'
    assert 'started_at' not in media_evidence(dict(row,provider_jobid='task_y'))
