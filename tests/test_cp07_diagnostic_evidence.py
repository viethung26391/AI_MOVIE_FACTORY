import json
from types import SimpleNamespace
from app import gpt_gateway_link as link
from app.cp07_diagnostic_evidence import collect
from test_cp07_native_monitor import fixture

def test_refusal_get_only_and_project_scope(tmp_path):
    folder,q=fixture(tmp_path)
    fixture(tmp_path,'OTHER')
    response="Sorry, I can't help you with this request at the moment."
    sha=link.sha(response.encode())
    status=link.load(folder/'status.json')
    status.update(state='COMPLETED',semantic_state='REFUSED',response_source='CHAT_REFUSAL',
                  output_sha256=sha,attempt=1,send_boundary=True,safe_retry=False,cleanup_pending=False)
    link.save(folder/'status.json',status)
    p=tmp_path/'hf16'/'P'/'unified_text_v1'/'T.json'
    route=link.load(p);route.update(state='REFUSED',refusal_job_id=q['id'],refusal_output_sha256=sha)
    link.save(p,route)
    r=dict(status,text=response,fingerprint=link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode()),output_contract=q['output_contract'])
    calls=[]
    class Client:
        session=SimpleNamespace(close=lambda:None)
        def _request(self,method,path,**kw):
            calls.append((method,path));return r
    before={str(p):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    entries={};missing=[]
    collect(tmp_path,'P',entries.__setitem__,missing,client_factory=lambda _:Client())
    assert not missing
    assert entries['cp07/native/T/prompt.txt']==q['prompt'].encode()
    assert entries['cp07/native/T/response.txt']==response.encode()
    assert calls==[('GET','/v1/hf16/text/jobs/'+q['id'])]
    assert entries['cp07/evidence_index.json']['jobs_submitted']==0
    assert before=={str(p):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    # Altered receipt must never be presented as verified text.
    r['text']='changed';entries={};missing=[]
    collect(tmp_path,'P',entries.__setitem__,missing,client_factory=lambda _:Client())
    assert 'cp07/native/T/response.txt' not in entries and missing

def test_completed_artifact_without_network(tmp_path):
    folder,q=fixture(tmp_path,state='COMPLETED')
    p=tmp_path/'hf16'/'P'/'unified_text_v1'/'T.result.json'
    link.save(p,{'ok':True})
    entries={};missing=[]
    def forbidden(_):raise AssertionError('No network needed')
    collect(tmp_path,'P',entries.__setitem__,missing,client_factory=forbidden)
    assert not missing
    assert entries['cp07/native/T/'+q['output_contract']['filename']]==b'{"ok":true}'
    assert entries['cp07/router/T/result.json']=={'ok':True}
    assert entries['cp07/evidence_index.json']['read_only_gateway_gets']==0
    (folder/q['output_contract']['filename']).write_bytes(b'{"ok":false}')
    entries={};missing=[]
    collect(tmp_path,'P',entries.__setitem__,missing,client_factory=forbidden)
    assert 'cp07/native/T/'+q['output_contract']['filename'] not in entries
