"""Movie Engine media boundary, candidate. Delegates to official Center SDK.
No gateway credentials, scheduling, direct provider fallback or implicit sends.
The caller supplies a project-scoped Muse client and physical media root.
"""
from __future__ import annotations
import hashlib
import json
import re
import os
import tempfile
from pathlib import Path
from contextlib import closing
import sqlite3
from filelock import FileLock


class CenterMediaBlocked(RuntimeError):
    pass


def require(ok, code):
    if not ok:
        raise CenterMediaBlocked(code)


def digest(p):
    with Path(p).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def inside(root, path, *, exists=True):
    path = Path(path)
    require(path.is_absolute(), 'ABSOLUTE_MEDIA_PATH_REQUIRED')
    require(path.is_relative_to(root), 'MEDIA_OUTSIDE_PROJECT')
    for p in (path, *path.parents):
        require(not p.is_symlink() and not (p.exists() and getattr(p.lstat(), 'st_file_attributes', 0) & 1024), 'MEDIA_REPARSE_DENIED')
        if p == root:
            break
    require(path.resolve(strict=exists).is_relative_to(root), 'MEDIA_OUTSIDE_PROJECT')
    return path


MIMES = {'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp',
         '.gif':'image/gif','.webm':'video/webm','.mp4':'video/mp4','.mov':'video/quicktime','.wav':'audio/wav','.mp3':'audio/mpeg',
         '.txt':'text/plain','.json':'application/json','.csv':'text/csv','.pdf':'application/pdf',
         '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
         '.xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','.zip':'application/zip'}
STATES={'QUEUED':'started','RESERVED':'started','RUNNING':'started','SUCCEEDED':'completed',
        'FAILED':'failed','CANCELLED':'failed','UNKNOWN':'UNKNOWN'}
EXTENSIONS={'image':{'.png','.jpg','.jpeg','.webp','.gif'},'video':{'.mp4','.webm'}}


def artifact_suffix(asset, kind, *, job=None):
    require(isinstance(asset,str) and kind in EXTENSIONS,'CENTER_ASSET_ID')
    m=re.fullmatch(r'center:([a-f0-9]{32}):(image|video):([a-z0-9]+)',asset)
    require(m is not None and m[2]==kind and '.'+m[3] in EXTENSIONS[kind],'CENTER_ASSET_ID')
    require(job is None or m[1]==job,'CENTER_ASSET_JOB_MISMATCH')
    return '.'+m[3]


def engine_download_suffix(client, project, local_job, remote_job, asset, kind, *, center_only=False):
    """Choose the format before R8 creates the path. Never route a Center
    artifact through a legacy client, or a legacy artifact through Center.
    """
    require(kind in EXTENSIONS,'CENTER_MEDIA_KIND')
    is_center=isinstance(client,MovieCenterMedia)
    if is_center:
        require(client.project==project,'CENTER_PROJECT_SCOPE')
        client.assert_owned_job(local_job,remote_job,kind)
        return artifact_suffix(asset,kind,job=remote_job)
    require(not center_only and not (isinstance(asset,str) and asset.startswith('center:')),
            'CENTER_DOWNLOAD_REQUIRES_SCOPED_CLIENT')
    return '.mp4' if kind=='video' else '.png'



def canonical_center_project(project):
    """Map the Store's uppercase native ID without renaming any local data.
    Lowercase mov_<hex> is reserved as the wire representation of a native ID.
    Other canonical identifiers remain usable for isolated SDK fixtures.
    """
    require(isinstance(project,str),'CENTER_PROJECT_ID')
    if re.fullmatch(r'MOV_[0-9A-F]{10}',project):return project.lower()
    require(re.fullmatch(r'[a-z0-9_.-]{1,96}',project) is not None and project not in ('.','..')
            and not re.fullmatch(r'mov_[0-9a-f]{10}',project),'CENTER_PROJECT_ID')
    return project


