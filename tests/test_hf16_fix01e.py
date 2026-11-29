import pytest
from app.hf16_pool_view import pool_snapshot
from app.hf16_ai_router import MuseText
from app import gpt_gateway_link as link
class PoolClient:
    def _request(self,method,path,**kw):
        assert method=='GET' and path=='/v1/hf16/pool/health' and kw=={'timeout':5}
        return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':'A','state':'PROXY_COOLDOWN','cooldown_remaining_sec':299,'proxy_error_count':1,'busy':False,'password':'PRIVATE'}],'persistence_error':False,'secret':'PRIVATE'}
def test_pool_read_only_allowlist():
    r=pool_snapshot(PoolClient());assert r['accounts'][0]['state']=='PROXY_COOLDOWN' and 'PRIVATE' not in str(r)

def test_bad_pool_schema():
    class Bad:
        def _request(self,method,path,**kw):
            assert method=='GET' and path=='/v1/hf16/pool/health' and kw=={'timeout':5}
            return {'protocol':'old'}
    with pytest.raises(ValueError,match='POOL_PROTOCOL'):pool_snapshot(Bad())

def test_studio_existing_proxy_retry_same_payload(tmp_path):
    class Client:
        def __init__(self):self.posts=[];self.r=None
        def _request(self,method,path,**kw):
            if path.endswith('capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
            if method=='POST':
                d=kw['json'];self.posts.append((path,d.copy()));self.r={'id':d['id'],'prompt_sha256':d['prompt_sha256'],'state':'FAILED','safe_retry':True,'send_boundary':False,'stage':'SESSION_RENEW','error':'MuseProxyError','account_id':'A'} if len(self.posts)==1 else {'id':d['id'],'prompt_sha256':d['prompt_sha256'],'state':'COMPLETED','text':'{"ok":true}','output_sha256':link.sha(b'{"ok":true}'),'account_id':'B','attempt':2}
            return self.r
    c=Client();m=MuseText(c,tmp_path,'P',tmp_path/'jobs');assert m.run_prompt('hello','SHOT_DIRECTION')=={'ok':True};assert len(c.posts)==2 and c.posts[0][1]==c.posts[1][1] and c.posts[1][0].endswith('/retry')

def test_reopen_failed_shot_uses_original_job_not_new_submit(tmp_path):
    from app.hf16_muse_contract import build
    from app.hf15_auto import hash_obj
    task='SHOT_DIRECTION';ctx={'direction_input':{'shot_id':'SH004'},'attempt':0};instruction='Return JSON';prompt,meta=build(task,ctx,instruction)
    sha=link.sha(prompt.encode());jid=hash_obj({'project':'P','task':task,'prompt_sha256':sha,'account':None,'protocol':'HF16_TEXT_V1'})
    failed={'id':jid,'provider':'MUSE','task':task,'prompt_sha256':sha,'outbound_prompt':prompt,'state':'FAILED','error':'MuseProxyError','stage':'SESSION_RENEW','account_id':'A','send_boundary':False,'safe_retry':False,'attempt':1}|meta
    class Client:
        def __init__(self):self.r=failed.copy();self.posts=[]
        def _request(self,method,path,**kw):
            if path.endswith('capabilities'):return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
            if method=='POST':
                self.posts.append((path,kw['json']));assert path.endswith('/retry');self.r=failed|{'state':'COMPLETED','text':'{"ok":true}','output_sha256':link.sha(b'{"ok":true}'),'attempt':2,'account_id':'B','safe_retry':False,'send_boundary':True}
            else:
                if self.r['state']=='FAILED':return self.r|{'safe_retry':True}
            return self.r
    c=Client();m=MuseText(c,tmp_path,'P',tmp_path/'jobs');link.save(m.folder/(jid+'.json'),failed)
    assert m.run(task,ctx,instruction)=={'ok':True}
    assert c.posts==[('/v1/hf16/text/jobs/'+jid+'/retry',{'id':jid,'prompt':prompt,'prompt_sha256':sha,'account_id':None})]
