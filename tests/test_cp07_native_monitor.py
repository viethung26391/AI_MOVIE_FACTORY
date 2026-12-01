"""Native status in existing Muse TEXT monitor. No network or mutation."""
import json
import pytest
from app import cp07_native_output as n,gpt_gateway_link as link
from app.cp07_native_monitor import rows
from app.cp07_muse_monitor_rows import text_monitor_rows
from app.cp07_unified_router import digest

def fixture(home,pid='P',state='RUNNING'):
    tid='T';task='SCREENPLAY'
    ident='a'*64;prompt='local fixture HF16_NATIVE_'+ident[:32]
    sha=link.sha(prompt.encode())
    c={'protocol':n.PROTOCOL,'format':'JSON_OBJECT','filename':'screenplay_'+ident[:16]+'.json','marker':'HF16_NATIVE_'+ident[:32]}
    q={'id':digest({'version':n.VERSION,'identity':ident,'prompt_sha256':sha}), 'prompt':prompt,'prompt_sha256':sha,'account_id':None,'output_contract':c}
    claim={'identity':ident,'request':q}
    root=home/'hf16'/pid;folder=root/'native_text_v1'/tid
    link.save(folder/'request.json',dict(claim,sha256=digest(claim)))
    route={'schema':'CP07_UNIFIED_TEXT_V1','task_id':tid,'plan':{'task':task},'provider':'MUSE','state':'SEND_CLAIMED'}
    raw=b'{"ok":true}'
    status={'id':q['id'],'prompt_sha256':sha,'state':state,'account_id':'A','stage':'ARTIFACT_DOWNLOAD','response_source':'BROWSER_DOWNLOAD'}
    if state=='COMPLETED':
        route.update(state='COMPLETED',result_sha256=digest(json.loads(raw)))
        status.update(semantic_state='JSON_RECEIVED',filename=c['filename'],artifact_sha256=link.sha(raw),artifact_bytes=len(raw),output_sha256=link.sha(raw))
        link.atomic(folder/c['filename'],raw)
    link.save(root/'unified_text_v1'/(tid+'.json'),route)
    link.save(folder/'status.json',status)
    return folder,q

def test_active_account_and_stage(tmp_path):
    folder,q=fixture(tmp_path)
    fixture(tmp_path,'OTHER')
    before=(folder/'status.json').read_bytes()
    r,s=text_monitor_rows(tmp_path,'P',[{'gateway_account_id':'A','label':'Muse 4'}])
    assert len(r)==1 and r[0]['id']==q['id'] and r[0]['profile']=='Muse 4'
    assert 'ARTIFACT_DOWNLOAD' in r[0]['status'] and 'Native JSON' in r[0]['error']
    assert 'Chờ/đang xử lý theo receipt: 1' in s
    assert before==(folder/'status.json').read_bytes()
    assert 'local fixture' not in str(r)

def test_native_completed_and_hash_conflict(tmp_path):
    folder,q=fixture(tmp_path,state='COMPLETED')
    r,s=text_monitor_rows(tmp_path,'P',[])
    assert 'JSON: 1' in s
    (folder/q['output_contract']['filename']).write_bytes(b'{"ok":false}')
    r,s=text_monitor_rows(tmp_path,'P',[])
    assert 'INTEGRITY_ERROR' in r[0]['status'] and 'JSON: 0' in s and 'Lỗi: 1' in s

def test_pending_without_status(tmp_path):
    folder,q=fixture(tmp_path)
    (folder/'status.json').unlink()
    assert rows(tmp_path,'P')[0]['state']=='SUBMIT_PENDING'

def test_mismatched_identity_never_success(tmp_path):
    folder,q=fixture(tmp_path,state='COMPLETED')
    p=folder/'status.json';r=link.load(p);r['id']='b'*64;link.save(p,r)
    assert rows(tmp_path,'P')[0]['state']=='UNKNOWN'
    p=folder/'request.json';r=link.load(p);r['identity']='b'*64;link.save(p,r)
    assert not rows(tmp_path,'P')

def test_refusal_exact_router(tmp_path):
    folder,q=fixture(tmp_path)
    p=folder/'status.json';s=link.load(p);s.update(state='COMPLETED',semantic_state='REFUSED',response_source='CHAT_REFUSAL',output_sha256='a'*64);link.save(p,s)
    assert rows(tmp_path,'P')[0]['state']=='UNKNOWN'
    p=tmp_path/'hf16'/'P'/'unified_text_v1'/'T.json'
    r=link.load(p);r.update(state='REFUSED',refusal_job_id=q['id'],refusal_output_sha256='a'*64);link.save(p,r)
    assert rows(tmp_path,'P')[0]['semantic_state']=='REFUSED'