class MovieCenterMedia:
    """Maps existing local job IDs to SDK task IDs; SDK owns durable receipt journal.
    Instantiate only for an explicitly selected Center project. Legacy jobs are
    not imported or replayed. This port does not implement legacy account APIs.
    """
    def __init__(self, client, root, *, project, image_options_by_size=None):
        self.root=Path(root).resolve(strict=True)
        wire_project=canonical_center_project(project)
        require(self.root.is_dir() and client.tool=='movie' and client.project==wire_project and Path(client.root).resolve()==self.root, 'CENTER_PROJECT_SCOPE')
        self.client=client
        self.project=project
        self.center_project=wire_project
        self.db=inside(self.root,Path(client.db))
        from copy import deepcopy
        require(image_options_by_size is None or (isinstance(image_options_by_size,dict)
            and all(isinstance(k,str) and isinstance(v,dict) and v for k,v in image_options_by_size.items())),
            'CENTER_IMAGE_OPTIONS_MAPPING_INVALID')
        self.image_options_by_size=deepcopy(image_options_by_size or {})

    @classmethod
    def from_center(cls, center, root, *, project, image_options_by_size=None):
        """Consume the installed Center SDK; never enroll a project or use admin keys."""
        wire=canonical_center_project(project)
        root=Path(root).resolve(strict=True)
        require(root.is_dir(),'CENTER_PROJECT_ROOT_REQUIRED')
        info=center.discover()
        require(isinstance(info,dict) and info.get('tool')=='movie' and
                info.get('center')=='http://127.0.0.1:18702' and
                info.get('paid_api_enabled') is False,'CENTER_PRIMARY_MOVIE_SCOPE')
        muse=info.get('providers',{}).get('muse',{})
        require(muse.get('granted') is True and muse.get('production') is True,'CENTER_MUSE_PRODUCTION_UNVERIFIED')
        sdk=center.muse(wire,root)
        require(getattr(sdk.client,'base',None)=='http://127.0.0.1:18702','CENTER_PRIMARY_REQUIRED')
        port=cls(sdk,root,project=project,image_options_by_size=image_options_by_size)
        port.capability()
        inventory=sdk.client.media_uploads(wire)
        require(inventory.get('project')==wire and isinstance(inventory.get('uploads'),list),'CENTER_PROJECT_GRANT_UNVERIFIED')
        return port

    @staticmethod
    def task_id(key):
        require(isinstance(key,str) and re.fullmatch(r'J_[0-9A-F]{12}',key) is not None,'LOCAL_JOB_ID_REQUIRED')
        return 'engine-'+key.lower()

    def _row(self, field, value):
        require(field in ('task','job'),'INVALID_LOOKUP')
        # Read-only query of the *existing SDK* journal. Do not create a second job queue.
        with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True,timeout=10)) as c:
            c.row_factory=sqlite3.Row
            owner=c.execute('SELECT tool,project FROM ownership WHERE id=1').fetchone()
            require(owner is not None and tuple(owner)==('movie',self.center_project),'CENTER_JOURNAL_SCOPE')
            row=c.execute('SELECT task,job,request,state FROM receipts WHERE '+field+'=?',(value,)).fetchone()
            return dict(row) if row else None

    def assert_owned_job(self, key, job, kind):
        task=self.task_id(key)
        require(kind in EXTENSIONS and isinstance(job,str) and re.fullmatch('[a-f0-9]{32}',job),'CENTER_JOB_ID')
        row=self._row('task',task)
        require(row is not None and row['job']==job,'CENTER_LOCAL_JOB_MISMATCH')
        require(json.loads(row['request']).get('operation')==kind,'CENTER_JOB_KIND_MISMATCH')
        return task

    def capability(self):
        d=self.client.capability()
        require(d.get('scope')=='MUSE_ONLY' and d.get('paid_api_enabled') is False,'CENTER_CAPABILITY_SCOPE')
        return d

    def _normalize(self, d, task, kind):
        require(isinstance(d,dict) and d.get('tool')=='movie' and d.get('project')==self.center_project and d.get('task')==task and d.get('provider')=='muse' and d.get('op')==kind,'CENTER_RECEIPT_SCOPE')
        job=d.get('id');require(isinstance(job,str) and re.fullmatch('[a-f0-9]{32}',job),'CENTER_JOB_ID')
        state=STATES.get(d.get('state'),'UNKNOWN')
        assets=[]
        if state=='completed':
            m=(d.get('result') or {}).get('artifact')
            if not isinstance(m,dict):state='UNKNOWN'
            else:
                ext=Path(m.get('relative_path','')).suffix.lower()
                require(ext in EXTENSIONS[kind] and re.fullmatch('[a-f0-9]{64}',m.get('sha256','')) is not None and type(m.get('size_bytes')) is int and 0<m['size_bytes']<=100*1024*1024,'CENTER_ARTIFACT_MANIFEST')
                assets=[{'type':kind,'assetId':'center:'+job+':'+kind+':'+ext[1:],'mime':MIMES.get(ext,'application/octet-stream'),'sha256':m['sha256'],'size_bytes':m['size_bytes']}]
        # Do not expose raw provider payload, token or error text to legacy UI.
        return {'jobid':job,'id':job,'status':state,'result':{'assets':assets},'error':None if state not in ('failed','UNKNOWN') else 'CENTER_'+state.upper(),'backend':'HUB','center_task':task}

    def _task_lock(self, task):
        # The SDK journal is durable, but its first network write happens after
        # the SQLite transaction. Serialize the same logical task across Movie
        # workers/processes, without introducing a second job database.
        require(re.fullmatch(r'[a-z0-9_.-]{1,96}',task) is not None,'CENTER_TASK_ID')
        return FileLock(str(inside(self.root,self.root/('.center-'+task+'.lock'),exists=False)),timeout=15)

    def submit(self, key, kind, prompt, refs=(), *, approved=False, size=None, duration=None, image_options=None):
        with self._task_lock(self.task_id(key)):
            return self._submit_locked(key,kind,prompt,refs,approved=approved,size=size,duration=duration,image_options=image_options)

    def _submit_locked(self, key, kind, prompt, refs=(), *, approved=False, size=None, duration=None, image_options=None):
        require(approved is True,'EXPLICIT_GENERATION_APPROVAL_REQUIRED')
        require(kind in ('image','video'),'MEDIA_KIND')
        require(isinstance(prompt,str) and bool(prompt.strip()) and len(prompt)<=200000,'PROMPT_REQUIRED')
        task=self.task_id(key)
        # The SDK enforces actual capability and options. Do not silently drop options.
        cap=self.capability()
        if kind=='video':
            v=cap.get('video_options',{})
            require(duration in v.get('duration',[]) and size in v.get('size',[]),'CENTER_VIDEO_OPTIONS_UNAVAILABLE')
        else:
            require(duration is None and size is None,'IMAGE_SIZE_MUST_USE_VERIFIED_IMAGE_OPTIONS')
        require(isinstance(refs,(list,tuple)) and len(refs)<=10,'REFERENCE_COUNT')
        records=[];total=0
        for i, item in enumerate(refs):
            require(isinstance(item,dict) and set(item)=={'path','sha256'},'REFERENCE_SCHEMA')
            p=inside(self.root,Path(item['path']));h=digest(p);n=p.stat().st_size
            require(h==item['sha256'] and 0<n<=40*1024*1024 and p.suffix.lower() in MIMES,'REFERENCE_INVALID')
            total+=n;records.append(('ref-'+str(i)+'-'+h[:40],p,MIMES[p.suffix.lower()],h,n))
        require(total<=100*1024*1024,'REFERENCE_TOTAL')
        old=self._row('task',task)
        # The SDK's existing immutable request is authoritative. Never re-submit a known job.
        if old:
            request=json.loads(old['request'])
            require(request.get('operation')==kind and request.get('prompt')==prompt and request.get('ordered_references')==[r[0] for r in records] and request.get('duration')==duration and request.get('size')==size and request.get('image_options')==image_options,'CENTER_TASK_REQUEST_CHANGED')
            require(bool(old['job']),'CENTER_UNKNOWN_NO_AUTOMATIC_RESEND')
            return self._bound_media_result(self.client.status(task),task,kind,expected_job=old['job'])
        # Stage exact bytes via SDK; reuse already verified uploads.
        inventory={x['upload_id']:x for x in self.client.client.media_uploads(self.center_project)['uploads']} if records else {}
        for rid,p,mime,h,n in records:
            m=inventory.get(rid)
            if m is None:m=self.client.stage(rid,p,mime)
            require(m.get('upload_id')==rid and m.get('sha256')==h and m.get('size_bytes')==n and m.get('mime')==mime and m.get('state')=='BYTES_VERIFIED','REFERENCE_STAGING_MISMATCH')
        kw={k:v for k,v in [('duration',duration),('size',size),('image_options',image_options)] if v is not None}
        d=self.client.submit(task,kind,prompt,references=[r[0] for r in records],**kw)
        return self._bound_media_result(d,task,kind)

    def _bound_media_result(self, d, task, kind, *, expected_job=None):
        result=self._normalize(d,task,kind)
        row=self._row('task',task)
        require(row is not None and row['job']==result['id'] and (expected_job is None or expected_job==result['id']),'CENTER_JOB_CHANGED')
        require(json.loads(row['request']).get('operation')==kind,'CENTER_JOB_KIND_MISMATCH')
        return result

    def check_text_ready(self):
        from .cp07_scene_pool import observe_center
        view=observe_center(self.capability())
        require(view is not None and view['shared_available']>0,'CENTER_TEXT_PRE_SEND_NOT_READY')

    def text_chat(self,key,prompt,*,approved=False,timeout=1850):
        """Plain text chat over the existing SDK; no native-file or media-QC claim.
        A known task is only queried/collected. Missing or unbound receipts are
        never silently replayed. The caller must authorize a fresh request.
        """
        require(type(approved) is bool,'CENTER_TEXT_APPROVAL_INVALID')
        require(isinstance(key,str) and re.fullmatch(r'[a-f0-9]{64}',key),'CENTER_TEXT_KEY_INVALID')
        require(isinstance(prompt,str) and prompt.strip() and len(prompt)<=200000
                and len(prompt.encode('utf-8'))<=512000,'CENTER_TEXT_PROMPT_LIMIT')
        require(type(timeout) is int and 1<=timeout<=3600,'CENTER_TEXT_TIMEOUT')
        task='chat-'+key
        with self._task_lock(task):
            return self._text_chat_locked(task,prompt,approved=approved,timeout=timeout)

    def _text_chat_locked(self,task,prompt,*,approved,timeout):
        row=self._row('task',task)
        if row is None:
            require(approved,'CENTER_TEXT_NO_RECEIPT_NO_RESEND')
            self.check_text_ready()
            d=self.client.submit(task,'chat',prompt,references=[])
            row=self._row('task',task)
        else:
            require(bool(row['job']),'CENTER_TEXT_UNKNOWN_NO_RESEND')
            d=None
        require(row is not None and isinstance(row.get('job'),str)
                and re.fullmatch(r'[a-f0-9]{32}',row['job']),'CENTER_TEXT_JOB_UNBOUND')
        request=json.loads(row['request'])
        require(request.get('operation')=='chat' and request.get('prompt')==prompt
                and request.get('ordered_references')==[] and not any(k in request for k in
                    ('chat_options','image_options','output_options','duration','size')),
                'CENTER_TEXT_REQUEST_CHANGED')
        job=row['job']
        def verify_status(value):
            require(isinstance(value,dict) and value.get('tool')=='movie'
                    and value.get('project')==self.center_project and value.get('task')==task
                    and value.get('provider')=='muse' and value.get('op')=='chat'
                    and value.get('id')==job,'CENTER_TEXT_RECEIPT_SCOPE')
            return value
        d=verify_status(self.client.status(task) if d is None else d)
        if d.get('state') not in ('SUCCEEDED','FAILED','CANCELLED','UNKNOWN'):
            d=verify_status(self.client.wait(task,timeout=timeout,poll=3))
        require(d.get('state')=='SUCCEEDED','CENTER_TEXT_RESULT_NOT_COMPLETE_NO_RESEND')
        receipt=d.get('receipt');result=d.get('result')
        require(isinstance(receipt,str) and bool(receipt) and isinstance(result,dict)
                and result.get('kind')=='text' and isinstance(result.get('text'),str),
                'CENTER_TEXT_MANIFEST_INVALID')
        collected=self.client.collect(task)
        text=collected.get('text')
        require(collected.get('kind')=='text' and collected.get('job')==job
                and collected.get('receipt')==receipt and text==result['text']
                and bool(text.strip()) and len(text.encode('utf-8'))<=2400000,
                'CENTER_TEXT_COLLECT_MISMATCH')
        return {'backend':'HUB','center_task':task,'center_job_id':job,
                'state':'COMPLETED','text':text,'output_sha256':hashlib.sha256(text.encode('utf-8')).hexdigest(),
                'safe_retry':False}

    def job_by_key(self,key,kind):
        task=self.task_id(key);r=self._row('task',task)
        require(r is not None and bool(r['job']),'CENTER_RECEIPT_NOT_FOUND_NO_RESEND')
        return self._bound_media_result(self.client.status(task),task,kind,expected_job=r['job'])

    def job(self,job,kind):
        require(isinstance(job,str) and re.fullmatch('[a-f0-9]{32}',job) is not None,'CENTER_JOB_ID')
        row=self._row('job',job);require(row is not None,'CENTER_JOB_NOT_OWNED')
        d=self._bound_media_result(self.client.status(row['task']),row['task'],kind,expected_job=job)
        require(d['id']==job,'CENTER_JOB_CHANGED');return d

    def download(self,asset,target,kind):
        require(isinstance(asset,str),'CENTER_ASSET_ID')
        m=re.fullmatch(r'center:([a-f0-9]{32}):(image|video):([a-z0-9]+)',asset)
        require(m is not None and m[2]==kind and '.'+m[3] in EXTENSIONS[kind],'CENTER_ASSET_ID')
        target=inside(self.root,Path(target),exists=False)
        require(target.suffix.lower()=='.'+m[3],'CENTER_OUTPUT_EXTENSION_MISMATCH')
        require(not target.exists(),'CENTER_OUTPUT_ALREADY_EXISTS')
        row=self._row('job',m[1]);require(row is not None,'CENTER_JOB_NOT_OWNED')
        d=self.job(m[1],kind);require(d['status']=='completed' and d['result']['assets'][0]['assetId']==asset,'CENTER_RESULT_NOT_READY')
        result=self.client.collect(row['task'])
        require(result.get('kind')==kind and result.get('job')==m[1],'CENTER_COLLECT_SCOPE')
        p=inside(self.root,self.root/result['relative_path'])
        manifest=d['result']['assets'][0]
        require((result.get('sha256'),result.get('size_bytes'))==(manifest['sha256'],manifest['size_bytes']),'CENTER_COLLECT_MANIFEST_MISMATCH')
        require(p.suffix.lower()==target.suffix.lower() and p.stat().st_size==result['size_bytes'] and digest(p)==result['sha256'],'CENTER_COLLECT_HASH')
        target.parent.mkdir(parents=True,exist_ok=True)
        # Never overwrite a prior result; publish an exclusive hard link to verified temp bytes.
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as f:
                tmp=Path(f.name)
                with p.open('rb') as src:
                    while True:
                        b=src.read(1024*1024)
                        if not b:break
                        f.write(b)
                f.flush();os.fsync(f.fileno())
            require(digest(tmp)==result['sha256'],'CENTER_COPY_HASH')
            os.link(tmp,target)
        finally:
            if tmp is not None:tmp.unlink(missing_ok=True)
        return str(target)
