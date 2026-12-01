import base64,json
import pytest
from app import cp07_native_output as n,gpt_gateway_link as link
from app.cp07_unified_router import UnifiedTextRouter,RouteError
from app.hf16_ai_router import MuseRefused

@pytest.fixture(autouse=True)
def prompt(monkeypatch):
    monkeypatch.setattr(n,'build',lambda task,ctx,instruction:('Original schema '+instruction,{}))

class Client:
    def __init__(self,raw=b'{"ok":true}',state='COMPLETED',source='BROWSER_DOWNLOAD'):
        self.calls=[];self.req=None;self.raw=raw;self.state=state;self.source=source
    def _request(self,method,path,**kw):
        self.calls.append((method,path))
        if path.endswith('capabilities'):return {'protocol':'HF16_TEXT_V1','native_artifact_protocol':n.PROTOCOL,'native_artifact_formats':['JSON_OBJECT'],'max_prompt_bytes':512000,'native_artifact_max_bytes':1500000}
        if method=='POST':self.req=kw['json'];return {}
        r=self.req;t=self.raw.decode('utf-8-sig')
        response={'id':r['id'],'prompt_sha256':r['prompt_sha256'],'fingerprint':link.sha(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()),
            'output_contract':r['output_contract'],'state':self.state,'text':t,'output_sha256':link.sha(t.encode()),'response_source':self.source}
        if self.source!='CHAT_REFUSAL':
            a={k:r['output_contract'][k] for k in ('protocol','format','filename')}
            response['native_artifact']=dict(a,bytes=len(self.raw),sha256=link.sha(self.raw),content_b64=base64.b64encode(self.raw).decode())
        return response

def test_native_router_and_a1(tmp_path):
    c=Client(b'\xef\xbb\xbf{"ok": true}\n');a=n.NativeMuseJSON(c,tmp_path,'P')
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':a.endpoint('M1','muse-spark',lambda:True)})
    assert r.run('T','RESEARCH_PLAN',{},'schema',mode='MUSE ONLY')=={'ok':True}
    assert r.run('T','RESEARCH_PLAN',{},'schema',mode='MUSE ONLY')=={'ok':True}
    assert sum(m=='POST' for m,p in c.calls)==1
    folder=a.root/'T';s=link.load(folder/'status.json')
    assert (folder/s['filename']).read_bytes()==c.raw
    assert (r.root.parent/'output_artifacts_v1'/'T'/'manifest.json').is_file()

def test_get_only_resume(tmp_path):
    c=Client();a=n.NativeMuseJSON(c,tmp_path,'P')
    assert a.run('T','SCREENPLAY',{},'schema')=={'ok':True}
    assert a.run('T','SCREENPLAY',{},'schema')=={'ok':True}
    assert sum(m=='POST' for m,p in c.calls)==1
    with pytest.raises(RouteError,match='CLAIM_CHANGED'):a.run('T','SCREENPLAY',{'new':1},'schema')

def test_unknown_no_resend(tmp_path):
    c=Client(state='UNKNOWN');a=n.NativeMuseJSON(c,tmp_path,'P')
    for _ in range(2):
        with pytest.raises(RouteError,match='NO_RESEND'):a.run('T','SCREENPLAY',{},'schema')
    assert sum(m=='POST' for m,p in c.calls)==1

def test_refusal(tmp_path):
    c=Client(b"I can't help with this request",source='CHAT_REFUSAL');a=n.NativeMuseJSON(c,tmp_path,'P')
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':a.endpoint('M1','muse-spark',lambda:True)})
    with pytest.raises(MuseRefused):r.run('T','SCREENPLAY',{},'schema',mode='MUSE ONLY')
    assert link.load(r.root/'T.json')['state']=='REFUSED'
    assert not (r.root.parent/'output_artifacts_v1'/'T').exists()

@pytest.mark.parametrize('raw',[b'{"x":1,"x":2}',b'[]',b'{"x":NaN}'])
def test_invalid_json(raw):
    with pytest.raises(ValueError):n.strict_object(raw)

def test_receipt_tampered(tmp_path):
    c=Client();_,req=n.make_request('P','T','SCREENPLAY',{},'schema');c.req=req
    r=c._request('GET','result');r['native_artifact']['sha256']='0'*64
    with pytest.raises(RouteError,match='HASH'):n.verify_result(req,r)

def test_media_not_native_text():
    assert n.output_format('VIDEO_GENERATION')=='MUSE_MEDIA'
    with pytest.raises(RouteError,match='TEXT_ONLY'):n.make_request('P','T','VIDEO_GENERATION',{},'video')

