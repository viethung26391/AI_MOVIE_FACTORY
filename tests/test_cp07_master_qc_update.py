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
