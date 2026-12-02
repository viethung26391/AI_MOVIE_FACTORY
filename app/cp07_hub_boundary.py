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
