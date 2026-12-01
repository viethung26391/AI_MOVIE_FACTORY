"""MEGA05 FIX02: media production preflight for bound CP07 runtime.
Read-only verification is not proof of generation. Real lease/session renewal
remains Gateway-owned; no fake checkbox or provider permission mutation.
"""
from .cp07_muse_live_acceptance import inspect_gateway
from .cp07_unified_router import RouteError

def preflight(client,capacity):
    report=inspect_gateway(client,configured_limit=capacity)
    if report['state']=='REVIEW_REQUIRED' or not report['pool_observation']:
        failed=','.join(k for k,v in report['checks'].items() if v!='PASS')
        raise RouteError('MUSE_PREFLIGHT_REQUIRED · '+(failed or 'pool_observation')+' · Không gửi Job mới')
    # Busy or unavailable accounts are handled by the existing cooperative
    # wait loop. No positive stale snapshot is used for a future admission.
    return report
