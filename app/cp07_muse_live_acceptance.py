"""CP07 FIX04 C3C3B: explicit read-only local Muse gateway acceptance.
Run with Python 3.12: python -m app.cp07_muse_live_acceptance
Only authenticated GETs to the configured loopback gateway. No paid jobs,
account tests, recovery, configuration changes, credentials or raw responses
in the report. A passing contract is NOT proof of remote media capability.
"""
import argparse
import getpass
import json
import sys
import time
from pathlib import Path
from .providers import MuseClient,MUSE2API_DEFAULT
from .cp07_scene_pool import observe
from .muse_pool import gateway_limit

def inspect_gateway(client,*,configured_limit=None,expected_accounts=None):
    if not isinstance(client,MuseClient):raise ValueError('MUSE_CLIENT_REQUIRED')
    if configured_limit is not None and (type(configured_limit) is not int or not 1<=configured_limit<=20):
        raise ValueError('INVALID_CONFIGURED_LIMIT')
    if expected_accounts is not None and (type(expected_accounts) is not int or expected_accounts<0):
        raise ValueError('INVALID_EXPECTED_ACCOUNTS')
    checks={}
    def read(name,fn):
        try:
            raw=fn()
            checks[name]='READ_OK'
            return raw
        except Exception:
            checks[name]='UNAVAILABLE'
            return None
    models=read('models',lambda:client._request('GET','/v1/models',timeout=5))
    if checks['models']=='READ_OK':
        checks['models']='PASS' if isinstance(models,dict) and isinstance(models.get('data'),list) and bool(models['data']) else 'INVALID_RESPONSE'
    text=read('text_capabilities',lambda:client._request('GET','/v1/hf16/text/capabilities',timeout=5))
    max_bytes=None;safe_retry=False
    if checks['text_capabilities']=='READ_OK':
        if isinstance(text,dict) and text.get('protocol')=='HF16_TEXT_V1' and type(text.get('max_prompt_bytes')) is int and text['max_prompt_bytes']>0:
            max_bytes=min(512000,text['max_prompt_bytes'])
            safe_retry=text.get('safe_retry_v1') is True
            checks['text_capabilities']='PASS'
        else:checks['text_capabilities']='INVALID_RESPONSE'
    media=read('media_capabilities',lambda:client._request('GET','/v1/hf15/capabilities',timeout=5))
    if checks['media_capabilities']=='READ_OK':
        checks['media_capabilities']='PASS' if isinstance(media,dict) and media.get('protocol')=='HF15_MEDIA_V1' and media.get('collector')=='FIX02' else 'INVALID_RESPONSE'
    accounts=read('accounts',client.accounts)
    health=read('pool_health',client.pool_health)
    view=None
    try:view=observe(accounts,health)
    except Exception:pass
    if checks['accounts']=='READ_OK':
        raw=accounts.get('accounts') if isinstance(accounts,dict) else accounts
        checks['accounts']='PASS' if isinstance(raw,list) else 'INVALID_RESPONSE'
    if checks['pool_health']=='READ_OK':
        checks['pool_health']='PASS' if view is not None else 'INVALID_RESPONSE'
    if expected_accounts is not None:
        checks['expected_account_count']='UNAVAILABLE' if view is None else ('PASS' if view['total']==expected_accounts else 'COUNT_MISMATCH')
    recovery=isinstance(health,dict) and health.get('media_protocol')=='HF16_MEDIA_RECOVERY_V1'
    checks['media_recovery_contract']='PASS' if recovery else 'NOT_CONFIRMED'
    # The observation counts are not simultaneous leases; different kinds
    # may count the very same account. Never sum them.
    free=None if view is None else {k:min(10,v,configured_limit if configured_limit is not None else 10) for k,v in view['free'].items()}
    contract_ok=all(v=='PASS' for v in checks.values())
    # No actual request is issued; distinguish read-only checks from readiness.
    ready=bool(view and view['free']['text']>0 and view['free']['image']>0 and view['free']['video']>0)
    state='READ_ONLY_PASS' if contract_ok and ready else ('WAITING_OBSERVED_CAPACITY' if contract_ok else 'REVIEW_REQUIRED')
    return {'schema':'CP07_MUSE_READ_ONLY_ACCEPTANCE_V1','observed_at_unix':time.time(),
            'state':state,'checks':checks,'text_effective_max_prompt_bytes':max_bytes,
            'text_safe_retry_advertised':safe_retry,'configured_concurrency':configured_limit,
            'observed_free_upper_bound_by_kind':free,'pool_observation':view,
            'paid_jobs_submitted':0,'production_verified':False,
            'shared_atomic_capacity_verified':False,'remote_generation_verified':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',default=MUSE2API_DEFAULT)
    p.add_argument('--data-home',type=Path,help='Existing Studio data home; read local managed gateway key without displaying it')
    p.add_argument('--expected-accounts',type=int,default=10)
    p.add_argument('--output',type=Path,help='Optional new JSON report file (never overwrite)')
    a=p.parse_args(argv)
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:
        print('PYTHON_3_12_X64_REQUIRED',file=sys.stderr);return 2
    client=None
    try:
        limit=None
        if a.data_home is not None:
            from .muse2api_manager import GatewayManager,LOCAL_URL
            manager=GatewayManager(a.data_home)
            if a.base.rstrip('/')!=LOCAL_URL:raise ValueError('MANAGED_GATEWAY_BASE_REQUIRED')
            token=manager.secret();admin=token;limit=gateway_limit(manager.directory)
        else:
            if not sys.stdin.isatty():raise ValueError('INTERACTIVE_TERMINAL_REQUIRED')
            token=getpass.getpass('Muse2API client key (hidden): ').strip()
            admin=getpass.getpass('Muse2API admin key (Enter if same): ').strip() or token
        client=MuseClient(token,a.base,timeout=5,admin_key=admin)
        report=inspect_gateway(client,configured_limit=limit,expected_accounts=a.expected_accounts)
        out=json.dumps(report,ensure_ascii=True,indent=2,allow_nan=False)
        print(out)
        if a.output is not None:
            with a.output.open('x',encoding='utf-8') as f:f.write(out+'\n')
        return 0 if report['state']=='READ_ONLY_PASS' else 1
    except (Exception,KeyboardInterrupt):
        print('MUSE_READ_ONLY_ACCEPTANCE_SETUP_OR_OUTPUT_FAILED',file=sys.stderr)
        return 2
    finally:
        if client is not None:client.session.close()

if __name__=='__main__':raise SystemExit(main())
