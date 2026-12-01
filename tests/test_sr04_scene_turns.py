"""Provider-free observation and scene direction ordering regressions."""
import pytest
from app.cp07_scene_pool import observe,admission,dispatch_view,DirectionTurns,KINDS


def source(states):
    ac=[{'id':str(i),'enabled':True,'ok':True,'cookie_count':2} for i,_ in enumerate(states)]
    h={'protocol':'HF16_POOL_HEALTH_V1','accounts':[
        {'account_id':str(i),'state':s,'busy':s=='BUSY','media_health':{}} for i,s in enumerate(states)]}
    return ac,h


@pytest.mark.parametrize('blocked',[{'enabled':False},{'ok':False},{'quota_remaining':0},
    {'credits_remaining':0},{'status':'cooldown'},{'cookie_count':0}])
def test_busy_retained_when_account_not_eligible(blocked):
    ac,h=source(['BUSY','SESSION_OK_RECORDED']);ac[0].update(blocked)
    v=observe(ac,h)
    assert v['busy']==1 and v['ready_or_busy_total']==1
    assert v['accounts'][0]['busy_observed'] is True
    assert v['accounts'][0]['eligible_kinds']==[]
    assert v['free']==dict.fromkeys(KINDS,1)
    assert admission(v,'image',1,None,set())=='NO_OBSERVED_FREE_ACCOUNT'


def test_busy_even_if_all_kinds_cooling():
    ac,h=source(['BUSY']);h['accounts'][0]['media_health']={k:{'state':'COOLDOWN'} for k in KINDS}
    v=observe(ac,h)
    assert v['busy']==1 and v['ready_or_busy_total']==0
    assert v['free']==dict.fromkeys(KINDS,0)


def test_busy_flag_disambiguates_ready_state():
    ac,h=source(['SESSION_OK_RECORDED']);h['accounts'][0]['busy']=True
    v=observe(ac,h)
    assert v['accounts'][0]['state']=='BUSY'
    assert v['busy']==1 and not v['accounts'][0]['free_observed']


def test_unmatched_health_fails_closed_not_empty_idle_pool():
    ac,h=source(['SESSION_OK_RECORDED','BUSY'])
    assert observe(ac[:1],h) is None
    assert admission(observe(ac[:1],h),'video',0,'A',set())=='POOL_HEALTH_UNAVAILABLE'


def test_missing_health_never_adds_eligibility():
    ac,h=source(['SESSION_OK_RECORDED','BUSY']);h['accounts'].pop()
    v=observe(ac,h)
    assert v['accounts'][1]['state']=='UNVERIFIED'
    assert v['ready_or_busy_total']==1
    assert v['free']==dict.fromkeys(KINDS,1)


def scenes_and_shots():
    scenes=[{'id':'A','episode_id':'S01E01'},{'id':'B','episode_id':'S01E01'},
        {'id':'C','episode_id':'S01E02'}]
    shots=[{'id':s['id']+str(i),'scene_id':s['id'],'status':'PENDING'} for s in scenes for i in (1,2)]
    return scenes,shots,dispatch_view(scenes,shots,[],[])


def test_deferred_consumes_pass_but_cached_can_continue():
    _,shots,view=scenes_and_shots();turn=DirectionTurns()
    assert turn.begin(shots,view)==shots
    assert turn.turn('A',False,10) is None
    turn.defer('A',10)
    assert turn.turn('B',False,10)=='DIRECTION_PASS_LIMIT'
    assert turn.turn('A',False,10)=='DIRECTION_PRE_SEND_WAIT'
    assert turn.turn('A',True,10) is None
    assert turn.turn('B',True,10) is None


def test_next_pass_serves_independent_scenes_even_across_episodes():
    _,shots,view=scenes_and_shots();turn=DirectionTurns()
    first=turn.begin(shots,view);assert turn.turn(first[0]['scene_id'],False,10) is None;turn.defer('A',10)
    second=turn.begin(shots,view)
    assert [s['id'] for s in second]==['B1','B2','C1','C2','A1','A2']
    assert turn.turn('B',False,11) is None
    third=turn.begin(shots,view)
    assert [s['id'] for s in third]==['C1','C2','A1','A2','B1','B2']
    assert turn.turn('C',False,12) is None
    fourth=turn.begin(shots,view)
    assert [s['id'] for s in fourth]==['A1','A2','B1','B2','C1','C2']
    assert turn.turn('A',False,14)=='DIRECTION_PRE_SEND_WAIT'
    assert turn.turn('B',False,14) is None
    turn.begin(shots,view)
    assert turn.turn('A',False,15) is None
    assert [s['id'] for s in shots]==['A1','A2','B1','B2','C1','C2']


def test_no_cached_turn_consumption_and_no_implicit_retry():
    _,shots,view=scenes_and_shots();turn=DirectionTurns()
    turn.begin(shots,view)
    assert turn.turn('A',True,10) is None
    assert turn.turn('A',True,10) is None
    assert turn.sequence==0
    assert turn.turn('B',False,10) is None
    assert turn.turn('C',False,10)=='DIRECTION_PASS_LIMIT'
    assert turn.sequence==1
    assert turn.not_before=={}


def test_existing_unknown_scene_isolation_and_debit_remain():
    ac,h=source(['SESSION_OK_RECORDED','SESSION_OK_RECORDED']);v=observe(ac,h)
    assert admission(v,'video',0,'A',{'A'})=='SCENE_VIDEO_ALREADY_ACTIVE'
    assert admission(v,'video',0,'B',{'A'}) is None
    assert admission(v,'video',2,'B',{'A'})=='NO_OBSERVED_FREE_ACCOUNT'