def engine_backend(client, project, *, center_only=False):
    if isinstance(client, MovieCenterMedia):
        require(client.project == project, 'CENTER_PROJECT_SCOPE')
        return 'HUB'
    require(not center_only, 'CENTER_ONLY_CLIENT_REQUIRED')
    return 'LEGACY'


def engine_prepare_media(client, project, kind, size, duration, *, center_only=False):
    """Validate the selected route and preserve the requested aspect/duration.

    The Center factory must supply an exact, approved image option mapping
    from its installed SDK contract. No guessed image schema or silent default.
    """
    backend = engine_backend(client, project, center_only=center_only)
    require(kind in EXTENSIONS, 'CENTER_MEDIA_KIND')
    if backend == 'LEGACY':
        return None
    if kind == 'image':
        require(size in client.image_options_by_size, 'CENTER_IMAGE_OPTIONS_UNVERIFIED')
        from copy import deepcopy
        return {'image_options': deepcopy(client.image_options_by_size[size])}
    return {'size':size, 'duration':duration}


def engine_submit_media(client, project, key, kind, prompt, refs, size, duration,
                        *, allow_refs, center_only=False):
    """Called after R8's existing consent, budget and durable job creation."""
    options = engine_prepare_media(client, project, kind, size, duration, center_only=center_only)
    require(kind != 'video' or not refs or allow_refs is True, 'VIDEO_REFERENCE_APPROVAL_REQUIRED')
    if options is not None:
        return client.submit(key, kind, prompt,
            refs=[{'path':a['local_path'], 'sha256':a['sha256']} for a in refs],
            approved=True, **options)
    paths = [a['local_path'] for a in refs]
    if kind == 'image':
        return client.image(prompt, references=paths, size=size, idempotency_key=key)
    return client.video(prompt, references=paths, size=size, duration=duration,
                        allow_unverified_references=allow_refs, idempotency_key=key)


