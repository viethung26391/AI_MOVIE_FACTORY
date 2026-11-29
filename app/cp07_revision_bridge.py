"""P4C2A: explicit unified endpoint for pre-production revision candidates.

Existing Studio still uses the legacy path. The shared intent lock/owner
applies to this version of create(), not old running binaries or other APIs.
No automatic collaboration, approval, application or old-job migration.
"""
from contextlib import contextmanager
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import UnifiedTextRouter, RouteError, digest, require_id
from .cp07_production_policy import normalize


class RevisionEndpoint:
    def __init__(self,home,project_id,endpoints,*,mode,enabled_providers=None,priority=None,collaboration_level='FAST'):
        self.home=Path(home).resolve()
        self.pid=require_id(project_id)
        self.core=UnifiedTextRouter(self.home,self.pid,endpoints)
        self.policy=normalize(mode,enabled_providers=enabled_providers,priority=priority)
        if collaboration_level not in ('FAST','PRO','CINEMA MAX'):raise RouteError('INVALID_REVISION_COLLABORATION_LEVEL')
        self.collaboration_level=collaboration_level


class BoundRevisionClient:
    def __init__(self,endpoint,key,marker,parent):
        self.endpoint=endpoint
        self.key=key
        self.marker=marker
        self.parent=parent
        self.last_provider=None

    def consult(self,context):
        from .cp07_revision_collaboration import consult_revision
        return consult_revision(self,context)

    def run(self,task,context,instruction):
        if task not in ('SCREENPLAY_REVISION','FACT_AUDIT'):
            raise RouteError('REVISION_TASK_NOT_SUPPORTED')
        if task=='SCREENPLAY_REVISION' and (context.get('parent_sha256')!=self.parent or
            digest(context.get('snapshot'))!=self.parent):
            raise RouteError('REVISION_SNAPSHOT_MISMATCH')
        if task=='FACT_AUDIT' and self.last_provider is None:
            raise RouteError('REVISION_RESULT_REQUIRED_BEFORE_AUDIT')
        task_id='REV_'+self.key+('_CREATE' if task=='SCREENPLAY_REVISION' else '_AUDIT')
        core=self.endpoint.core
        receipt=core.root/(task_id+'.json')
        dispatch=self.marker.with_name(task_id+'.dispatch.json')
        identity={'task_id':task_id,'payload_sha256':digest({'task':task,'context':context,'instruction':instruction})}
        if dispatch.exists():
            if link.load(dispatch)!=identity or not receipt.exists():
                raise RouteError('REVISION_DISPATCH_UNRESOLVED_NO_RESEND')
        elif receipt.exists():
            raise RouteError('REVISION_ORPHAN_RECEIPT_NO_RESEND')
        else:
            link.save(dispatch,identity)
        policy=self.endpoint.policy
        value=core.run(task_id,task,context,instruction,mode=policy['mode'],
                       enabled_providers=policy['enabled_providers'],priority=policy['priority'])
        if task=='SCREENPLAY_REVISION':
            self.last_provider=link.load(receipt)['provider']
        return value


@contextmanager
def revision_scope(home,pid,snap,report,indices,note,client,collaboration):
    home=Path(home).resolve()
    root=home/'hf16'/require_id(pid)/'revision_intents'
    root.mkdir(parents=True,exist_ok=True)
    parent=digest(snap)
    key=digest({'snapshot_sha256':parent,'report':report,'indices':indices,'note':note})
    marker=root/(key+'.json')
    unified=isinstance(client,RevisionEndpoint)
    if unified:
        if client.pid!=pid or client.home!=home:
            raise RouteError('REVISION_PROJECT_MISMATCH')
        if collaboration is not None:
            raise RouteError('UNIFIED_REVISION_COLLABORATION_NOT_WIRED')
    binding={'schema':'CP07_REVISION_INTENT_V1','intent':key,'snapshot_sha256':parent,
             'owner':'UNIFIED' if unified else 'LEGACY'}
    if unified:
        binding['policy']=client.policy
        if client.collaboration_level!='FAST':binding['collaboration_level']=client.collaboration_level
    with FileLock(str(marker)+'.lock',timeout=0):
        if marker.exists():
            if link.load(marker)!=binding:
                raise RouteError('REVISION_OWNER_OR_POLICY_CHANGED_NO_RESEND')
        else:
            if unified:
                # Existing candidates cannot be mapped to a historical intent
                # with certainty. Retain them and refuse pilot takeover.
                for p in (home/'hf16'/pid/'revisions').glob('*/candidate.json'):
                    rec=link.load(p)
                    if rec.get('parent_sha256')==parent:
                        raise RouteError('REVISION_LEGACY_HISTORY_REQUIRES_RECONCILIATION')
            link.save(marker,binding)
        yield BoundRevisionClient(client,key,marker,parent) if unified else client
