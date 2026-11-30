"""Real R8 Store admission, synthetic gateway observations. No paid calls."""
from app.cp07_scene_pool import observe,admission
from app import r8_engine as r
from test_hf16_fix01i import PoolMuse
from test_r8_engine import make

def health(states):
    ac=[{'id':str(i),'enabled':True,'ok':True,'cookie_count':2} for i in range(len(states))]
    h={'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':str(i),'state':s,'busy':s=='BUSY','media_health':{}} for i,s in enumerate(states)]}
    return ac,h

def test_counts_and_identity():
    ac,h=health(['SESSION_OK_RECORDED','BUSY','PROXY_COOLDOWN','UNVERIFIED','RECHECK_ON_NEXT_LEASE'])
    view=observe(ac,h)
    assert view['free']=={'image':1,'video':1,'text':1}
    assert view['busy']==1 and view['ready_or_busy_total']==2
    assert view['accounts'][2]['state']=='PROXY_COOLDOWN'
    assert admission(view,'video',0,'A',set()) is None
    assert admission(view,'video',1,'B',set())=='NO_OBSERVED_FREE_ACCOUNT'
    assert admission(view,'video',0,'A',{'A'})=='SCENE_VIDEO_ALREADY_ACTIVE'

def test_kind_health_and_quota():
    ac,h=health(['SESSION_OK_RECORDED']*3)
    ac[0]['quota_remaining']=0
    h['accounts'][1]['media_health']={'video':{'state':'COOLDOWN'}}
    h['accounts'][2]['media_health']={'image':{'state':'RECHECK_ON_NEXT_TASK'}}
    v=observe(ac,h)
    assert v['free']=={'image':1,'video':1,'text':2}
    assert v['accounts'][0]['state']=='QUOTA_EXHAUSTED'

def test_invalid_or_failed_health_is_not_capacity():
    ac,h=health(['SESSION_OK_RECORDED'])
    h['persistence_error']=True
    assert observe(ac,h) is None
    h.pop('persistence_error');h['accounts'].append(h['accounts'][0])
    assert observe(ac,h) is None
    assert observe(ac,{}) is None

def test_engine_scene_admission_and_health_recovery(tmp_path):
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=3
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,strict_scene_pool=True)
    try:
        first=db.shots(pid)[0];sc=first['scene_id']
        second=db.add_shot(pid,sc,'Other shot',10)
        other=db.add_scene(pid,'S01E01','Other scene','Story',60)
        third=db.add_shot(pid,other,'Other scene shot',10)
        e.refresh_pool()
        assert e.capacity==3 and e.scene_pool['free']['video']==3
        assert e.can_submit(first['id'])[0]
        jid=db.save_job(pid,first['id'],'AUTO_POOL','video')
        assert not e.can_submit(second)[0] and e.can_submit(third)[0]
        db.update_job(jid,'UNKNOWN',error='Uncertain')
        assert not e.can_submit(second)[0] and e.can_submit(third)[0]
        cl.n_accounts=0;e.pool_checked=-1e20;e.refresh_pool()
        assert e.capacity==0 and not e.can_submit(third)[0]
        cl.n_accounts=2;e.pool_checked=-1e20;e.refresh_pool()
        assert e.capacity==2 and e.can_submit(third)[0]
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()

def test_engine_shared_observation_debit(tmp_path):
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=1
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,strict_scene_pool=True)
    try:
        e.refresh_pool();sid=db.shots(pid)[0]['id']
        assert e.can_submit(sid)[0]
        e.scene_pool_admissions=1
        assert not e.can_submit(sid)[0]
        e.pool_checked=-1e20;e.refresh_pool()
        assert e.can_submit(sid)[0]
    finally:e.recovery_executor.shutdown();db.close()