def recorded_job_backend(job):
    """Read immutable routing evidence; malformed evidence never permits a send."""
    j=dict(job)
    raw=j.get('response_json')
    try:
        body=json.loads(raw) if isinstance(raw,str) and raw else (raw if raw is not None else {})
        if not isinstance(body,dict):return 'UNKNOWN'
    except (ValueError,TypeError):
        return 'UNKNOWN'
    bound=body.get('backend')
    asset=j.get('asset_id')
    center_asset=isinstance(asset,str) and asset.startswith('center:')
    if bound not in (None,'HUB','LEGACY'):return 'UNKNOWN'
    if center_asset:return 'UNKNOWN' if bound=='LEGACY' else 'HUB'
    return bound


def preserve_job_backend(old, raw):
    """Keep the initial route in the existing response column, without schema migration."""
    if raw is None:return None
    bound=recorded_job_backend(old)
    if bound in ('HUB','LEGACY'):
        require(isinstance(raw,dict) and raw.get('backend',bound)==bound,'CENTER_JOB_BACKEND_CHANGED')
        return {**raw,'backend':bound}
    if bound=='UNKNOWN':raise CenterMediaBlocked('CENTER_JOB_BACKEND_UNVERIFIED')
    return raw


def engine_lookup_media(client, job, *, center_only=False):
    """Read-only lookup, bound to this project and exact local SDK journal row."""
    backend = engine_backend(client, job['project_id'], center_only=center_only)
    bound=recorded_job_backend(job)
    require(bound in (None,backend),'CENTER_JOB_BACKEND_MISMATCH')
    remote, key, kind = job['provider_jobid'], job['id'], job['kind']
    if backend == 'HUB' and remote:
        client.assert_owned_job(key, remote, kind)
    return client.job(remote, kind) if remote else client.job_by_key(key, kind)

