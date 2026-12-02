"""Real runtime/engine health wiring with fake local GET and text I/O."""
import json
import pytest
from app.providers import MuseClient
from app.hf16_ai_router import MuseText
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_production_policy import normalize
from app.cp07_unified_router import UnifiedTextRouter,RouteError
from app.cp07_shared_muse_health import SharedMuseHealth
from app import r8_engine as r
from test_r8_engine import make

class Local(MuseClient):
    def __init__(self,data,base='http://127.0.0.1:18610'):
        super().__init__('synthetic',base)
        self.data=data
    def fork(self):
        self.data['forks']+=1
        return Local(self.data,self.base)
    def _request(self,method,endpoint,**kwargs):
        from app import gpt_gateway_link as link
        if method=='GET' and endpoint=='/v1/hf16/text/capabilities':
            return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'safe_retry_v1':True}
        if method=='POST' and endpoint=='/v1/hf16/text/jobs':
            job=kwargs['json'];self.data['sends'].append(job['id']);self.data['jobs'][job['id']]=job;return {}
        if method=='GET' and endpoint.startswith('/v1/hf16/text/jobs/'):
            job=self.data['jobs'][endpoint.rsplit('/',1)[1]];raw=json.dumps({'ok':True})
            return {'id':job['id'],'prompt_sha256':job['prompt_sha256'],'state':'COMPLETED','text':raw,'output_sha256':link.sha(raw.encode())}
        raise AssertionError('Unexpected synthetic HTTP '+method+' '+endpoint)
    def accounts(self):
        self.data['gets'].append('accounts')
        if self.data['fail']:raise RuntimeError('private secret error')
        return {'accounts':[{'id':str(i),'enabled':True,'ok':True,'cookie_count':2,'proxy':'private proxy'} for i in range(len(self.data['states']))]}
    def pool_health(self):
        self.data['gets'].append('health')
        return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':str(i),'state':s,'busy':s=='BUSY','media_health':{}} for i,s in enumerate(self.data['states'])]}

def setup(tmp_path,pid,states,ready=lambda:True,*,intelligence=False):
    data={'states':states,'gets':[],'forks':0,'fail':False,'sends':[],'jobs':{}}
    client=Local(data)
    t=MuseText(client,tmp_path,pid,tmp_path/'hf16'/pid/'muse')
    runtime=RuntimeEndpoints.from_pool(tmp_path,pid,normalize('MUSE ONLY'),
        {'MUSE':{'connection_id':'M1','transport':t,'ready':ready}}, {},shared_muse_health=True,studio_intelligence=intelligence)
    return runtime,client,data

def test_text_wait_then_recover_same_task(tmp_path):
    rt,client,data=setup(tmp_path,'P',['PROXY_COOLDOWN','BUSY','UNVERIFIED'])
    core=UnifiedTextRouter(tmp_path,'P',rt.endpoints)
    def call():return core.run('T1','SHOT_DIRECTION',{},'JSON',**rt.args())
    with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):call()
    assert not data['sends']
    snap=rt.muse_health.latest()
    assert snap['observation']['free']['text']==0
    assert 'private proxy' not in json.dumps(snap)
    data['states'][0]='SESSION_OK_RECORDED'
    assert call()=={'ok':True} and len(data['sends'])==1
    data['fail']=True
    before=len(data['gets'])
    assert call()=={'ok':True} and len(data['gets'])==before
    with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):
        core.run('T2','SHOT_DIRECTION',{},'Other JSON',**rt.args())
    assert len(data['sends'])==1 and rt.muse_health.latest()['state']=='UNAVAILABLE'
    assert 'private secret' not in json.dumps(rt.muse_health.latest())
    client.session.close()

def test_existing_readiness_false_never_probes_or_sends(tmp_path):
    rt,client,data=setup(tmp_path,'P',['SESSION_OK_RECORDED'],ready=lambda:False)
    assert rt.endpoints['MUSE'].ready() is False
    assert not data['gets'] and not data['sends'] and rt.muse_health.latest() is None
    assert rt.endpoints['MUSE'].parallel_limit==1
    client.session.close()