def test_conversation_claims_visible_without_content(tmp_path):
    from app.cp07_conversation_integration import VERSION
    folder,q=fixture(tmp_path)
    q['conversation_policy']={'protocol':VERSION,'facts':{'language':'Vietnamese'},'max_turns':3}
    claim=link.load(folder/'request.json');claim['request']=q
    claim['sha256']=digest({k:v for k,v in claim.items() if k!='sha256'});link.save(folder/'request.json',claim)
    ident={'prior_marker':q['output_contract']['marker'],'turn':2,'question_id':'Q1','question_sha256':'a'*64,'fields':['language'],'facts_sha256':digest({'language':'Vietnamese'})}
    turn=dict(ident,marker='HF16_NATIVE_'+digest(ident)[:32],reply_sha256='b'*64)
    s=link.load(folder/'status.json');s.update(conversation_policy_version=VERSION,conversation_turns=[turn]);link.save(folder/'status.json',s)
    r,_=text_monitor_rows(tmp_path,'P',[])
    assert '1/2 (claim)' in r[0]['status'] and 'Vietnamese' not in str(r)


def test_unknown_receive_shows_recovery_boundary_not_raw_errors(tmp_path):
    folder,q=fixture(tmp_path,state='UNKNOWN')
    p=folder/'status.json';status=link.load(p)
    status.update(stage='NATIVE_ARTIFACT_RECEIVE',send_boundary=True,safe_retry=False,
                  cleanup_pending=False,response_source=None,error='PRIVATE_ERROR',
                  native_error='PRIVATE_NATIVE_ERROR',attempt=1)
    link.save(p,status);before=p.read_bytes()
    row=rows(tmp_path,'P')[0]
    assert row['recovery_status']=='POST_SEND_UNRESOLVED_NO_RESEND'
    assert row['send_boundary'] is True and row['safe_retry'] is False
    assert row['cleanup_pending'] is False and row['response_source'] is None
    assert row['error_recorded'] and row['native_error_recorded']
    assert not row['output_hash_recorded'] and 'PRIVATE_' not in str(row)
    assert p.read_bytes()==before


def test_missing_boundary_not_assumed_pre_send(tmp_path):
    folder,q=fixture(tmp_path,state='UNKNOWN')
    row=rows(tmp_path,'P')[0]
    assert row['recovery_status']=='GET_ONLY_NO_RESEND'
    assert row['send_boundary'] is None and row['safe_retry'] is None


def test_known_missing_artifact_diagnostic_visible_without_new_request(tmp_path):
    folder,q=fixture(tmp_path,state='UNKNOWN')
    p=folder/'status.json';status=link.load(p)
    status.update(stage='NATIVE_ARTIFACT_RECEIVE',send_boundary=True,safe_retry=False,
                  cleanup_pending=False,response_source=None,error='ValueError',
                  native_error='ARTIFACT_EXPECTED_FILE_NOT_FOUND')
    link.save(p,status);before=p.read_bytes()
    row=rows(tmp_path,'P')[0]
    assert row['error_code']=='ValueError'
    assert row['native_error_code']=='ARTIFACT_EXPECTED_FILE_NOT_FOUND'
    assert row['recovery_action']=='CHECK_EXISTING_RESULT_OR_GATEWAY_RECEIVER'
    table,_=text_monitor_rows(tmp_path,'P',[])
    assert 'Không tìm thấy file kết quả' in table[0]['status']
    assert 'không gửi lại' in table[0]['status']
    assert p.read_bytes()==before


def test_preserved_response_monitor_metadata_only(tmp_path):
    folder,q=fixture(tmp_path,state='UNKNOWN')
    p=folder/'status.json';s=link.load(p)
    s.update(send_boundary=True,safe_retry=False,native_error='ARTIFACT_EXPECTED_FILE_NOT_FOUND',
             native_review_summary={'schema':'HF16_NATIVE_REVIEW_OBSERVATION_V1','reason':'EXPECTED_FILE_NOT_FOUND',
                                    'text_sha256':'a'*64,'bytes':12})
    link.save(p,s)
    row=rows(tmp_path,'P')[0]
    assert row['recovery_action']=='REVIEW_PRESERVED_RESPONSE_NO_RESEND'
    assert 'Đã bảo toàn phản hồi' in text_monitor_rows(tmp_path,'P',[])[0][0]['status']
    s['native_review_summary']['text']='PRIVATE';link.save(p,s)
    assert 'native_review_summary' not in rows(tmp_path,'P')[0]
