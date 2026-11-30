"""Bounded advisory workers with explicit synthetic endpoint capability."""
from threading import Barrier,Event,Lock
from collections import Counter
import pytest
from app.cp07_series_advice import PART_RESULT,SYNTH_RESULT
from app.cp07_series_partition import PLAN
from app.cp07_unified_router import TextEndpoint,UnifiedTextRouter,RouteError,digest
from test_cp07_series_memory import series
from test_cp07_series_advice import execute

def factory(tmp_path,series,*,cap=2,stop=None,unknown=False):
    db,pid,_=series
    calls=Counter();guard=Lock();gate=Barrier(2)
    active=0;peak=0
    def invoke(task,ctx,instruction):
        nonlocal active,peak
        if 'manifest' in ctx:
            calls['PLAN']+=1;m=ctx['manifest']
            return {'schema':PLAN,'manifest_sha256':m['sha256'],
                    'groups':[[u['unit_id']] for u in m['units']],'reason':'Complete units'}
        if 'series_advice' in ctx:
            calls['SYNTH']+=1
            return {'schema':SYNTH_RESULT,'evidence_sha256':ctx['evidence_sha256'],
                    'rows':ctx['series_advice']['part_advice']}
        p=ctx['series_partition_part'];i=p['part_index']
        with guard:
            calls[i]+=1;active+=1;peak=max(peak,active)
        try:
            if i<=2:
                gate.wait(timeout=10)
                if stop is not None:stop.set()
                if unknown and i==1:raise TimeoutError('uncertain send')
            return {'schema':PART_RESULT,'part_sha256':ctx['part_sha256'],
                    'rows':[{'unit_id':u['unit_id'],'unit_sha256':digest(u),
                             'observation':'Planned evidence','uncertainty':'Not observed'} for u in p['units']]}
        finally:
            with guard:active-=1
    core=UnifiedTextRouter(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','model',lambda:True,invoke,parallel_limit=cap)})
    return core,calls,lambda:peak

def test_parallel_cap_order_and_reuse(tmp_path,series):
    core,calls,peak=factory(tmp_path,series)
    result=execute(core,series,max_parallel_parts=2)
    assert peak()==2 and calls==Counter({'PLAN':1,'SYNTH':1})+Counter({i:1 for i in range(1,7)})
    ordered=[row['unit_id'] for row in result['synthesis']['rows']]
    assert ordered==[group[0] for group in result['plan']['groups']]
    assert execute(core,series,max_parallel_parts=1)==result
    assert sum(calls.values())==8

def test_uncertified_endpoint_rejected_before_plan(tmp_path,series):
    core,calls,_=factory(tmp_path,series,cap=1)
    with pytest.raises(RouteError,match='ENDPOINT_NOT_CERTIFIED'):
        execute(core,series,max_parallel_parts=2)
    assert not calls

def test_stop_drains_and_resumes_missing_only(tmp_path,series):
    stop=Event();core,calls,peak=factory(tmp_path,series,stop=stop)
    with pytest.raises(ValueError,match='SAFE_STOP'):
        execute(core,series,max_parallel_parts=2,stop=stop)
    assert calls==Counter({'PLAN':1,1:1,2:1}) and peak()==2
    stop.clear()
    result=execute(core,series,max_parallel_parts=2,stop=stop)
    assert len(result['synthesis']['rows'])==6 and sum(calls.values())==8
    assert all(calls[i]==1 for i in range(1,7))

def test_unknown_drains_no_new_batch_or_resend(tmp_path,series):
    core,calls,_=factory(tmp_path,series,unknown=True)
    with pytest.raises(TimeoutError):
        execute(core,series,max_parallel_parts=2)
    assert calls==Counter({'PLAN':1,1:1,2:1})
    with pytest.raises(RouteError,match='UNRESOLVED_OR_TERMINAL_NO_RESEND'):
        execute(core,series,max_parallel_parts=2)
    assert calls==Counter({'PLAN':1,1:1,2:1})

@pytest.mark.parametrize('workers',[0,11,True])
def test_invalid_worker_count(tmp_path,series,workers):
    core,calls,_=factory(tmp_path,series)
    with pytest.raises(RouteError,match='SERIES_PARALLEL_LIMIT'):
        execute(core,series,max_parallel_parts=workers)
    assert not calls
