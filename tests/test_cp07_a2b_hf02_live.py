"""Read-only old-job reconciliation and durable independent native probes."""
import base64,json
from types import SimpleNamespace
import pytest
from app import cp07_a2b_hf02_live as hf,cp07_a2b_probe as probe,gpt_gateway_link as link

native=SimpleNamespace(VERSION='HF16_NATIVE_ARTIFACT_V1',FORMATS={'JSON_OBJECT':'.json','JSON_ARRAY':'.json','MARKDOWN':'.md'},
    validate_contract=lambda c,p:None,verify_receipt=lambda r:True,decode=lambda b,f:b.decode())
def prior(tmp_path):
    folder=tmp_path/'live_evidence';folder.mkdir()
    req={'id':'e2a5404bced7'+'a'*52,'prompt':'old independent array request','account_id':None,
         'output_contract':{'format':'JSON_ARRAY'},'prompt_sha256':probe.sha(b'old independent array request')}
    link.save(folder/'JSON_ARRAY.request.json',req)
    return req

class Client:
    def __init__(self,req=None,state='COMPLETED'):
        self.req=req;self.state=state;self.calls=[]
    def _request(self,method,path,**kw):
        self.calls.append(method)
        if method=='POST':self.req=kw['json'];return {}
        req=self.req
        raw=b'{"flower":"rose","count":3}' if req['output_contract']['format']=='JSON_OBJECT' else b'# Native artifact check\n\nA rose blooms.'
        return {'id':req['id'],'prompt_sha256':req['prompt_sha256'],'fingerprint':probe.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode()),
                'state':self.state,'output_contract':req['output_contract'],'response_source':'BROWSER_DOWNLOAD',
                'native_artifact':{'content_b64':base64.b64encode(raw).decode()}}

def test_prior_get_only(tmp_path):
    req=prior(tmp_path);c=Client(req,'UNKNOWN');p=tmp_path/'live_evidence'/'JSON_ARRAY.request.json';before=p.read_bytes()
    assert hf.inspect_prior(c,tmp_path,native)=='UNKNOWN'
    assert c.calls==['GET'] and p.read_bytes()==before

def test_prior_active_no_new_job(tmp_path):
    req=prior(tmp_path);c=Client(req,'RUNNING')
    with pytest.raises(RuntimeError,match='NOT_TERMINAL'):hf.inspect_prior(c,tmp_path,native)
    assert c.calls==['GET']

@pytest.mark.parametrize('fmt',['JSON_OBJECT','MARKDOWN'])
def test_independent_probe_resume_get_only(tmp_path,fmt):
    c=Client()
    r=probe.run_one(c,tmp_path,fmt,native)
    assert r['state']=='PASS' and c.calls==['POST','GET']
    assert (tmp_path/r['filename']).is_file()
    assert probe.run_one(c,tmp_path,fmt,native)==r and c.calls==['POST','GET','GET']

def test_unknown_not_resent(tmp_path):
    c=Client(state='UNKNOWN')
    for i in range(2):
        with pytest.raises(RuntimeError,match='NO_RESEND'):probe.run_one(c,tmp_path,'JSON_OBJECT',native)
    assert c.calls==['POST','GET','GET']

def test_stop_before_markdown_on_error(tmp_path,monkeypatch):
    prior(tmp_path);calls=[]
    monkeypatch.setattr(hf,'inspect_prior',lambda *a:'UNKNOWN')
    def fail(c,f,fmt,n):calls.append(fmt);raise RuntimeError('PROBE_TERMINAL_NO_RESEND')
    monkeypatch.setattr(hf,'run_one',fail)
    c=SimpleNamespace(_request=lambda *a,**k:{'protocol':'HF16_TEXT_V1','native_artifact_protocol':native.VERSION,'native_artifact_formats':['JSON_OBJECT','MARKDOWN']})
    with pytest.raises(RuntimeError,match='NO_RESEND'):hf.execute(c,tmp_path,tmp_path,native)
    assert calls==['JSON_OBJECT']
