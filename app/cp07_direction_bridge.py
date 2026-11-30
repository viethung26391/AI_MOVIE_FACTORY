"""P4B: explicitly injected Unified Router at the real DirectionJournal boundary.

Only new journal inputs can enter the pilot. Existing inputs remain on their
original route. Studio does not construct this bridge yet; full project cutover
and lower-level gateway reconciliation are separate acceptance gates.
"""
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest
from .cp07_production_policy import normalize
from .cp07_legacy_receipts import route_path, read_route


def bind_direction(folder, ctx, rows, bridge):
    """Caller holds DirectionJournal's existing input lock."""
    marker = Path(folder)/'cp07_direction_owner.json'
    if bridge is None:
        if marker.exists():
            raise RouteError('UNIFIED_DIRECTION_OWNER_NO_LEGACY_SEND')
        return
    binding = bridge.binding(ctx)
    if marker.exists():
        old=link.load(marker)
        if old!=binding:
            from .cp07_series_direction import completed_binding_matches
            if not (rows and rows[-1]['state']=='PASS' and completed_binding_matches(old,binding)):
                raise RouteError('DIRECTION_POLICY_CHANGED_RECONCILE')
            # Keep original evidence binding and response intact. Only reuse
            # a completed plan with identical creative projection/Shot lock.
            # Never authorize a new send under a changed source.
    else:
        if rows:
            raise RouteError('LEGACY_DIRECTION_HISTORY_REQUIRES_RECONCILIATION')
        link.save(marker,binding)


