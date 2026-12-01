"""All nine mode plans and real local route claims; no live AI."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from filelock import Timeout
from app.cp07_unified_router import plan_route, UnifiedTextRouter, TextEndpoint, RouteError
from app.hf16_ai_router import MULTI_MODES, production_allowlist, MuseRefused

def options(mode):
    selected = ['CLAUDE', 'MUSE'] if mode == 'AUTO SMART PRO' else None
    allowed = production_allowlist(mode, selected)
    order = [p for p in ('GPT', 'CLAUDE', 'GEMINI', 'MUSE') if p in allowed]
    return dict(enabled_providers=selected, priority=order)

@pytest.mark.parametrize('mode', MULTI_MODES)
def test_all_mode_boundaries(mode):
    opts = options(mode)
    assert plan_route(mode, 'SCREENPLAY', **opts)['order'] == opts['priority']
    assert plan_route(mode, 'VIDEO_GENERATION', **opts)['order'] == ['MUSE']
    assert plan_route(mode, 'MEDIA_QC', **opts)['order'] == ['MUSE']
    assert plan_route(mode, 'FINAL_EDL', **opts)['order'] == ['MUSE']
    assert plan_route(mode, 'EDL_RENDER', **opts)['order'] == ['LOCAL']

@pytest.mark.parametrize('mode', MULTI_MODES)
def test_all_mode_text_dispatch(tmp_path, mode):
    calls = []
    endpoints = {p: TextEndpoint(p, p+'_01', 'model', lambda: True,
                 lambda *args, p=p: calls.append(p) or {'provider': p})
                 for p in ('GPT', 'CLAUDE', 'GEMINI', 'MUSE')}
    router = UnifiedTextRouter(tmp_path, 'P', endpoints)
    opts = options(mode)
    assert router.run('R1', 'SCREENPLAY', {'idea':'x'}, 'Write JSON', mode=mode, **opts) == {'provider': opts['priority'][0]}
    assert calls == opts['priority'][:1]

def endpoint(provider, calls, *, ready=True, error=None, result=None):
    def invoke(*args):
        calls.append(provider)
        if error:
            raise error
        return result if result is not None else {'provider': provider}
    return TextEndpoint(provider, provider+'_01', 'model', lambda: ready, invoke)

def run(router, **kwargs):
    return router.run('R1', 'SCREENPLAY', {'idea':'x'}, 'Write JSON', **kwargs)

def test_explicit_priority_required():
    with pytest.raises(RouteError, match='EXPLICIT_TEXT_PRIORITY'):
        plan_route('FULL MULTI-AI', 'SCREENPLAY')
    with pytest.raises(RouteError, match='INVALID_TEXT_PRIORITY'):
        plan_route('MUSE ONLY', 'SCREENPLAY', priority=['GPT','MUSE'])

def test_pre_send_failover_and_cache(tmp_path):
    calls = []
    r = UnifiedTextRouter(tmp_path, 'P', {'GPT':endpoint('GPT',calls,ready=False),
                                         'MUSE':endpoint('MUSE',calls)})
    assert run(r,mode='GPT + MUSE') == {'provider':'MUSE'}
    assert run(r,mode='GPT + MUSE') == {'provider':'MUSE'}
    assert calls == ['MUSE']
    rec = json.loads((r.root/'R1.json').read_text(encoding='utf-8'))
    assert rec['decisions']==[{'provider':'GPT','reason':'NOT_READY_PRE_SEND'}]
    assert rec['state']=='COMPLETED'

def test_waiting_pre_send_can_resume(tmp_path):
    calls = []
    r = UnifiedTextRouter(tmp_path,'P',{})
    with pytest.raises(RouteError,match='NO_READY_PROVIDER'):
        run(r,mode='MUSE ONLY')
    r = UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls)})
    assert run(r,mode='MUSE ONLY')['provider']=='MUSE'
    assert calls==['MUSE']

def test_unknown_cannot_switch_provider_or_resend(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'GPT':endpoint('GPT',calls,error=TimeoutError()),
                                       'MUSE':endpoint('MUSE',calls)})
    with pytest.raises(TimeoutError):
        run(r,mode='GPT + MUSE')
    for mode in ('GPT + MUSE','MUSE ONLY'):
        with pytest.raises(RouteError,match='NO_RESEND'):
            run(r,mode=mode)
    assert calls==['GPT']

def test_refusal_never_rotated(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls,error=MuseRefused('a'*64,'declined'))})
    with pytest.raises(MuseRefused):
        run(r,mode='MUSE ONLY')
    with pytest.raises(RouteError,match='NO_RESEND'):
        run(r,mode='GPT + MUSE')
    assert calls==['MUSE']

def test_result_integrity_and_full_content(tmp_path):
    calls=[]
    value={'screenplay':{'text':'x'*30000}}
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls,result=value)})
    assert run(r,mode='MUSE ONLY')==value
    assert run(r,mode='MUSE ONLY')==value
    (r.root/'R1.result.json').write_text('{}',encoding='utf-8')
    with pytest.raises(RouteError,match='RESULT_HASH_MISMATCH'):
        run(r,mode='MUSE ONLY')
    assert calls==['MUSE']

def test_changed_payload_same_id_rejected(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls)})
    run(r,mode='MUSE ONLY')
    with pytest.raises(RouteError,match='PAYLOAD_MISMATCH'):
        r.run('R1','SCREENPLAY',{'idea':'y'},'Write JSON',mode='MUSE ONLY')
    assert calls==['MUSE']

def test_excluded_cached_provider_not_reused(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'GPT':endpoint('GPT',calls),'MUSE':endpoint('MUSE',calls)})
    run(r,mode='GPT + MUSE')
    with pytest.raises(RouteError,match='CACHED_PROVIDER_NOT_ALLOWED'):
        run(r,mode='MUSE ONLY')
    assert calls==['GPT']

def test_concurrent_logical_task_single_send(tmp_path):
    entered=Event();release=Event();calls=[]
    def invoke(*args):
        calls.append('MUSE');entered.set()
        assert release.wait(5)
        return {'ok':True}
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':TextEndpoint('MUSE','M1','m',lambda:True,invoke)})
    with ThreadPoolExecutor(max_workers=2) as pool:
        f=pool.submit(run,r,mode='MUSE ONLY')
        try:
            assert entered.wait(5)
            with pytest.raises(Timeout):
                run(r,mode='MUSE ONLY')
        finally:
            release.set()
        assert f.result(timeout=5)=={'ok':True}
    assert calls==['MUSE']

def test_media_cannot_use_text_router(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls)})
    with pytest.raises(RouteError,match='TEXT_ROUTER_ONLY'):
        r.run('R1','VIDEO_GENERATION',{},'video',mode='MUSE ONLY')
    assert calls==[]

def test_gemini_rejects_media_before_send(tmp_path):
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'GEMINI':endpoint('GEMINI',calls),'MUSE':endpoint('MUSE',calls)})
    with pytest.raises(RuntimeError,match='TEXT ONLY'):
        r.run('R1','SCREENPLAY',{'attachments':['x']},'JSON',mode='GEMINI + MUSE')
    assert calls==[]

def test_readiness_error_does_not_rotate(tmp_path):
    calls=[]
    def broken():
        raise OSError('offline')
    r=UnifiedTextRouter(tmp_path,'P',{'GPT':TextEndpoint('GPT','G1','m',broken,lambda *a: {}),
                                     'MUSE':endpoint('MUSE',calls)})
    with pytest.raises(OSError):
        run(r,mode='GPT + MUSE')
    assert calls==[]


@pytest.mark.parametrize('provider',['GPT','MUSE','CLAUDE','GEMINI'])
def test_local_result_commit_interruption_recovers_without_endpoint(tmp_path,monkeypatch,provider):
    from app import gpt_gateway_link as link
    calls=[]
    mode='MUSE ONLY' if provider=='MUSE' else provider+' + MUSE'
    r=UnifiedTextRouter(tmp_path,'P',{provider:endpoint(provider,calls)})
    save=link.save
    def interrupted(path,obj):
        if path==r.root/'R1.json' and obj.get('state')=='COMPLETED':
            raise OSError('fixture interrupted receipt commit')
        return save(path,obj)
    with monkeypatch.context() as patch:
        patch.setattr(link,'save',interrupted)
        with pytest.raises(OSError,match='interrupted'):
            run(r,mode=mode)
    prior=link.load(r.root/'R1.json')
    assert prior['state']=='UNKNOWN' and prior['pending_result_sha256']
    assert (r.root/'R1.result.json').is_file()
    # Recovery is local even when the original endpoint is not configured.
    recovered=UnifiedTextRouter(tmp_path,'P',{})
    assert run(recovered,mode=mode)=={'provider':provider}
    assert run(recovered,mode=mode)=={'provider':provider}
    final=link.load(r.root/'R1.json')
    assert final['state']=='COMPLETED' and final['reconciled_from']=='UNKNOWN'
    assert 'pending_result_sha256' not in final
    assert calls==[provider]


@pytest.mark.parametrize('damage',['missing','hash','invalid_json','plan','refusal'])
def test_interrupted_local_commit_bad_evidence_never_resends(tmp_path,monkeypatch,damage):
    from app import gpt_gateway_link as link
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls)})
    save=link.save
    def interrupted(path,obj):
        if path==r.root/'R1.json' and obj.get('state')=='COMPLETED':raise OSError()
        return save(path,obj)
    with monkeypatch.context() as patch:
        patch.setattr(link,'save',interrupted)
        with pytest.raises(OSError):run(r,mode='MUSE ONLY')
    p=r.root/'R1.result.json'
    rec=link.load(r.root/'R1.json')
    if damage=='missing':p.unlink()
    elif damage=='hash':link.save(p,{'different':True})
    elif damage=='invalid_json':p.write_text('{broken',encoding='utf-8')
    elif damage=='plan':
        rec['plan']['task']='SCREENPLAY_PACKAGE'
        link.save(r.root/'R1.json',rec)
    else:
        rec['refusal_job_id']='a'*64
        link.save(r.root/'R1.json',rec)
    with pytest.raises(RouteError,match='NO_RESEND'):run(r,mode='MUSE ONLY')
    assert calls==['MUSE']


def test_waiting_route_with_orphan_result_cannot_submit(tmp_path):
    from app import gpt_gateway_link as link
    r=UnifiedTextRouter(tmp_path,'P',{})
    with pytest.raises(RouteError,match='NO_READY_PROVIDER'):run(r,mode='MUSE ONLY')
    link.save(r.root/'R1.result.json',{'unbound':True})
    calls=[]
    r=UnifiedTextRouter(tmp_path,'P',{'MUSE':endpoint('MUSE',calls)})
    with pytest.raises(RouteError,match='ORPHAN_RESULT_NO_RESEND'):run(r,mode='MUSE ONLY')
    assert calls==[]
