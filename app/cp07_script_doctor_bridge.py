"""P4C1 — explicit injected Script Doctor endpoint for immutable snapshots.

Only the review boundary is integrated. No Studio activation or screenplay
mutation. Existing completed reports remain historical advisory evidence.
This does not certify absence of pre-upgrade orphan gateway jobs.
"""
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest
from .cp07_production_policy import normalize


def claim_review(home,snap,client):
    """Called only inside the shared snapshot lock and before any new AI call."""
    from .hf16_screenplay_review import report_path, v86_report_path
    path=report_path(home,snap)
    marker=path.with_suffix('.review-owner.json')
    if client is None:
        raise RouteError('SCRIPT_DOCTOR_CLIENT_REQUIRED')
    unified=isinstance(client,ScriptDoctorEndpoint)
    binding=client.binding(snap) if unified else {'schema':'CP07_SCRIPT_DOCTOR_OWNER_V1','owner':'LEGACY','snapshot_sha256':digest(snap)}
    if marker.exists():
        if link.load(marker)!=binding:
            raise RouteError('SCRIPT_DOCTOR_OWNER_OR_POLICY_CHANGED_NO_RESEND')
    else:
        if unified and (path.exists() or v86_report_path(home,snap).exists()):
            raise RouteError('SCRIPT_DOCTOR_LEGACY_HISTORY_REQUIRES_RECONCILIATION')
        link.save(marker,binding)


class ScriptDoctorEndpoint:
    """Use exactly one policy and immutable snapshot per review task."""
    def __init__(self,home,project_id,endpoints,*,mode,enabled_providers=None,priority=None):
        self.home=Path(home)
        self.core=UnifiedTextRouter(home,project_id,endpoints)
        self.pid=project_id
        self.policy=normalize(mode,enabled_providers=enabled_providers,priority=priority)
        self.last_provider=None

    def binding(self,snap):
        if snap['identity']['project_id']!=self.pid:
            raise RouteError('SCRIPT_DOCTOR_PROJECT_MISMATCH')
        if not isinstance(snap.get('screenplay'),str) or link.sha(snap['screenplay'].encode('utf-8'))!=snap.get('script_sha256'):
            raise RouteError('SCRIPT_DOCTOR_SCRIPT_HASH_MISMATCH')
        return {'schema':'CP07_SCRIPT_DOCTOR_OWNER_V1','owner':'UNIFIED',
                'snapshot_sha256':digest(snap),'policy':self.policy}

    def run(self,task,context,instruction):
        if task!='SCRIPT_DOCTOR':
            raise RouteError('SCRIPT_DOCTOR_TASK_ONLY')
        snap={k:context[k] for k in ('identity','script_sha256','plan','screenplay')}
        binding=self.binding(snap)
        key=binding['snapshot_sha256']
        if key!=context.get('snapshot_sha256'):
            raise RouteError('SCRIPT_DOCTOR_SNAPSHOT_HASH_MISMATCH')
        from .hf16_screenplay_review import report_path
        marker=report_path(self.home,snap).with_suffix('.review-owner.json')
        if not marker.is_file() or link.load(marker)!=binding:
            raise RouteError('SCRIPT_DOCTOR_OWNER_REQUIRED')
        task_id='DOCTOR_'+key
        receipt=self.core.root/(task_id+'.json')
        dispatch=marker.with_suffix('.dispatch.json')
        identity={'task_id':task_id,'payload_sha256':digest({'task':task,'context':context,'instruction':instruction})}
        if dispatch.exists():
            if link.load(dispatch)!=identity or not receipt.exists():
                raise RouteError('SCRIPT_DOCTOR_DISPATCH_UNRESOLVED_NO_RESEND')
        elif receipt.exists():
            raise RouteError('SCRIPT_DOCTOR_ORPHAN_RECEIPT_NO_RESEND')
        else:
            link.save(dispatch,identity)
        value=self.core.run(task_id,task,context,instruction,mode=self.policy['mode'],
                            enabled_providers=self.policy['enabled_providers'],
                            priority=self.policy['priority'])
        self.last_provider=link.load(self.core.root/(task_id+'.json'))['provider']
        return value
