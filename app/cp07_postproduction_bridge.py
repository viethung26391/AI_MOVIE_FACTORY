"""P4C3A: actual music spotting and gain boundaries, explicit isolated pilot.

Media is handled by the original Muse transport only. Text AI sees the
existing planning/evidence context, never receives the media attachment.
No change to EDL/QC authority, no release permission, no Studio cutover.
"""
from contextlib import contextmanager
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .media import file_sha256
from .cp07_unified_router import UnifiedTextRouter,RouteError,digest,require_id
from .cp07_production_policy import normalize
from .cp07_screenplay_collaboration import dispatch_stage


class PostEndpoint:
    def __init__(self,home,project_id,endpoints,*,mode,enabled_providers=None,priority=None,internal_preview=False):
        self.home=Path(home).resolve()
        self.pid=require_id(project_id)
        self.core=UnifiedTextRouter(self.home,self.pid,endpoints)
        self.policy=normalize(mode,enabled_providers=enabled_providers,priority=priority)
        self.internal_preview=internal_preview is True


class BoundPostClient:
    def __init__(self,endpoint,root,base_id):
        self.endpoint=endpoint
        self.core=endpoint.core
        self.policy=endpoint.policy
        self.root=root
        self.base_id=base_id
        self.last_provider=None

    def check(self):
        # Readiness is checked at each unified dispatch, not by a paid probe.
        return None

    def run(self,task,context,instruction):
        if task not in ('MUSIC_SPOTTING','MIX_GAIN'):
            raise RouteError('POST_TEXT_TASK_NOT_ALLOWED')
        value,provider=dispatch_stage(self,self.root,self.base_id,task,task,context,instruction)
        self.last_provider=provider
        return value


class BoundMuseMusic:
    """One exact media request in the pilot; completed artifacts are reusable."""
    def __init__(self,media,root,rec):
        self.media=media
        self.root=root
        self.rec=rec
        self.notify=lambda _:None

    def check(self):
        self.media.notify=self.notify
        return self.media.check()

    def _verify(self,artifacts):
        if not isinstance(artifacts,list) or not artifacts:
            raise RouteError('MUSIC_ARTIFACTS_MISSING')
        for a in artifacts:
            p=Path(a['path']).resolve()
            if self.root not in p.parents or not p.is_file() or file_sha256(p)!=a.get('sha256'):
                raise RouteError('MUSIC_ARTIFACT_HASH_NO_RESEND')

    def run(self,path,prompt,mode,folder):
        if mode!='MUSIC' or Path(folder).resolve()!=self.root or Path(path).resolve()!=Path(self.rec['picture']).resolve():
            raise RouteError('POST_MUSE_MUSIC_ONLY')
        sha=file_sha256(path)
        if sha!=self.rec['sha256']:
            raise RouteError('POST_PICTURE_CHANGED')
        receipt=self.root/'cp07_music_media.json'
        identity=digest({'picture_sha256':sha,'prompt':prompt,'mode':mode})
        if receipt.exists():
            prior=link.load(receipt)
            if prior.get('identity')!=identity or prior.get('state')!='COMPLETED':
                raise RouteError('MUSIC_MEDIA_UNRESOLVED_NO_RESEND')
            self._verify(prior['artifacts'])
            if digest({'text':prior['text'],'artifacts':prior['artifacts']})!=prior.get('result_sha256'):
                raise RouteError('MUSIC_MEDIA_RESULT_HASH_NO_RESEND')
            return prior['text'],prior['artifacts']
        link.save(receipt,{'identity':identity,'state':'SEND_CLAIMED','provider':'MUSE'})
        text,artifacts=self.media.run(path,prompt,mode,folder)
        self._verify(artifacts)
        if file_sha256(path)!=sha:
            raise RouteError('POST_PICTURE_CHANGED')
        value={'text':text,'artifacts':artifacts}
        link.save(receipt,dict(value,identity=identity,state='COMPLETED',provider='MUSE',result_sha256=digest(value)))
        return text,artifacts


@contextmanager
def post_scope(rec,root,client,media):
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True)
    marker=root/'cp07_post_owner.json'
    unified=isinstance(client,PostEndpoint)
    with FileLock(str(root/'cp07_post.lock'),timeout=0):
        if not unified:
            if marker.exists():
                raise RouteError('POST_UNIFIED_OWNER_NO_LEGACY_SEND')
            yield client,media
            return
        sha=rec['sha256']
        if not isinstance(sha,str) or not link.SHA.fullmatch(sha) or file_sha256(rec['picture'])!=sha:
            raise RouteError('POST_PICTURE_CHANGED')
        if root!=client.home/'hf16'/client.pid/'post_pilot'/sha:
            raise RouteError('POST_PILOT_SCOPE_REQUIRED')
        if type(rec['duration_ms']) is not int or rec['duration_ms']<=0:
            raise RouteError('POST_DURATION_INVALID')
        identity=digest({'project_id':client.pid,'picture_sha256':sha,'duration_ms':rec['duration_ms'],'plan':rec['plan']})
        base_id='POST_'+identity
        binding={'schema':'CP07_POST_OWNER_V1','identity':identity,'policy':client.policy,
                 'internal_preview':client.internal_preview}
        if marker.exists():
            if link.load(marker)!=binding:
                raise RouteError('POST_OWNER_OR_POLICY_CHANGED_NO_RESEND')
        else:
            if any(p.name!='cp07_post.lock' for p in root.iterdir()) or any(client.core.root.glob(base_id+'_*.json')):
                raise RouteError('POST_EXISTING_ARTIFACTS_RECONCILE')
            link.save(marker,binding)
        yield BoundPostClient(client,root,base_id),BoundMuseMusic(media,root,rec)
