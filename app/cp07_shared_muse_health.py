"""Shared authenticated Muse health reader, NOT a second resource pool.

Only existing local gateway GET endpoints are used, with a forked session.
No raw credentials or account payloads are retained. No account lease, test,
session renewal, retry or media submission is performed by this service.
"""
from copy import deepcopy
from threading import Lock
import time
from .providers import MuseClient
from .cp07_scene_pool import observe,KINDS
from .cp07_unified_router import RouteError

class SharedMuseHealth:
    def __init__(self,client):
        if not isinstance(client,MuseClient):raise RouteError('SHARED_MUSE_CLIENT_REQUIRED')
        self._client=client
        self.base=client.base
        self._lock=Lock()
        self._latest=None

    def verify_client(self,client):
        if not isinstance(client,MuseClient) or client.base!=self.base:
            raise RouteError('SHARED_MUSE_GATEWAY_MISMATCH')

    def refresh(self):
        # Serialize observations, not generation. Never reuse a positive
        # result for another readiness decision after a failed refresh.
        with self._lock:
            view=None
            try:
                self.verify_client(self._client)
                cl=self._client.fork()
                try:
                    if cl is self._client:raise RouteError('SHARED_MUSE_SESSION_REQUIRED')
                    self.verify_client(cl)
                    cl.timeout=5
                    accounts=cl.accounts()
                    health=cl.pool_health()
                    view=observe(accounts,health)
                finally:
                    if cl is not self._client:cl.session.close()
            except Exception:
                view=None
            self._latest={'schema':'CP07_SHARED_MUSE_HEALTH_V1',
                          'observed_at_unix':time.time(),
                          'state':'OBSERVED' if view is not None else 'UNAVAILABLE',
                          'observation':view}
            return deepcopy(self._latest)

    def latest(self):
        """Display only. Never use this possibly stale data for admission."""
        with self._lock:return deepcopy(self._latest)

    def ready(self,kind):
        if kind not in KINDS:raise RouteError('SHARED_MUSE_KIND')
        view=self.refresh()['observation']
        return bool(view is not None and view['free'][kind]>0)

def legacy_view(view):
    """Existing R8 wait-state interface derived from the same observation."""
    if view is None:return None
    return {'eligible':{k:sum(k in a['eligible_kinds'] for a in view['accounts']) for k in KINDS},
            'busy':view['busy'],'total':view['total']}
