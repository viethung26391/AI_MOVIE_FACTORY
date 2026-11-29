import json,hashlib
from pathlib import Path
import pytest
from app.hf16_ai_router import Router,MuseText,UsageLimit,policy,set_policy
from app.hf16_hahanhnhi import inventory,select
from app import gpt_gateway_link as link
class Muse:
    pid='P';model='muse-spark'
    def __init__(self,folder):self.folder=folder;self.calls=0
    def run(self,*a):self.calls+=1;return {'ok':True}
    def check(self):return {}
class GPT:
    def __init__(self,err):self.err=err;self.calls=0
    def run(self,*a):self.calls+=1;raise self.err

def test_quota_and_cache(tmp_path):
    m=Muse(tmp_path);g=GPT(UsageLimit('quota'));r=Router(g,m,'GPT + MUSE')
    assert r.run('SHOT_DIRECTION',{'x':1},'do')=={'ok':True};assert r.last_provider=='MUSE'
    assert r.run('SHOT_DIRECTION',{'x':1},'do')=={'ok':True};assert (g.calls,m.calls)==(1,1)

def test_uncertain_blocks_switch(tmp_path):
    m=Muse(tmp_path);g=GPT(TimeoutError());r=Router(g,m,'GPT + MUSE')
    with pytest.raises(TimeoutError):r.run('TASK',{},'do')
    with pytest.raises(ValueError,match='GPT_PENDING'):Router(None,m,'MUSE ONLY').run('TASK',{},'do')
    assert m.calls==0

def test_muse_only(tmp_path):
    m=Muse(tmp_path);g=GPT(AssertionError());r=Router(g,m,'MUSE ONLY');assert r.run('TASK',{},'do')['ok'];assert g.calls==0
    set_policy(tmp_path,'P','MUSE ONLY');assert policy(tmp_path,'P')=='MUSE ONLY';assert policy(tmp_path,'Q')=='GPT + MUSE'

class Client:
    def __init__(self,lose=False):self.posts=0;self.lose=lose;self.r=None
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000}
        if method=='POST':
            self.posts+=1;d=kw['json'];t='{"valid":true}';self.r={'id':d['id'],'prompt_sha256':d['prompt_sha256'],'state':'COMPLETED','text':t,'output_sha256':link.sha(t.encode()),'account_id':'a'}
            if self.lose:raise TimeoutError()
        return self.r

def test_lost_post_reconcile(tmp_path):
    c=Client(True);m=MuseText(c,tmp_path,'P',tmp_path/'jobs')
    with pytest.raises(TimeoutError):m.run_prompt('hello','TEST')
    assert m.run_prompt('hello','TEST')=={'valid':True};assert c.posts==1
    assert m.run_prompt('hello','TEST')=={'valid':True};assert c.posts==1

def test_bad_hash(tmp_path):
    c=Client(True);m=MuseText(c,tmp_path,'P',tmp_path/'jobs')
    with pytest.raises(TimeoutError):m.run_prompt('hello','TEST')
    c.r['output_sha256']='bad'
    with pytest.raises(ValueError):m.run_prompt('hello','TEST')
    assert c.posts==1

def test_skill_archive_and_routing():
    assert len(inventory())==33
    refs=[];used=select('SHOT_DIRECTION',{},lambda:68000,lambda k,t,m:refs.append((k,t,m)) or True)
    assert used and sum(len(t.encode()) for _,t,_ in refs)<=16000
    assert all(m['document_sha256']==hashlib.sha256(t.encode()).hexdigest() for _,t,m in refs)
