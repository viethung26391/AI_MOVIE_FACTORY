"""Gemini + local czg86389-hub/muse2api v1.6.12 REST adapter. Credentials are RAM-only.

muse2api is a third-party, self-hosted browser gateway, not an official Muse API.
Its mock mode cannot prove real image/video generation.
"""
from __future__ import annotations
import base64
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse
import requests
from .bridge import OUTPUT_GUIDE
from .contracts import validate_result, ContractError

GEMINI_BASE = 'https://generativelanguage.googleapis.com/v1beta'
MUSE2API_DEFAULT = 'http://127.0.0.1:18610'

class ProviderError(RuntimeError):
    pass

class ReferenceErrorBeforeSend(ProviderError):
    """Local image preflight failed; no HTTP submission was attempted."""
    pass

def single_video_prompt(prompt, duration):
    """Append the output contract to new long video requests only."""
    if type(duration) is not int or duration <= 10:
        return prompt
    contract = (
        "\n\nFINAL DELIVERY CONTRACT — SINGLE VIDEO ONLY\n"
        f"Generate and return EXACTLY ONE complete final video with a total duration of {duration} seconds. "
        f"All scenes, shots, dialogue, action, transitions and cinematic cuts must occur inside that single {duration}-second video. "
        "Scene descriptions and timecodes are internal editing instructions, not separate generation tasks or deliverables. "
        "Do not split the episode into separate clips or shorter videos. "
        "Do not return multiple video files, alternative versions, previews, or standalone scene outputs. "
        "Return only the one complete final video file with the requested aspect ratio and all original creative instructions preserved."
    )
    return prompt if prompt.endswith(contract) else prompt + contract

def _json(response):
    try:
        data = response.json()
    except ValueError:
        raise ProviderError(f'Gateway trả không phải JSON: HTTP {response.status_code}')
    if not response.ok:
        msg = str(data.get('error', data))[:400] if isinstance(data, dict) else str(data)[:400]
        raise ProviderError(f'HTTP {response.status_code}: {msg}')
    return data

