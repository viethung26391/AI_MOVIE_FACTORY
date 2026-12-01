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


def test_dispatch_across_episode_boundaries_without_changing_scope_order():
    from app.cp07_scene_pool import dispatch_view,ordered_scenes,ordered_slots
    scenes=[{'id':'A','episode_id':'S01E01'},{'id':'B','episode_id':'S01E01'},{'id':'C','episode_id':'S01E02'}]
    shots=[{'id':s['id']+'1','scene_id':s['id'],'status':'PENDING'} for s in scenes]
    slots=[{'slot_id':'M','owner_type':'character','owner_id':'MASTER'}]+[
        {'slot_id':s['id']+'I','owner_type':'storyboard','owner_id':s['id']} for s in scenes]
    jobs=[{'id':'J1','kind':'video','shot_id':'A1','status':'UNKNOWN'},
          {'id':'J2','kind':'video','shot_id':'B1','status':'DOWNLOADED'},
          {'id':'J3','kind':'image','shot_id':'BI','status':'started'},
          {'id':'J4','kind':'video','shot_id':'OUTSIDE','status':'started'}]
    view=dispatch_view(scenes,shots,slots,jobs+[jobs[0]])
    assert [s['id'] for s in ordered_scenes(scenes,view)]==['C','B','A']
    assert [s['id'] for s in scenes]==['A','B','C']
    assert [s['slot_id'] for s in ordered_slots(slots,view)]==['M','CI','BI','AI']
    rows={s['scene_id']:s for s in view['scenes']}
    assert rows['A']['video_active']==rows['A']['unknown_video']==1
    assert rows['B']['video_attempts']==1 and rows['B']['video_active']==0
    assert rows['C']['episode_id']=='S01E02'
    assert sum(s['video_attempts'] for s in rows.values())==2

def test_refresh_does_not_release_unreconciled_send(tmp_path):
    from concurrent.futures import Future
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=1
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,strict_scene_pool=True)
    try:
        sid=db.shots(pid)[0]['id']
        f=Future()
        e.inflight['pending_http']=(sid,f)
        e.refresh_pool()
        assert e.scene_pool_admissions==1
        assert e.state['scene_pool_admission_debit']==1
        assert not e.can_submit(sid)[0]
        e.inflight.clear()
        e.pool_checked=-1e20;e.refresh_pool()
        assert e.can_submit(sid)[0]
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()

def test_unknown_scene_is_not_account_shortage(tmp_path):
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=2
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,strict_scene_pool=True)
    try:
        first=db.shots(pid)[0]
        second=db.add_shot(pid,first['scene_id'],'Second shot',10)
        jid=db.save_job(pid,first['id'],'AUTO_POOL','video')
        db.update_job(jid,'UNKNOWN',error='Uncertain')
        e.refresh_pool()
        ok,reason=e.can_submit(second)
        assert not ok and 'không gửi trùng' in reason
        assert not e.resource_wait
    finally:e.recovery_executor.shutdown();db.close()


def test_strict_scene_pool_prepares_direction_incrementally(tmp_path,monkeypatch):
    from app import hf16_direction
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=3
    first=db.shots(pid)[0]
    scene=db.add_scene(pid,'S01E02','Second episode','Story',10)
    second=db.add_shot(pid,scene,'Independent shot',10)
    monkeypatch.setattr(r.dialogue_r7,'strict',lambda sh:True)
    monkeypatch.setattr(hf16_direction,'context_for',lambda store,pid,sh:{'input_sha256':sh['id']})
    monkeypatch.setattr(r.asset_reuse,'sync',lambda *args:True)
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,
               strict_scene_pool=True,direction_gpt=object())
    calls=[]
    def direction(sh):
        key=sh['id']
        if key not in e.direction_cache:
            calls.append(key);e.direction_cache[key]={'prepared':True}
        e.direction_contexts[key]={'input_sha256':key}
        return e.direction_cache[key]
    monkeypatch.setattr(e,'direction',direction)
    try:
        assert e.step()[0]=='WORK'
        assert len(calls)==1
        assert e.step()[0]=='WORK'
        assert set(calls)=={first['id'],second}
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()