class DirectionEndpointRouter:
    router_version = 'CP07_FIX02_P4B'
    account = None
    model = 'unified-text'
    effort = 'provider-managed'

    def __init__(self, home, project_id, endpoints, *, mode, enabled_providers=None, priority=None, series=None):
        self.home = Path(home)
        self.core = UnifiedTextRouter(home,project_id,endpoints)
        self.pid = project_id
        self.policy = normalize(mode,enabled_providers=enabled_providers,priority=priority)
        self.mode = mode
        self.last_provider = None
        self.series=series
        if series is not None:
            from .cp07_series_direction import SeriesDirection
            if not isinstance(series,SeriesDirection) or series.pid!=self.pid or series.home!=self.home.resolve():
                raise RouteError('SERIES_DIRECTION_SCOPE')

    def binding(self,ctx):
        if ctx['project_id'] != self.pid:
            raise RouteError('DIRECTION_PROJECT_MISMATCH')
        sha = ctx['input_sha256']
        if not isinstance(sha,str) or not link.SHA.fullmatch(sha):
            raise RouteError('INVALID_DIRECTION_INPUT_HASH')
        if digest({k:v for k,v in ctx.items() if k!='input_sha256'}) != sha:
            raise RouteError('DIRECTION_INPUT_HASH_MISMATCH')
        owner={'schema':'CP07_DIRECTION_OWNER_V1','project_id':self.pid,
                'input_sha256':sha,'policy':self.policy}
        if self.series is not None:owner['series_binding']=self.series.binding(ctx)
        return owner

    def run_attempt(self,task,payload,instruction,*,new_attempt,stop=None):
        ctx=payload['direction_input']
        binding=self.binding(ctx)
        if self.series is not None:
            marker=self.home/'hf16'/self.pid/ctx['shot_id']/ctx['input_sha256']/'cp07_direction_owner.json'
            if not marker.is_file() or link.load(marker)!=binding:
                raise RouteError('SERIES_DIRECTION_JOURNAL_BINDING_CHANGED')
        attempt=payload['attempt']
        if type(attempt) is not int or not 0<=attempt<=5 or task!=('SHOT_DIRECTION' if attempt==0 else 'DIRECTION_FIX'):
            raise RouteError('INVALID_DIRECTION_ATTEMPT')
        task_id='DIR_'+ctx['input_sha256']+'_'+str(attempt)
        receipt=self.core.root/(task_id+'.json')
        old=route_path(self.home,self.pid,task,payload,instruction)
        old.parent.mkdir(parents=True,exist_ok=True)
        owner=old.with_suffix('.unified-owner')
        identity={'schema':'CP07_DIRECTION_ROUTE_OWNER_V1','task_id':task_id,
                  'payload_sha256':digest({'task':task,'context':payload,'instruction':instruction})}
        # The legacy Router takes this exact lock before looking at its receipt.
        # Hold it across the new core's durable claim and execution.
        with FileLock(str(old)+'.lock',timeout=0):
            if old.exists():
                if self.series is not None:raise RouteError('SERIES_DIRECTION_LEGACY_RECONCILE')
                rec=read_route(old)
                if owner.exists():
                    raise RouteError('CONFLICTING_LEGACY_AND_UNIFIED_OWNER')
                if rec['state']=='REFUSED':
                    from .hf16_ai_router import MuseRefused
                    raise MuseRefused(rec['job_id'],rec['response'])
                if rec['state']!='COMPLETED':
                    raise RouteError('LEGACY_DIRECTION_PENDING_RECONCILE')
                if rec['provider'] not in self.policy['enabled_providers']:
                    raise RouteError('CACHED_PROVIDER_NOT_ALLOWED')
                self.last_provider=rec['provider']
                return rec['result']
            outbound=payload;guard=None;partition_owned=False
            if self.series is not None:
                sb=binding['series_binding']
                try:
                    outbound=self.series.enrich(task,payload,instruction,sb)
                except RouteError as ex:
                    if not self.series.automatic_partition or str(ex)!='SERIES_MEMORY_MANDATORY_TOO_LARGE':
                        raise
                    # Claim the advisory route under the same legacy lock BEFORE
                    # any paid stage. Stable across process restarts. The final
                    # send still has its own original owner/receipt guard.
                    pm=old.with_suffix('.series-partition-owner')
                    pi={'schema':'CP07_DIRECTION_PARTITION_OWNER_V1','task_id':task_id,
                        'payload_sha256':identity['payload_sha256'],'series_binding_sha256':digest(sb)}
                    if pm.exists():
                        if link.load(pm)!=pi:raise RouteError('SERIES_PARTITION_OWNER_MISMATCH')
                        if owner.exists() and not receipt.exists():
                            raise RouteError('DIRECTION_CLAIM_INCOMPLETE_NO_RESEND')
                        if receipt.exists() and not owner.exists():
                            raise RouteError('DIRECTION_HISTORY_UNBOUND_NO_RESEND')
                    else:
                        if not new_attempt or owner.exists() or receipt.exists():
                            raise RouteError('SERIES_PARTITION_HISTORY_UNBOUND_NO_RESEND')
                        link.save(pm,pi)
                    partition_owned=True
                    outbound=self.series.enrich_partition(self.core,task,payload,instruction,sb,self.policy,stop=stop)
                    from .cp07_series_advice import check_stop
                    check_stop(stop)
                identity['series_payload_sha256']=digest(outbound)
                guard=lambda:self.series.assert_current(ctx,sb)
            if owner.exists():
                if link.load(owner)!=identity:
                    raise RouteError('DIRECTION_ROUTE_OWNER_MISMATCH')
                if not receipt.exists():
                    raise RouteError('DIRECTION_CLAIM_INCOMPLETE_NO_RESEND')
            else:
                if (not new_attempt and not partition_owned) or receipt.exists():
                    raise RouteError('DIRECTION_HISTORY_UNBOUND_NO_RESEND')
                link.save(owner,identity)
            value=self.core.run(task_id,task,outbound,instruction,mode=self.mode,
                                enabled_providers=self.policy['enabled_providers'],
                                priority=self.policy['priority'],preflight=guard)
            if guard is not None:guard()
            self.last_provider=link.load(receipt)['provider']
            return value
