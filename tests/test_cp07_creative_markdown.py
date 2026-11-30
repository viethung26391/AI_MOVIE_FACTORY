import base64,json
from types import SimpleNamespace
import pytest
from app import cp07_creative_markdown as m,gpt_gateway_link as link
from app.cp07_unified_router import RouteError,digest

def fixture(raw=b'\xef\xbb\xbf# A fictional screenplay\r\n\r\nScene 1: A bird lands.\r\n'):
    c={'protocol':m.PROTOCOL,'format':'MARKDOWN','filename':'draft.md','marker':'HF16_NATIVE_'+'a'*32}
    prompt='A document reference '+c['marker']
    q={'id':'b'*64,'prompt':prompt,'prompt_sha256':link.sha(prompt.encode()),'account_id':None,'output_contract':c}
    t=raw.decode('utf-8-sig')
    r={'id':q['id'],'prompt_sha256':q['prompt_sha256'],
       'fingerprint':link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode()),
       'state':'COMPLETED','cleanup_pending':False,'output_contract':c,'text':t,'output_sha256':link.sha(t.encode()),
       'response_source':'BROWSER_DOWNLOAD','native_artifact':dict(protocol=m.PROTOCOL,format='MARKDOWN',filename='draft.md',
          bytes=len(raw),sha256=link.sha(raw),content_b64=base64.b64encode(raw).decode())}
    return q,r,raw

def test_exact_bytes_and_context(tmp_path):
    q,r,raw=fixture()
    ctx=m.save_draft(tmp_path,q,r)
    manifest=ctx['source_manifest']
    assert (tmp_path/'draft.md').read_bytes()==raw
    assert manifest['sha256']==digest({k:v for k,v in manifest.items() if k!='sha256'})
    assert manifest['status']=='DRAFT_RECEIVED_NOT_APPROVED'
    assert ctx['creative_draft_markdown']==r['text']
    assert ctx['treatment']=='REFERENCE_DATA_ONLY'
    assert m.save_draft(tmp_path,q,r)==ctx

def test_no_overwrite(tmp_path):
    q,r,raw=fixture();m.save_draft(tmp_path,q,r)
    (tmp_path/'draft.md').write_bytes(b'edited')
    with pytest.raises(RouteError,match='LOCAL_FILE_CHANGED'):m.save_draft(tmp_path,q,r)
    assert (tmp_path/'draft.md').read_bytes()==b'edited'

@pytest.mark.parametrize('field,value,error',[('state','UNKNOWN','NOT_COMPLETE'),('cleanup_pending',True,'NOT_COMPLETE'),
    ('response_source','CHAT_REFUSAL','REFUSED'),('response_source','CLIPBOARD','SOURCE'),('text','changed','CONFLICT'),
    ('fingerprint','0'*64,'IDENTITY')])
def test_invalid_receipt(field,value,error):
    q,r,_=fixture();r[field]=value
    with pytest.raises(RouteError,match=error):m.verify_markdown(q,r)

@pytest.mark.parametrize('raw',[b' ',b'<html>not a draft</html>',b'I cannot assist with this request',b'a\x00b'])
def test_invalid_content(raw):
    q,r,_=fixture(raw)
    with pytest.raises(RouteError,match='CONTENT_INVALID'):m.verify_markdown(q,r)

def test_tampered_raw():
    q,r,_=fixture();r['native_artifact']['sha256']='0'*64
    with pytest.raises(RouteError,match='HASH'):m.verify_markdown(q,r)

def test_probe_get_only(tmp_path,monkeypatch):
    q,r,raw=fixture(b'# Native artifact check\n\nA rose blooms.\n')
    assert len(raw)==40
    monkeypatch.setattr(m,'PROBE_ID',q['id']);monkeypatch.setattr(m,'PROBE_SHA',link.sha(raw))
    folder=tmp_path/'gateway'/'A2B_NATIVE_STAGE_HF02'/'live_evidence'
    link.save(folder/'MARKDOWN.request.json',q);link.atomic(folder/'draft.md',raw)
    calls=[]
    def get(method,path,**kw):
        calls.append((method,path));assert method=='GET';return r
    assert m.verify_probe(tmp_path,SimpleNamespace(_request=get))['artifact_sha256']==link.sha(raw)
    assert calls==[('GET','/v1/hf16/text/jobs/'+q['id'])]
