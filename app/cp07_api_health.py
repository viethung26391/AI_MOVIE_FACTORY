"""Explicit single-key paid smoke check. No film input, no automatic retry."""
import json
import uuid
from .cp07_api_pool import PROBE_PROJECT,need
from .cp07_pool_endpoint import actual_usage
from .cp07_unified_router import digest,require_id
from .ai_provider_adapters import (ClaudeHttpTransport,GeminiHttpTransport,
    ClaudeTextAdapter,GeminiTextAdapter,ConfirmedApiRejection)

CONTEXT={'instruction':'Return exactly one JSON object with health equal to the string OK. No other work.'}

def check_connection(service,cid,*,expected_revision,expected_binding):
    require_id(cid)
    vault=service.vault
    # Lock only through reservation and claim; never hold across HTTP.
    with vault._lock():
        obj=vault._read();vault._revision(obj,expected_revision)
        pool=service._open_locked()
        need(pool.binding()==expected_binding,'POOL_BINDING_CONFLICT')
        row=obj['connections'].get(cid)
        need(row is not None and row['metadata']['enabled'],'POOL_PROBE_ENABLE_FIRST')
        m=row['metadata'];provider=m['provider'];model=m['model_id'];mode=provider+' + MUSE'
        from .cp07_credit_guard import require_direct_send
        require_direct_send(provider,'TEXT')
        limit=min(1024,m['max_output_tokens']);tid='HEALTH_'+uuid.uuid4().hex.upper()
        ph=digest({'task':'TEXT','context':CONTEXT})
        estimate=len(json.dumps({'task':'TEXT','context':CONTEXT},ensure_ascii=False).encode())+limit
        if provider=='CLAUDE':
            transport=ClaudeHttpTransport(row['key'],base_url=m['base_url'],max_tokens=limit,timeout=30)
            adapter_type=ClaudeTextAdapter
        else:
            transport=GeminiHttpTransport(row['key'],max_output_tokens=limit,timeout=30)
            adapter_type=GeminiTextAdapter
        try:
            lease=pool.reserve(PROBE_PROJECT,tid,'TEXT',ph,provider=provider,model_id=model,
                               reserved_tokens=estimate,mode=mode,_probe_connection=cid)
            need(lease is not None,'POOL_PROBE_NOT_ADMISSIBLE')
            lid=lease['lease_id']
            try:pool.transition(lid,'SEND_CLAIMED')
            except Exception:
                pool.transition(lid,'CANCELLED');raise
        except BaseException:
            transport.session.close();raise
    try:
        adapter=adapter_type(service.home,PROBE_PROJECT,model=model,policy=mode,transport=transport)
        try:
            result=adapter.generate_json('TEXT',CONTEXT,request_id=tid,attempt_id=lid,connection_id=cid)
        except ConfirmedApiRejection as ex:
            pool.reject(lid,ex.evidence)
            return {'state':ex.evidence.code,'connection_id':cid}
        except BaseException:
            pool.transition(lid,'UNKNOWN')
            # Don't claim the endpoint is healthy after an unresolved check.
            # UNKNOWN retains the slot and disallows another probe of this key.
            return {'state':'UNKNOWN','connection_id':cid}
        passed=result.get('health')=='OK' and not set(result)-{'health','_usage'}
        pool.finish_probe(lid,passed=passed,actual_tokens=actual_usage(provider,result))
        state=pool.snapshot()['connections'][cid]['state']
        return {'state':state if passed else 'PROBE_RESPONSE_INVALID','connection_id':cid}
    finally:transport.session.close()