class GeminiClient:
    def __init__(self, token, model='gemini-2.5-flash', timeout=120, *, home=None, project_id=None, ledger=None, policy='LEGACY_TEXT'):
        if not token:
            raise ProviderError('Chưa cấu hình Gemini API key')
        if not model or not all(c.isalnum() or c in '.-_' for c in model):
            raise ProviderError('Model sai định dạng')
        self.token, self.model, self.timeout = token, model, timeout
        if ledger is None and home is not None and project_id is not None:
            from .ai_exchange_ledger import Ledger
            ledger=Ledger(home,project_id)
        self.ledger=ledger;self.project_id=project_id;self.policy=policy

    def generate_result(self, task, context):
        from .cp07_credit_guard import require_direct_send
        require_direct_send('GEMINI','TEXT')
        prompt = (OUTPUT_GUIDE + '\nChỉ trả nội dung JSON của result.json, không bọc Markdown.\n'
                  + '\nNHIỆM VỤ:\n' + json.dumps(task, ensure_ascii=False)
                  + '\nNGỮ CẢNH:\n' + json.dumps(context, ensure_ascii=False))
        data = {'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0.65}}
        rec=None
        if self.ledger is not None:
            rec=self.ledger.begin('GEMINI',str(task.get('task_type','TEXT')),self.model,{'task':task,'context':context,'input_kind':'TEXT'},request_id=str(task.get('request_id','')),policy=self.policy)
            if rec['state']=='RECEIVED':return rec['response']
        try:
            if rec:self.ledger.transition(rec['exchange_id'],'SENT_CONFIRMED')
            response = requests.post(
                f'{GEMINI_BASE}/models/{quote(self.model, safe="")}:generateContent',
                headers={'x-goog-api-key': self.token, 'Content-Type': 'application/json'},
                json=data, timeout=self.timeout)
            result = _json(response)
            parsed = json.loads(result['candidates'][0]['content']['parts'][0]['text'])
            for key in ('project_id', 'request_id', 'base_revision', 'task_type'):
                if parsed.get(key) != task[key]:
                    raise ContractError(f'Gemini làm thay đổi {key}')
            validate_result(parsed)
            if rec:self.ledger.transition(rec['exchange_id'],'RECEIVED',response=parsed)
            return parsed
        except (requests.RequestException, KeyError, IndexError, ValueError, ContractError) as ex:
            if rec:
                self.ledger.transition(rec['exchange_id'],'UNKNOWN' if isinstance(ex,requests.RequestException) else 'FAILED',error_code=type(ex).__name__)
            raise ProviderError(f'Gemini không trả kết quả hợp lệ: {type(ex).__name__}') from ex


def _local_base(value, allow_vm=False):
    url = str(value or MUSE2API_DEFAULT).strip().rstrip('/')
    if url.endswith('/v1'):
        url = url[:-3]
    p = urlparse(url)
    if (p.scheme != 'http' or not (p.hostname in ('127.0.0.1', 'localhost') or (allow_vm and p.hostname == '192.168.231.2' and p.port == 19610))
            or not p.port or p.username or p.password or p.path not in ('', '/')
            or p.query or p.fragment):
        raise ProviderError('Muse2API chỉ chấp nhận địa chỉ HTTP loopback, ví dụ http://127.0.0.1:18610')
    return url


def _inline_image(path):
    """Detect real image bytes, never trust suffix. Normalize an in-memory copy only."""
    import io
    from PIL import Image, ImageOps
    p=Path(path)
    try:
        if not p.is_file() or p.stat().st_size>64*1024*1024:
            raise ValueError('Ảnh không tồn tại hoặc vượt 64 MB')
        blob=p.read_bytes()
        with Image.open(io.BytesIO(blob)) as im:
            fmt=im.format
            if getattr(im,'n_frames',1)!=1 or min(im.size)<64 or im.width*im.height>50_000_000:
                raise ValueError('Ảnh động, quá nhỏ hoặc quá lớn')
            im.verify()
        mime={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}.get(fmt)
        if not mime or len(blob)>12*1024*1024:
            with Image.open(io.BytesIO(blob)) as im:
                im=ImageOps.exif_transpose(im)
                im.thumbnail((2048,2048))
                buf=io.BytesIO()
                if 'A' in im.getbands() or 'transparency' in im.info:
                    im.convert('RGBA').save(buf,format='PNG',optimize=True);mime='image/png'
                else:
                    im.convert('RGB').save(buf,format='JPEG',quality=94);mime='image/jpeg'
                blob=buf.getvalue()
                if len(blob)>12*1024*1024:
                    im.thumbnail((1400,1400));buf=io.BytesIO();im.convert('RGBA').save(buf,format='PNG',optimize=True);blob=buf.getvalue();mime='image/png'
        if len(blob)>12*1024*1024:raise ValueError('Ảnh gửi vượt 12 MB sau chuẩn hóa')
        return f'data:{mime};base64,'+base64.b64encode(blob).decode('ascii')
    except Exception as ex:
        raise ReferenceErrorBeforeSend('Reference không hợp lệ trước khi gửi Muse: '+p.name+' — '+str(ex)[:180]) from ex


def _normalize_job(raw, kind):
    if not isinstance(raw, dict):
        raise ProviderError('Task không phải JSON object')
    jid = raw.get('id') or raw.get('jobid')
    if not isinstance(jid, str) or not jid:
        raise ProviderError('Gateway không trả task id; KHÔNG tự gửi lại để tránh trùng')
    s = str(raw.get('status', 'queued')).lower()
    states = {'queued': 'started', 'pending': 'started', 'running': 'started',
              'processing': 'started', 'in_progress': 'started', 'started': 'started',
              'completed': 'completed', 'succeeded': 'completed', 'success': 'completed',
              'done': 'completed', 'failed': 'failed', 'error': 'failed',
              'cancelled': 'failed', 'canceled': 'failed'}
    status = states.get(s, 'UNKNOWN')
    data = raw.get('result') or {}
    media_url = (data.get('url') if isinstance(data, dict) else None) or raw.get('url')
    if not media_url and kind == 'image':
        images = raw.get('data') or (data.get('data') if isinstance(data, dict) else []) or []
        if images and isinstance(images[0], dict):
            media_url = images[0].get('url')
    from pathlib import PurePosixPath
    mime = ('video/mp4' if kind == 'video' else
            ('image/webp' if PurePosixPath(urlparse(media_url).path).suffix.lower()=='.webp' else
             'image/jpeg' if PurePosixPath(urlparse(media_url).path).suffix.lower() in ('.jpg','.jpeg') else
             'image/png')) if isinstance(media_url,str) else 'application/octet-stream'
    assets = ([{'type': kind, 'assetId': media_url, 'mime': mime}]
              if isinstance(media_url, str) and media_url else [])
    if kind == 'video':
        from .muse_multi_video import video_assets
        try:
            explicit = video_assets(raw)
            if explicit is not None:assets = explicit
        except ValueError:
            # Never fall back to a singular URL when collection evidence conflicts.
            assets = []
    if status == 'completed' and not assets:
        status = 'UNKNOWN'  # Never silently mark a media-less response as finished.
    return {'jobid': jid, 'id': jid, 'status': status,
            'result': {'assets': assets}, 'error': raw.get('error'), 'gateway_raw': raw}


class MuseClient:
    """Client for self-hosted czg86389-hub/muse2api v1.6.12, not other gateways."""
    def __init__(self, token, base_url=MUSE2API_DEFAULT, timeout=40, admin_key='', *, allow_vm=False):
        if not token:
            raise ProviderError('Chưa nhập Muse2API client API key')
        self.base = _local_base(base_url, allow_vm=allow_vm)
        self.allow_vm = allow_vm
        self.timeout = timeout
        self.admin_key = (admin_key or token).strip()
        self.session = requests.Session()
        self.session.trust_env = False  # Local admin/key must never be sent through HTTP_PROXY.
        self.session.headers.update({'Authorization': 'Bearer ' + token})

    def _request(self, method, endpoint, admin=False, **kwargs):
        headers = kwargs.pop('headers', {})
        if admin:
            if not self.admin_key:
                raise ProviderError('Chưa nhập Muse2API Admin Key để xem pool tài khoản')
            headers = {**headers, 'Authorization': 'Bearer ' + self.admin_key}
        try:
            resp = self.session.request(
                method, self.base + endpoint, headers=headers,
                timeout=kwargs.pop('timeout', self.timeout),
                allow_redirects=False, **kwargs)
            return _json(resp)
        except requests.RequestException as ex:
            raise ProviderError('Không kết nối được Muse2API cục bộ: ' + str(ex)) from ex

    def fork(self):
        return MuseClient(self.session.headers["Authorization"].removeprefix("Bearer "),self.base,self.timeout,self.admin_key,allow_vm=self.allow_vm)

    def health(self):
        # Fork publishes /v1/models, not /healthz or /readyz.
        return {'gateway_models': self._request('GET','/v1/models')}

    def accounts(self):
        return self._request('GET', '/admin/accounts', admin=True)

    def pool_health(self):
        return self._request('GET','/v1/hf16/pool/health',timeout=5)

    def status(self):
        return self._request('GET', '/admin/status', admin=True)

    @staticmethod
    def _account_id(account_id):
        aid = str(account_id or '')
        if not aid or len(aid)>100 or not all(c.isalnum() or c in '-_' for c in aid):
            raise ProviderError('Account ID không hợp lệ')
        return aid

    def import_account(self, payload):
        """Import only muse.ai cookies into authenticated local gateway.

        Upstream fork documents POST /admin/accounts with cookies/label/expires.
        """
        if (not isinstance(payload,dict) or not payload.get('label')
            or not isinstance(payload.get('cookies'),dict)
            or not payload['cookies'].get('hatch_sess')):
            raise ProviderError('Cookie đăng nhập Muse chưa hợp lệ')
        return self._request('POST','/admin/accounts',admin=True,json=payload,timeout=45)

    def replace_account_cookies(self, account_id, payload):
        aid=self._account_id(account_id)
        if not payload.get('cookies',{}).get('hatch_sess'):
            raise ProviderError('Thiếu cookie phiên Muse')
        return self._request('POST','/admin/accounts/'+aid+'/cookies',
                             admin=True,json={'cookies':payload['cookies'],
                                              'expires':payload.get('expires',{})},timeout=45)

    def account_disable(self, account_id):
        aid=self._account_id(account_id)
        return self._request('PATCH','/admin/accounts/'+aid,admin=True,
                             json={'enabled':False},timeout=35)

    def proxy_test(self, account_id, proxy=None):
        aid=self._account_id(account_id)
        data={} if proxy is None else {'proxy': proxy}
        return self._request('POST', '/admin/accounts/'+aid+'/proxy/test', admin=True,
                             json=data,timeout=65)

    def proxy_save(self, account_id, proxy):
        aid=self._account_id(account_id)
        return self._request('PATCH','/admin/accounts/'+aid,admin=True,
                             json={'proxy':proxy},timeout=45)

    def account_test(self, account_id):
        aid=self._account_id(account_id)
        return self._request('POST','/admin/accounts/'+aid+'/test',admin=True,json={},timeout=75)

    def image(self, prompt, email='', references=None, size='16:9', idempotency_key=None):
        if not str(prompt).strip():
            raise ProviderError('Prompt ảnh trống')
        refs = list(references or [])
        if len(refs) > 10:
            raise ProviderError('Fork Muse2API hỗ trợ tối đa 10 reference/tác vụ')
        data = {'model':'muse-image','prompt': prompt, 'size': size, 'response_format': 'url'}
        if refs:
            data['images'] = [{'url': _inline_image(p)} for p in refs]
        # Short submit + poll (documented fork API) avoids duplicate long image requests.
        # Caller persists local job before polling.
        headers={'Idempotency-Key':str(idempotency_key)} if idempotency_key else {}
        return _normalize_job(self._request('POST', '/v1/images/tasks', json=data,headers=headers,timeout=90), 'image')

    def video(self, prompt, email='', references=None, duration=5, size='16:9',
              allow_unverified_references=False, idempotency_key=None):
        if not str(prompt).strip():
            raise ProviderError('Prompt video trống')
        refs = list(references or [])
        if len(refs) > 10:
            raise ProviderError('Fork Muse2API hỗ trợ tối đa 10 reference/tác vụ')
        if type(duration) is not int or not 1 <= duration <= 60:
            raise ProviderError('Muse2API: yêu cầu thời lượng nguyên từ 1 đến 60 giây; cần QC thời lượng đầu ra')
        data = {'prompt': single_video_prompt(prompt, duration), 'duration': int(duration), 'size': size}
        if refs:
            if not allow_unverified_references:
                raise ProviderError('Hãy xác nhận chạy thử video có reference. Fork đã tài liệu hóa trường images nhưng chưa nghiệm thu trên tài khoản này.')
            data['images'] = [{'url': _inline_image(p)} for p in refs]
        headers={'Idempotency-Key':str(idempotency_key)} if idempotency_key else {}
        return _normalize_job(self._request('POST', '/v1/videos', json=data, headers=headers, timeout=90), 'video')

    def job(self, provider_jobid, kind='video'):
        if kind not in ('image', 'video'):
            raise ProviderError('Job kind không hợp lệ')
        endpoint = '/v1/videos/' if kind == 'video' else '/v1/images/tasks/'
        return _normalize_job(self._request('GET', endpoint + quote(provider_jobid, safe='')), kind)

    def job_by_key(self, client_job_id, kind):
        if kind not in ('image','video') or not isinstance(client_job_id,str) or len(client_job_id)!=14 or not client_job_id.startswith('J_') or any(c not in '0123456789ABCDEF' for c in client_job_id[2:]):
            raise ProviderError('Media Job ID không hợp lệ')
        return _normalize_job(self._request('GET','/v1/hf16/media/lookup/'+kind+'/'+client_job_id),kind)

    def download(self, asset_url, target, expected_kind='video', max_mb=600, progress=None):
        if not isinstance(asset_url, str) or not asset_url:
            raise ProviderError('Thiếu Media URL')
        url = urljoin(self.base + '/', asset_url)
        p = urlparse(url)
        bp = urlparse(self.base)
        # VM may advertise its loopback URL. Rebase only its media path onto
        # the explicitly authorized private LAN origin, never follow a redirect.
        if (self.allow_vm and bp.hostname == '192.168.231.2' and
                p.scheme == 'http' and p.hostname in ('localhost','127.0.0.1') and
                p.port == 19610 and not p.username and not p.password and not p.fragment):
            url = self.base + p.path + ('?' + p.query if p.query else '')
            p = urlparse(url)
        if (p.scheme != 'http' or (p.hostname != bp.hostname and not
                (p.hostname in ('localhost','127.0.0.1') and bp.hostname in ('localhost','127.0.0.1')))
                or p.port != bp.port or not p.path.startswith('/v1/media/')
                or p.username or p.password or p.fragment):
            raise ProviderError('Không tải từ URL khác gateway cục bộ /v1/media/ (chặn SSRF)')
        dest = Path(target)
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_suffix(dest.suffix + '.part')
        try:
            with self.session.get(url, stream=True, timeout=150, allow_redirects=False) as r:
                if not r.ok or r.is_redirect:
                    raise ProviderError(f'Tải media lỗi HTTP {r.status_code}')
                mime = r.headers.get('Content-Type', '').split(';')[0].strip().lower()
                kinds = {'video': ('video/', 'application/octet-stream'),
                         'image': ('image/', 'application/octet-stream')}
                if not any(mime.startswith(x) for x in kinds.get(expected_kind, ())):
                    raise ProviderError(f'Gateway trả sai loại media: {mime}')
                length=int(r.headers.get('Content-Length','0') or '0')
                if length<=0 or length>max_mb*1024*1024:length=0
                n = 0
                if progress:progress('Tải media từ Muse2API',0,length or None,'Đang tải '+expected_kind)
                with temp.open('wb') as f:
                    for chunk in r.iter_content(1024 * 1024):
                        if not chunk:
                            continue
                        n += len(chunk)
                        if n > max_mb * 1024 * 1024:
                            raise ProviderError('Media vượt giới hạn tải')
                        f.write(chunk)
                        if progress:progress('Tải media từ Muse2API',n,length or None,
                                             str(n//1024)+' KB / '+(str(length//1024)+' KB' if length else 'không có Content-Length'))
            if n < 64:
                raise ProviderError('Media quá nhỏ, có thể không hợp lệ')
            os.replace(temp, dest)
            return str(dest)
        finally:
            if temp.exists():
                temp.unlink()


def verify_response_job(resp):
    if not isinstance(resp, dict) or not isinstance(resp.get('jobid'), str) or not resp['jobid']:
        raise ProviderError('Muse2API chưa trả task ID; không tự gửi lại')
    return resp['jobid']
