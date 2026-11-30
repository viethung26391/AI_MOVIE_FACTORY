"""CP07 runtime receipts must be visible in both Studio text readers."""
import pytest
from app import gpt_gateway_link as link
from app.hf16_ai_router import text_receipts,text_receipt_rows
from app.cp07_muse_monitor_rows import text_monitor_rows

def receipt(home,pid,jid,answer,*,account='A',root='runtime_studio/muse'):
    p=home/'hf16'/pid/root/(jid+'.json')
    link.save(p,{'id':jid,'provider':'MUSE','task':'SCREENPLAY','state':'COMPLETED',
        'account_id':account,'text':answer,'output_sha256':link.sha(answer.encode()),'updated_at':10})
    return p

def test_runtime_text_receipts_and_refusal(tmp_path):
    p=receipt(tmp_path,'P','a'*64,'Xin lỗi, tôi không thể giúp bạn xử lý yêu cầu này ngay được.')
    receipt(tmp_path,'P','b'*64,'{"ok":true}')
    receipt(tmp_path,'OTHER','c'*64,'{"ok":true}')
    before=p.read_bytes()
    r=text_receipt_rows(tmp_path,'P')
    assert len(r)==2 and {x['semantic_state'] for x in r}=={'REFUSED','JSON_RECEIVED'}
    rows,summary=text_monitor_rows(tmp_path,'P',[{'gateway_account_id':'A','label':'Muse 4'}])
    assert len(rows)==2 and all(x['profile']=='Muse 4' and x['kind']=='MUSE TEXT' and not x['media_path'] for x in rows)
    assert 'Từ chối: 1' in summary and 'JSON: 1' in summary and p.read_bytes()==before

def test_duplicate_mapping_and_exact_copy(tmp_path):
    p=receipt(tmp_path,'P','a'*64,'{"ok":true}')
    legacy=tmp_path/'hf16'/'P'/'muse'/p.name;legacy.parent.mkdir();legacy.write_bytes(p.read_bytes())
    rows,summary=text_monitor_rows(tmp_path,'P',[{'gateway_account_id':'A','label':'Muse 1'},{'gateway_account_id':'A','label':'Muse 2'}])
    assert len(rows)==1 and rows[0]['profile']=='Gateway ID A'
    r=link.load(legacy);r['account_id']='B';link.save(legacy,r)
    rows,summary=text_monitor_rows(tmp_path,'P',[])
    assert len(rows)==1 and rows[0]['profile']=='Chưa xác minh' and 'RECEIPT_CONFLICT' in rows[0]['status']

def test_text_monitor_uses_hash_and_no_raw_response(tmp_path):
    p=receipt(tmp_path,'P','a'*64,'{"private":"secret"}',account=None)
    r=link.load(p);r['output_sha256']='0'*64;link.save(p,r)
    rows,summary=text_monitor_rows(tmp_path,'P',[])
    assert 'INTEGRITY_ERROR' in rows[0]['status'] and 'Lỗi: 1' in summary
    assert 'secret' not in str(rows) and rows[0]['profile']=='Chưa xác minh'
