"""No network; shared SQLite admission under real concurrent callers."""
from concurrent.futures import ThreadPoolExecutor
import copy
import pytest
from app.cp07_api_pool import DirectApiPool
from app.cp07_unified_router import RouteError

def cap(concurrency=10,rpm=20,rpd=100,tpm=10000,tpd=100000):
    return dict(concurrency=concurrency,rpm=rpm,rpd=rpd,tpm=tpm,tpd=tpd)

def cfg():
    return {'providers':{'CLAUDE':cap(3),'GEMINI':cap(2)},
            'groups':{'C1':{'provider':'CLAUDE','limits':cap(2)},'C2':{'provider':'CLAUDE','limits':cap(2)},
                      'G1':{'provider':'GEMINI','limits':cap(2)}},
            'connections':{k:{'provider':p,'group_id':g,'model_id':'model-'+p,'limits':cap(1),'enabled':True}
                           for k,p,g in [('K1','CLAUDE','C1'),('K2','CLAUDE','C1'),('K3','CLAUDE','C2'),('K4','GEMINI','G1')]}}

def pool(tmp_path,config=None,clock=lambda:100000):
    p=DirectApiPool(tmp_path,config or cfg(),clock=clock)
    for cid in p.config['connections']:p.set_health(cid,'READY')
    return p

def reserve(p,i,provider='CLAUDE',tokens=100,pid='P',mode=None):
    return p.reserve(pid,'T'+str(i),'SCREENPLAY','a'*64,provider=provider,model_id='model-'+provider,
                     reserved_tokens=tokens,mode=mode or provider+' + MUSE')

def test_shared_provider_and_key_concurrency(tmp_path):
    p=pool(tmp_path)
    rows=[reserve(p,i,pid='P'+str(i)) for i in range(3)]
    assert {x['connection_id'] for x in rows}=={'K1','K2','K3'}
    assert reserve(p,4) is None
    assert p.snapshot()['providers']['CLAUDE']['usage']['concurrency']==3
    assert reserve(p,5,'GEMINI')['connection_id']=='K4'

def test_shared_account_quota_cannot_multiply_by_keys(tmp_path):
    c=cfg();c['groups']['C1']['limits']['rpm']=1;c['connections']['K3']['enabled']=False
    p=pool(tmp_path,c);a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.transition(a['lease_id'],'COMPLETED',actual_tokens=30)
    assert reserve(p,2) is None
    assert p.snapshot()['groups']['C1']['usage']['rpm']==1

def test_token_accounting_and_windows(tmp_path):
    now=[100000];c=cfg();c['providers']['CLAUDE']['limits'].update(tpm=100,tpd=150)
    p=pool(tmp_path,c,lambda:now[0]);a=reserve(p,1,tokens=100)
    assert reserve(p,2,tokens=1) is None
    p.transition(a['lease_id'],'SEND_CLAIMED');p.transition(a['lease_id'],'COMPLETED',actual_tokens=80)
    assert reserve(p,3,tokens=21) is None
    now[0]+=60
    assert reserve(p,4,tokens=71) is None
    b=reserve(p,5,tokens=70);assert b
    p.transition(b['lease_id'],'CANCELLED')
    assert p.snapshot()['providers']['CLAUDE']['usage']['tpd']==80
    now[0]+=86400
    assert reserve(p,6,tokens=100)

def test_unknown_survives_restart_no_duplicate(tmp_path):
    p=pool(tmp_path);a=reserve(p,1)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.transition(a['lease_id'],'UNKNOWN')
    q=DirectApiPool(tmp_path,cfg(),clock=lambda:100010)
    assert q.snapshot()['connections'][a['connection_id']]['usage']['concurrency']==1
    with pytest.raises(RouteError,match='NO_RESEND'):reserve(q,1,'GEMINI')
    with pytest.raises(RouteError,match='NO_RESEND'):q.transition(a['lease_id'],'CANCELLED')
    assert reserve(q,2)['connection_id']!=a['connection_id']

def test_health_gate_and_cooldown_requires_recheck(tmp_path):
    c=cfg();c['connections']['K2']['enabled']=False;c['connections']['K3']['enabled']=False
    now=[100000];p=DirectApiPool(tmp_path,c,clock=lambda:now[0])
    assert reserve(p,1) is None
    p.set_health('K1','READY');a=reserve(p,1)
    p.set_health('K1','COOLDOWN',until=100010)
    with pytest.raises(RouteError,match='NOT_READY'):p.transition(a['lease_id'],'SEND_CLAIMED')
    p.transition(a['lease_id'],'CANCELLED')
    now[0]+=11;assert reserve(p,2) is None
    p.set_health('K1','READY');assert reserve(p,2)

def test_mode_and_media_guard(tmp_path):
    p=pool(tmp_path)
    with pytest.raises(RouteError,match='NOT_ALLOWED'):reserve(p,1,mode='MUSE ONLY')
    with pytest.raises(RouteError):
        p.reserve('P','T1','VIDEO','a'*64,provider='GEMINI',model_id='model-GEMINI',reserved_tokens=1,mode='GEMINI + MUSE')
    assert all(v['usage']['rpm']==0 for v in p.snapshot()['providers'].values())

def test_concurrent_admission_across_instances(tmp_path):
    c=cfg();c['providers']['CLAUDE']['limits']['concurrency']=1
    p=pool(tmp_path,c)
    def work(i):return reserve(DirectApiPool(tmp_path,c,clock=lambda:100000),i,pid='P'+str(i))
    with ThreadPoolExecutor(max_workers=6) as ex:results=list(ex.map(work,range(12)))
    assert sum(r is not None for r in results)==1
    assert p.snapshot()['providers']['CLAUDE']['usage']['concurrency']==1

def test_config_drift_and_clock_rollback(tmp_path):
    now=[100000];c=cfg();p=pool(tmp_path,c,lambda:now[0])
    changed=copy.deepcopy(c);changed['providers']['CLAUDE']['limits']['rpm']=999
    with pytest.raises(RouteError,match='CONFIG_CHANGED'):DirectApiPool(tmp_path,changed,clock=lambda:100000)
    now[0]-=1
    with pytest.raises(RouteError,match='CLOCK_ROLLBACK'):reserve(p,1)

def test_actual_over_reservation_counts_and_terminal_guard(tmp_path):
    c=cfg();c['providers']['CLAUDE']['limits']['tpm']=100
    p=pool(tmp_path,c);a=reserve(p,1,tokens=20)
    p.transition(a['lease_id'],'SEND_CLAIMED');p.transition(a['lease_id'],'COMPLETED',actual_tokens=120)
    assert p.snapshot()['providers']['CLAUDE']['usage']['tpm']==120
    assert reserve(p,2,tokens=1) is None
    with pytest.raises(RouteError,match='NO_RESEND'):p.transition(a['lease_id'],'SEND_CLAIMED')
