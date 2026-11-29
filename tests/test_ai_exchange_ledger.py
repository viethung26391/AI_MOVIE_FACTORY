import json
import pytest
from app.ai_exchange_ledger import Ledger,redact

def test_redaction_and_hash_bound_receipt(tmp_path):
    l=Ledger(tmp_path,'P');r=l.begin('CLAUDE','SCREENPLAY','model',{'prompt':'hello','api_key':'SECRET','authorization':'Bearer x','media_bytes':b'abc'})
    assert r['state']=='SUBMIT_PENDING';raw=(tmp_path/'ai_exchanges'/'P'/(r['exchange_id']+'.json')).read_text()
    assert 'SECRET' not in raw and 'Bearer x' not in raw and 'YWJj' not in raw
    l.transition(r['exchange_id'],'SENT_CONFIRMED');l.transition(r['exchange_id'],'RECEIVED',response={'text':'ok','token':'bad'},usage={'input_tokens':3})
    out=l.records()[0];assert 'token' not in out['response'] and out['response_sha256']

def test_unresolved_exchange_blocks_resend(tmp_path):
    l=Ledger(tmp_path,'P');r=l.begin('GEMINI','SCRIPT','m',{'text':'x'});l.transition(r['exchange_id'],'SENT_CONFIRMED')
    with pytest.raises(ValueError,match='unresolved'):l.begin('GEMINI','SCRIPT','m',{'text':'x'})

def test_sqlite_ai_exchange_additive_schema(tmp_path):
    from app.storage import Store
    s=Store(tmp_path/'studio.db',recover_progress=False)
    try:
        row=s.ai_exchange_begin({'exchange_id':'EX_X','project_id':'P','provider':'CLAUDE','task':'SCRIPT','model':'m','request_sha256':'a'*64,'request_bytes':10})
        assert row['exchange_id']=='EX_X' and 'api_key' not in json.dumps(row)
        done=s.ai_exchange_finish('EX_X','RECEIVED','b'*64,12,{'input_tokens':3});assert done['state']=='RECEIVED' and json.loads(done['usage_json'])['input_tokens']==3
    finally:s.close()