def test_media_engine_and_text_share_observation_reader(tmp_path):
    db,pid=make(tmp_path,'none')
    rt,client,data=setup(tmp_path,pid,['SESSION_OK_RECORDED','BUSY','PROXY_COOLDOWN'])
    e=r.Engine(db,tmp_path,pid,'','film',client,capacity=10,autonomous=True,
               strict_scene_pool=True,shared_muse_health=rt.muse_health)
    try:
        e.refresh_pool()
        assert e.scene_pool['free']['video']==1 and e.capacity==2
        assert e.state['shared_muse_health']==rt.muse_health.latest()
        data['states']=['BUSY','BUSY','PROXY_COOLDOWN']
        assert rt.endpoints['MUSE'].ready() is False
        e.pool_checked=-1e20;e.refresh_pool()
        assert e.scene_pool['free']['video']==0
        assert not e.can_submit(db.shots(pid)[0]['id'])[0]
        data['fail']=True;e.pool_checked=-1e20;e.refresh_pool()
        assert e.capacity==0 and e.pool_view is None
        assert not e.can_submit(db.shots(pid)[0]['id'])[0]
        assert not data['sends']
    finally:e.recovery_executor.shutdown();client.session.close();db.close()

def test_wrong_gateway_not_shared(tmp_path):
    rt,client,data=setup(tmp_path,'P',['SESSION_OK_RECORDED'])
    other=Local(data,'http://127.0.0.1:18611')
    try:
        with pytest.raises(RouteError,match='GATEWAY_MISMATCH'):rt.muse_health.verify_client(other)
    finally:client.session.close();other.session.close()

def test_latest_is_display_copy_and_no_positive_on_failure(tmp_path):
    rt,client,data=setup(tmp_path,'P',['SESSION_OK_RECORDED'])
    health=rt.muse_health
    assert health.ready('video')
    snap=health.latest();snap['observation']['free']['video']=999
    assert health.latest()['observation']['free']['video']==1
    data['fail']=True
    assert not health.ready('video') and health.latest()['observation'] is None
    assert data['forks']==2
    client.session.close()


def test_shared_health_refresh_retains_pending_http_debit(tmp_path):
    from concurrent.futures import Future
    db,pid=make(tmp_path,'none')
    rt,client,data=setup(tmp_path,pid,['SESSION_OK_RECORDED'])
    e=r.Engine(db,tmp_path,pid,'','film',client,capacity=10,autonomous=True,
               strict_scene_pool=True,shared_muse_health=rt.muse_health)
    try:
        sid=db.shots(pid)[0]['id']
        e.inflight['pending_http']=(sid,Future())
        e.refresh_pool()
        assert e.scene_pool['free']['video']==1
        assert e.scene_pool_admissions==1
        assert not e.can_submit(sid)[0]
        e.inflight.clear()
        e.pool_checked=-1e20;e.refresh_pool()
        assert e.scene_pool_admissions==0 and e.can_submit(sid)[0]
        assert not data['sends']
    finally:e.recovery_executor.shutdown();client.session.close();db.close()


def test_intelligent_runtime_forks_only_when_capacity_is_available(tmp_path,monkeypatch):
    import requests
    monkeypatch.setattr(requests.Session,'request',lambda *a,**k:pytest.fail('Offline test attempted real HTTP'))
    rt,client,data=setup(tmp_path,'P',['BUSY'],intelligence=True)
    try:
        endpoint=rt.endpoints['MUSE'];assert endpoint.parallel_limit==10
        core=UnifiedTextRouter(tmp_path,'P',rt.endpoints)
        with pytest.raises(RouteError,match='NO_READY_PROVIDER_PRE_SEND'):
            core.run('T1','SHOT_DIRECTION',{},'JSON',**rt.args())
        assert not data['sends']
        data['states'][0]='SESSION_OK_RECORDED'
        assert core.run('T1','SHOT_DIRECTION',{},'JSON',**rt.args())=={'ok':True}
        assert len(data['sends'])==1 and data['forks']>=3
        assert core.run('T1','SHOT_DIRECTION',{},'JSON',**rt.args())=={'ok':True}
        assert len(data['sends'])==1
    finally:client.session.close()
