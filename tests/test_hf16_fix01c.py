from app.hf16_ai_router import MuseText
from app import gpt_gateway_link as link
import pytest
class Client:
    def __init__(self,allowed=True):self.r=None;self.calls=[];self.allowed=allowed
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
        if method=='POST':
            d=kw['json'];self.calls.append((path,d['id']));base={'id':d['id'],'prompt_sha256':d['prompt_sha256'],'account_id':'A'}
            if path.endswith('/retry'):
                t='{"valid":true}';self.r=base|{'state':'COMPLETED','text':t,'output_sha256':link.sha(t.encode())}
            else:self.r=base|{'state':'FAILED' if self.allowed else 'UNKNOWN','safe_retry':self.allowed,'error':'PermissionError','stage':'PREPARING'}
        return self.r

def test_retry_same_id(tmp_path):
    c=Client();m=MuseText(c,tmp_path,'P',tmp_path/'jobs');assert m.run_prompt('hello','TEST')=={'valid':True}
    assert len(c.calls)==2 and c.calls[0][1]==c.calls[1][1] and c.calls[1][0].endswith('/retry')
    assert m.run_prompt('hello','TEST')=={'valid':True};assert len(c.calls)==2

def test_unknown_no_retry(tmp_path):
    c=Client(False);m=MuseText(c,tmp_path,'P',tmp_path/'jobs')
    with pytest.raises(ValueError,match='PermissionError'):m.run_prompt('hello','TEST')
    with pytest.raises(ValueError,match='MUSE UNKNOWN'):m.run_prompt('hello','TEST')
    assert len(c.calls)==1

def test_existing_failed_receipt_recovers(tmp_path):
    c=Client();c.allowed=False;m=MuseText(c,tmp_path,'P',tmp_path/'jobs')
    with pytest.raises(ValueError):m.run_prompt('hello','TEST')
    c.r.update(state='FAILED',safe_retry=True)
    assert m.run_prompt('hello','TEST')=={'valid':True};assert len(c.calls)==2 and c.calls[0][1]==c.calls[1][1]

def test_same_payload_after_skill_changes(tmp_path,monkeypatch):
    from app import hf16_skill_pro,hf16_rules
    monkeypatch.setattr(hf16_rules,'route',lambda t:{'rules':[{'id':'TEST','instruction':'Test rule'}]})
    monkeypatch.setattr(hf16_skill_pro,'capsule',lambda *a,**k:{'v':1})
    c=Client(False);m=MuseText(c,tmp_path,'P',tmp_path/'jobs')
    with pytest.raises(ValueError,match='MUSE UNKNOWN'):m.run('TEST',{'x':1},'do')
    monkeypatch.setattr(hf16_skill_pro,'capsule',lambda *a,**k:{'v':2})
    with pytest.raises(ValueError,match='MUSE UNKNOWN'):m.run('TEST',{'x':1},'do')
    assert len(c.calls)==1
