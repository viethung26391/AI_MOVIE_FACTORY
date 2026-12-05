"""Draft integration seam, not a Gateway SDK or an active transport.
No HTTP, credentials, filesystem mutation, leases or background processes.
The existing runtime remains the only production path in this candidate.
"""
from typing import Protocol, Mapping, Any

CONTRACT_VERSION = '1.0-draft'
PRODUCTION_ENABLED = False
TOOL_ID = 'ai_movie_factory'  # Proposed name; Hub must issue actual identity.


class HubNotReady(ValueError):
    pass


class OfficialSDKPort(Protocol):
    """Tool-facing semantic port; NOT the proposed HTTP/SDK wire signature.

    The released SDK will implement this boundary via an adapter. Stable keys,
    durable receipts, approved physical roots and provider identity remain
    mandatory. Do not implement account scheduling here.
    """
    def capabilities(self) -> Mapping[str, Any]: ...
    def submit(self, request: Mapping[str, Any]) -> Mapping[str, Any]: ...
    def reconcile(self, idempotency_key: str) -> Mapping[str, Any]: ...
    def deliver(self, job_id: str, destination: Mapping[str, Any]) -> Mapping[str, Any]: ...
    def acknowledge(self, job_id: str, receipt: Mapping[str, Any]) -> Mapping[str, Any]: ...
    def cancel(self, job_id: str) -> Mapping[str, Any]: ...


def select_backend(*, request_hub=False, bound_backend=None):
    """Fail closed while no accepted SDK exists; never silently fall back.

    This pure function is for migration fixtures, not yet the runtime factory.
    An existing job always retains its recorded origin, including UNKNOWN.
    Legacy receipts without a backend field remain on their original route.
    """
    if type(request_hub) is not bool or bound_backend not in (None, 'LEGACY', 'HUB'):
        raise HubNotReady('GATEWAY_BACKEND_INVALID')
    if bound_backend == 'HUB' or request_hub:
        raise HubNotReady('HUB_MEGA03_NOT_ACCEPTED_NO_DISPATCH')
    return 'LEGACY'


# Actual shared SDK contract at the audited Center candidate, not a replacement SDK.
CENTER_SOURCE_COMMIT = '89e5e23b31d7a9d027a70600666a4f9c96cc5a26'
CENTER_CONTRACT_VERSION = '1.1-staging'
CENTER_SDK_VERSION = '1.1-candidate'
CENTER_PROVIDERS = frozenset(('gpt','muse','gemini','flow','claude'))


def inspect_center(client, *, required_providers=('gpt','muse')):
    """Use the actual shared GatewayClient's observation methods only.

    Required providers describe the Tool scope being checked, not new film
    permissions. No dispatch, account assignment, enrollment or data mutation.
    """
    required = frozenset(required_providers)
    if not required or not required <= CENTER_PROVIDERS:
        raise HubNotReady('CENTER_PROVIDER_SCOPE_INVALID')
    try:
        result = client.inspect()
        health, caps = result['health'], result['capabilities']
        if (health.get('tool_id') != TOOL_ID or
            health.get('contract_version') != CONTRACT_VERSION or
            health.get('mode') != 'PREFLIGHT_ONLY' or
            health.get('live_ready') is not False or
            caps.get('contract_version') != CONTRACT_VERSION or
            caps.get('live_ready') is not False or
            caps.get('capacity_basis') != 'REGISTRY_CONFIGURATION_ONLY'):
            raise HubNotReady('CENTER_IDENTITY_OR_CONTRACT_MISMATCH')
        providers = caps['providers']
        if not isinstance(providers,dict) or not required <= set(providers) <= CENTER_PROVIDERS:
            raise HubNotReady('CENTER_PROVIDER_SCOPE_MISMATCH')
        for name, info in providers.items():
            if (not isinstance(info,dict) or
                any(info.get(k) is not False for k in ('verified','enabled','live_ready'))):
                raise HubNotReady('CENTER_CAPABILITY_REQUIRES_NEW_ACCEPTANCE')
        contract = client.contract()
        if (contract.get('contract_version') != CENTER_CONTRACT_VERSION or
            contract.get('sdk_version') != CENTER_SDK_VERSION or
            any(contract.get(k) is not False for k in ('dispatch_enabled','production_ready',
                'conversation_execution_verified','provider_results_verified','root_scoped_ack_verified'))):
            raise HubNotReady('CENTER_CONTRACT_REQUIRES_NEW_ACCEPTANCE')
        monitor = client.monitor()
        if (monitor.get('tool_id') != TOOL_ID or
            monitor.get('contract_version') != CENTER_CONTRACT_VERSION or
            monitor.get('production_ready') is not False or monitor.get('dispatch_enabled') is not False or
            monitor.get('hub_status') not in ('ONLINE','DEGRADED') or
            not isinstance(monitor.get('providers'),dict) or set(monitor['providers']) != set(providers)):
            raise HubNotReady('CENTER_MONITOR_SCOPE_OR_CONTRACT_MISMATCH')
        # Deliberately exclude raw server fields, provider IDs, secrets, job
        # counts and configured capacity. None is not a verified zero.
        return {'connection':'PREFLIGHT_VERIFIED','tool_id':TOOL_ID,
                'contract_version':CENTER_CONTRACT_VERSION,
                'sdk_version':CENTER_SDK_VERSION,
                'hub_status':monitor['hub_status'],
                'provider_scopes':sorted(providers),
                'provider_execution':'NOT_VERIFIED',
                'production_ready':False,'dispatch_enabled':False}
    except HubNotReady:
        raise
    except Exception:
        raise HubNotReady('CENTER_PREFLIGHT_FAILED') from None