def test_inline_json_source(tmp_path):
    c=Client(source='CHAT_JSON');a=n.NativeMuseJSON(c,tmp_path,'P')
    assert a.run('T','SCENE_CONSULTATION',{},'schema')=={'ok':True}
    assert link.load(a.root/'T'/'status.json')['response_source']=='CHAT_JSON'
    assert sum(m=='POST' for m,p in c.calls)==1
    c.raw=b'{"kind":"CLARIFICATION"}'
    with pytest.raises(RouteError,match='INLINE_NOT_RESULT'):
        n.verify_result(c.req,c._request('GET','result'))


class InlineCapableClient(Client):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.inline=True

    def _request(self,method,path,**kw):
        out=super()._request(method,path,**kw)
        if path.endswith('capabilities'):
            out['inline_json_receipt_v1']=self.inline
        return out


def test_inline_capability_prefers_direct_json_and_preserves_existing_claim(tmp_path):
    c=InlineCapableClient(source='CHAT_JSON')
    a=n.NativeMuseJSON(c,tmp_path,'P')
    assert a.run('T','SCENE_CONSULTATION',{},'schema')=={'ok':True}
    prompt=c.req['prompt']
    assert 'OUTPUT DELIVERY: Return exactly one complete JSON object directly in chat' in prompt
    assert 'If direct JSON delivery is unavailable, attach the actual downloadable JSON file' in prompt
    assert c.req['output_contract']['marker'] in prompt
    assert link.sha(prompt.encode())==c.req['prompt_sha256']
    claim=(a.root/'T'/'request.json').read_bytes()
    c.inline=False
    assert a.recover('T','SCENE_CONSULTATION',{},'schema')=={'ok':True}
    assert (a.root/'T'/'request.json').read_bytes()==claim
    assert sum(m=='POST' for m,p in c.calls)==1


def test_nonadvertised_inline_keeps_attachment_contract(tmp_path):
    c=InlineCapableClient()
    c.inline=False
    a=n.NativeMuseJSON(c,tmp_path,'P')
    assert a.run('T','SCENE_CONSULTATION',{},'schema')=={'ok':True}
    assert 'OUTPUT DELIVERY: Attach the actual downloadable JSON file' in c.req['prompt']
    assert 'If direct JSON delivery is unavailable' not in c.req['prompt']
    assert sum(m=='POST' for m,p in c.calls)==1


class PreservedReviewClient(Client):
    def _request(self,method,path,**kw):
        out=super()._request(method,path,**kw)
        if method!='GET' or path.endswith('capabilities'):return out
        for k in ('text','output_sha256','response_source','native_artifact'):out.pop(k,None)
        out.update(state='UNKNOWN',send_boundary=True,safe_retry=False,cleanup_pending=False,
                   attempt=1,native_error='ARTIFACT_EXPECTED_FILE_NOT_FOUND')
        text='PRIVATE_OBSERVED_RESPONSE'
        out['native_review']={'schema':'HF16_NATIVE_REVIEW_OBSERVATION_V1','reason':'EXPECTED_FILE_NOT_FOUND',
            'text':text,'text_sha256':link.sha(text.encode()),'bytes':len(text.encode()),
            **{k:out[k] for k in ('id','fingerprint','prompt_sha256','attempt','output_contract')}}
        return out


def test_preserved_review_is_not_result_and_only_summary_is_saved(tmp_path):
    c=PreservedReviewClient();a=n.NativeMuseJSON(c,tmp_path,'P')
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':a.endpoint('M1','muse-spark',lambda:True)})
    for _ in range(2):
        with pytest.raises(RouteError,match='NO_RESEND'):
            r.run('T','SCENE_CONSULTATION',{},'schema',mode='MUSE ONLY')
    assert sum(m=='POST' for m,p in c.calls)==1
    s=link.load(a.root/'T'/'status.json')
    assert s['native_review_summary']['reason']=='EXPECTED_FILE_NOT_FOUND'
    assert 'PRIVATE_OBSERVED_RESPONSE' not in str(s)
    assert link.load(r.root/'T.json')['state']=='UNKNOWN'
    assert not (r.root/'T.result.json').exists()


def test_preserved_review_rejects_tampered_hash_and_binding():
    c=PreservedReviewClient();_,c.req=n.make_request('P','T','SCENE_CONSULTATION',{},'schema')
    r=c._request('GET','fixture')
    assert n.native_review_summary(c.req,r)['bytes']>0
    r['native_review']['text']='changed'
    with pytest.raises(RouteError,match='OBSERVATION_HASH'):n.native_review_summary(c.req,r)
    r=c._request('GET','fixture');r['native_review']['attempt']=2
    with pytest.raises(RouteError,match='OBSERVATION_INVALID'):n.native_review_summary(c.req,r)
