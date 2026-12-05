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
# MEGA10: current Center identity. Historical preflight above is retained
# only for old acceptance fixtures; the new entry does not authorize dispatch.
def inspect_movie_center(client):
    """Observe the official SDK at 18702 without requesting generation."""
    try:
        if client.base != 'http://127.0.0.1:18702':
            raise HubNotReady('CENTER_PRIMARY_REQUIRED')
        d = client.inspect()
        health, caps = d['health'], d['capabilities']
        monitor, contract = client.monitor(), client.contract()
        if health.get('tool_id') != 'movie' or monitor.get('tool_id') != 'movie':
            raise HubNotReady('CENTER_MOVIE_SCOPE_REQUIRED')
        providers = caps['providers']
        if not isinstance(providers, dict) or not set(providers) <= CENTER_PROVIDERS:
            raise HubNotReady('CENTER_CAPABILITIES_INVALID')
        if monitor.get('hub_status') not in ('ONLINE', 'DEGRADED'):
            raise HubNotReady('CENTER_OFFLINE')
        if not isinstance(contract.get('contract_version'), str):
            raise HubNotReady('CENTER_CONTRACT_INVALID')
        return {'tool_id': 'movie', 'center': client.base,
                'provider_scopes': sorted(providers),
                'hub_status': monitor['hub_status'],
                'contract_version': contract['contract_version'],
                'sdk_version': contract.get('sdk_version'),
                'dispatch_enabled': contract.get('dispatch_enabled') is True,
                'production_ready': contract.get('production_ready') is True,
                'staging_methods': all(callable(getattr(client, name, None))
                    for name in ('media_upload', 'media_uploads', 'media_download_staged')),
                'muse_library_methods': all(callable(getattr(client, name, None))
                    for name in ('muse_assets', 'muse_download')),
                'generation_authorized': False}
    except HubNotReady:
        raise
    except Exception:
        raise HubNotReady('CENTER_MOVIE_OBSERVATION_FAILED') from None


def recover_center_muse(client, project, task, root, *, expected_kind):
    """Recover only a Center-assigned existing artifact. No submit or rebind.
    The official SDK performs transfer and ACK. The Tool independently
    verifies the bytes, then leaves registration/QC to the existing Engine.
    """
    import hashlib
    import re
    from pathlib import Path
    if not all(isinstance(v, str) and re.fullmatch(r'[a-z0-9_.-]{1,96}', v)
               and v not in ('.', '..') for v in (project, task)):
        raise HubNotReady('CENTER_MEDIA_ID_INVALID')
    if expected_kind not in ('image', 'video'):
        raise HubNotReady('CENTER_MEDIA_KIND_INVALID')
    info = inspect_movie_center(client)
    if 'muse' not in info['provider_scopes'] or not info['muse_library_methods']:
        raise HubNotReady('CENTER_MUSE_LIBRARY_UNAVAILABLE')
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise HubNotReady('CENTER_MEDIA_ROOT_INVALID')
    inventory = client.muse_assets(project)
    if inventory.get('project') != project:
        raise HubNotReady('CENTER_MEDIA_PROJECT_MISMATCH')
    matches = [m for m in inventory['items'] if m.get('task_id') == task]
    if len(matches) != 1:
        raise HubNotReady('CENTER_MEDIA_NOT_ASSIGNED')
    m = matches[0]
    if (m.get('project') != project or m.get('provider') != 'muse'
            or m.get('state') != 'MEDIA_VERIFIED' or m.get('kind') != expected_kind):
        raise HubNotReady('CENTER_MEDIA_NOT_VERIFIED')
    sha, n = m.get('sha256'), m.get('size_bytes')
    ext = Path(m.get('logical_name', '')).suffix.lower()
    mimes = {'.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg',
             '.webp':'image/webp', '.mp4':'video/mp4', '.mov':'video/quicktime'}
    if (not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha)
            or type(n) is not int or not 0 < n <= 512 * 1024 * 1024
            or mimes.get(ext) != m.get('mime')
            or not mimes.get(ext, '').startswith(expected_kind + '/')):
        raise HubNotReady('CENTER_MEDIA_MANIFEST_INVALID')
    relative = 'CENTER_RECOVERED/' + expected_kind + '/' + task + '/' + sha + ext
    dest = root / relative
    for p in (dest, *dest.parents):
        if p == root:
            break
        if p.is_symlink() or (p.exists() and getattr(p.lstat(), 'st_file_attributes', 0) & 1024):
            raise HubNotReady('CENTER_MEDIA_REPARSE_DENIED')
    if not dest.resolve().is_relative_to(root):
        raise HubNotReady('CENTER_MEDIA_ROOT_ESCAPE')

    def verify():
        if not dest.is_file() or dest.stat().st_size != n:
            raise HubNotReady('CENTER_MEDIA_SIZE_MISMATCH')
        with dest.open('rb') as handle:
            if hashlib.file_digest(handle, 'sha256').hexdigest() != sha:
                raise HubNotReady('CENTER_MEDIA_SHA256_MISMATCH')

    if dest.exists():
        verify()  # Refuse a conflicting local target before any download.
    receipt = client.muse_download(project, task, root, relative)
    if (receipt.get('task_id') != task or receipt.get('kind') != 'MUSE_VERIFIED_RESULT'
            or receipt.get('relative_path') != relative
            or receipt.get('sha256') != sha or receipt.get('size_bytes') != n
            or receipt.get('acknowledged') is not True):
        raise HubNotReady('CENTER_MEDIA_ACK_MISMATCH')
    verify()
    return {'backend':'HUB', 'provider':'muse', 'project':project, 'task':task,
            'kind':expected_kind, 'path':str(dest), 'sha256':sha, 'size_bytes':n,
            'acknowledged':True, 'qc_required':True, 'new_generation':False}