def test_deferred_direction_consumes_turn_and_independent_scene_continues(tmp_path,monkeypatch):
    from app import hf16_direction
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=3
    first=db.shots(pid)[0]
    scene=db.add_scene(pid,'S01E02','Second episode','Story',10)
    second=db.add_shot(pid,scene,'Independent shot',10)
    monkeypatch.setattr(r.dialogue_r7,'strict',lambda sh:True)
    monkeypatch.setattr(hf16_direction,'context_for',lambda store,pid,sh:{'input_sha256':sh['id']})
    monkeypatch.setattr(r.asset_reuse,'sync',lambda *args:True)
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,
               strict_scene_pool=True,direction_gpt=object())
    calls=[]
    def direction(sh):
        key=sh['id']
        if key not in e.direction_cache:
            calls.append(key)
            if key==first['id']:
                e.resource_wait=True
                raise r.autonomous_engine.Deferred('Existing logical direction waiting before send')
            e.direction_cache[key]={'prepared':True}
        e.direction_contexts[key]={'input_sha256':key}
        return e.direction_cache[key]
    monkeypatch.setattr(e,'direction',direction)
    try:
        # A's existing pre-send wait must not put runnable B to sleep.
        assert e.step()[0]=='WORK'
        assert calls==[first['id']]
        assert {x['reason'] for x in e.state['direction_waits']}=={'DIRECTION_PRE_SEND_WAIT','DIRECTION_PASS_LIMIT'}
        assert e.step()[0]=='WORK'
        assert calls==[first['id'],second]
        assert e.state['direction_ready']==[second]
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()


def test_strict_pool_never_displays_legacy_eligibility_on_invalid_observation(tmp_path,monkeypatch):
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=2
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,strict_scene_pool=True)
    original=cl.pool_health
    def duplicate():
        v=original();v['accounts'].append(dict(v['accounts'][0]));return v
    monkeypatch.setattr(cl,'pool_health',duplicate)
    try:
        e.refresh_pool()
        assert e.scene_pool is None and e.pool_view is None and e.capacity==0
        assert e.state['pool_view'] is None
        assert not e.can_submit(db.shots(pid)[0]['id'])[0]
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()


def test_all_direction_scenes_wait_without_busy_loop(tmp_path,monkeypatch):
    from app import hf16_direction
    db,pid=make(tmp_path,'none');cl=PoolMuse();cl.n_accounts=3
    first=db.shots(pid)[0]
    scene=db.add_scene(pid,'S01E02','Independent scene','Story',10)
    second=db.add_shot(pid,scene,'Independent shot',10)
    monkeypatch.setattr(r.dialogue_r7,'strict',lambda sh:True)
    monkeypatch.setattr(hf16_direction,'context_for',lambda store,pid,sh:{'input_sha256':sh['id']})
    monkeypatch.setattr(r.asset_reuse,'sync',lambda *args:True)
    e=r.Engine(db,tmp_path,pid,'','film',cl,capacity=10,autonomous=True,
               strict_scene_pool=True,direction_gpt=object())
    calls=[]
    def direction(sh):
        calls.append(sh['id'])
        e.resource_wait=True
        raise r.autonomous_engine.Deferred('Existing logical direction waiting before send')
    monkeypatch.setattr(e,'direction',direction)
    # Deterministic, per-scene cooldown for the test; no clock or provider calls.
    monkeypatch.setattr(e.direction_turns,'defer',
                        lambda sid,now:e.direction_turns.not_before.__setitem__(sid,float('inf')))
    try:
        assert e.step()[0]=='WORK'
        assert calls==[first['id']]
        assert e.step()[0]=='WAIT'
        assert calls==[first['id'],second]
        assert e.step()[0]=='WAIT'
        assert calls==[first['id'],second]
        assert {x['reason'] for x in e.state['direction_waits']}=={'DIRECTION_PRE_SEND_WAIT'}
        assert not cl.calls
    finally:e.recovery_executor.shutdown();db.close()