def stage_center_file(client, project, root, relative, *, expected_sha256):
    """Stage exact project-owned bytes via the official streaming SDK.
    Staging is not provider attachment verification or dispatch permission.
    A stable upload ID makes an identical transfer safely reusable.
    """
    import hashlib
    import re
    from pathlib import Path, PureWindowsPath
    if not isinstance(project, str) or not re.fullmatch(r'[a-z0-9_.-]{1,96}', project) or project in ('.', '..'):
        raise HubNotReady('CENTER_MEDIA_ID_INVALID')
    if not isinstance(relative, str) or not relative or len(relative) > 1024:
        raise HubNotReady('CENTER_MEDIA_PATH_INVALID')
    parts = relative.split('/')
    if any(not p or p in ('.', '..') or p.endswith(('.', ' ')) or PureWindowsPath(p).is_reserved()
           or any(ord(c) < 32 or c in '<>:"|?*\\' for c in p) for p in parts):
        raise HubNotReady('CENTER_MEDIA_PATH_INVALID')
    root = Path(root).resolve(strict=True)
    source = root.joinpath(*parts)
    for p in (source, *source.parents):
        if p == root:
            break
        if p.is_symlink() or (p.exists() and getattr(p.lstat(), 'st_file_attributes', 0) & 1024):
            raise HubNotReady('CENTER_MEDIA_REPARSE_DENIED')
    if not source.is_file() or not source.resolve().is_relative_to(root):
        raise HubNotReady('CENTER_MEDIA_ROOT_ESCAPE')
    mimes = {'.txt':'text/plain', '.md':'text/markdown', '.json':'application/json',
             '.pdf':'application/pdf', '.png':'image/png', '.jpg':'image/jpeg',
             '.jpeg':'image/jpeg', '.webp':'image/webp', '.mp4':'video/mp4',
             '.mov':'video/quicktime', '.wav':'audio/wav', '.mp3':'audio/mpeg'}
    mime = mimes.get(source.suffix.lower())
    n = source.stat().st_size
    if not mime or not 0 < n <= 512 * 1024 * 1024:
        raise HubNotReady('CENTER_MEDIA_TYPE_OR_SIZE_UNSUPPORTED')
    with source.open('rb') as handle:
        sha = hashlib.file_digest(handle, 'sha256').hexdigest()
    if sha != expected_sha256:
        raise HubNotReady('CENTER_MEDIA_SHA256_MISMATCH')
    info = inspect_movie_center(client)
    if not info['staging_methods']:
        raise HubNotReady('CENTER_TRANSFER_UNAVAILABLE')
    upload_id = 'movie-' + hashlib.sha256((project + '\0' + source.name + '\0' + mime + '\0' + sha).encode('utf-8')).hexdigest()
    expected = {'project':project, 'upload_id':upload_id, 'logical_name':source.name,
                'mime':mime, 'size_bytes':n, 'sha256':sha, 'state':'BYTES_VERIFIED',
                'provider_input_verified':False}
    inventory = client.media_uploads(project)
    if inventory.get('project') != project:
        raise HubNotReady('CENTER_MEDIA_PROJECT_MISMATCH')
    matches = [m for m in inventory['uploads'] if m.get('upload_id') == upload_id]
    if len(matches) > 1:
        raise HubNotReady('CENTER_UPLOAD_ID_CONFLICT')
    receipt = matches[0] if matches else client.media_upload(project, upload_id, source, mime)
    if any(receipt.get(k) != v for k, v in expected.items()):
        raise HubNotReady('CENTER_UPLOAD_RECEIPT_MISMATCH')
    return {**expected, 'reused':bool(matches), 'generation_authorized':False}

