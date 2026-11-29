"""HF01: bounded Responses SSE validation and sanitized HTTP diagnostics.
Locally authored; no network calls or credential storage in this module.
"""
from __future__ import annotations
import hashlib
import json
import re
import time
from http.client import HTTPException

KNOWN_ERRORS = {
    'subscription_sharing_usage_unavailable','subscription_sharing_invalid_user','subscription_sharing_route_not_supported','invalid_refresh_token','token_expired','refresh_token_expired','refresh_token_invalidated','refresh_token_reused','access_denied','invalid_grant','invalid_client','invalid_scope','invalid_request',
    'unauthorized_client','temporarily_unavailable','server_error',
    'subscription_sharing_user_not_eligible','subscription_sharing_unsupported_capability',
    'subscription_sharing_usage_limit_exceeded','subscription_sharing_not_enabled',
    'rate_limit_exceeded','insufficient_quota','invalid_api_key','model_not_found',
    'invalid_token','insufficient_scope','invalid_request_error','context_length_exceeded',
}

class ProbeError(Exception):
    def __init__(self, code, http=None):
        self.code, self.http = code, http
        super().__init__(code)

def safe_code(value):
    return value if isinstance(value, str) and value in KNOWN_ERRORS else 'UNCLASSIFIED_REMOTE_ERROR'

def error_code(obj):
    if not isinstance(obj, dict):
        return 'UNCLASSIFIED_REMOTE_ERROR'
    err = obj.get('error')
    if isinstance(err, dict):
        return safe_code(err.get('code') or err.get('type'))
    return safe_code(obj.get('code') or err)

# Only store known MIME families, never arbitrary header contents or raw bodies.
KNOWN_MIME = {
    'text/event-stream','application/json','application/problem+json','text/html',
    'text/plain','application/octet-stream','application/x-ndjson','application/xml',
    'text/xml','application/gzip',
}
KNOWN_EVENTS = {
    'response.created','response.in_progress','response.queued',
    'response.output_item.added','response.output_item.done',
    'response.content_part.added','response.content_part.done',
    'response.output_text.delta','response.output_text.done',
    'response.reasoning_summary_part.added','response.reasoning_summary_part.done',
    'response.reasoning_summary_text.delta','response.reasoning_summary_text.done',
    'response.refusal.delta','response.refusal.done','response.completed',
    'response.failed','response.incomplete','error',
}

def header(headers, name):
    # HTTPMessage is case-insensitive; simple dict mocks may not be.
    value = headers.get(name)
    if value is None:
        for key, candidate in headers.items():
            if str(key).lower() == name.lower():
                value = candidate
                break
    return value if isinstance(value, str) else ''

def mime_type(headers):
    return header(headers, 'Content-Type').split(';', 1)[0].strip().lower()

def response_metadata(response, diag):
    headers = getattr(response, 'headers', {}) or {}
    status = getattr(response, 'status', None)
    if not isinstance(status, int):
        status = getattr(response, 'code', None)
    diag['http_status'] = status if type(status) is int and 100 <= status <= 599 else None
    raw = header(headers, 'Content-Type')
    mime = mime_type(headers)
    diag['content_type_header_present'] = any(str(k).lower() == 'content-type' for k in headers.keys())
    diag['content_type'] = (mime if mime in KNOWN_MIME else 'OTHER') if mime else None
    diag['content_type_mode'] = 'SSE_HEADER' if mime == 'text/event-stream' else ('MISSING_OR_EMPTY' if not raw.strip() else 'NON_SSE_HEADER')
    # An empty media type with nonempty parameters is invalid, not absent.
    if raw.strip() and not mime:
        diag['content_type_mode'] = 'NON_SSE_HEADER'
    encoding = header(headers, 'Content-Encoding').strip().lower()
    diag['content_encoding'] = encoding if encoding in {'gzip','deflate','br','zstd','identity'} else ('OTHER' if encoding else None)
    for name in ('X-Request-ID', 'X-OAI-Request-ID'):
        value = header(headers, name).strip()
        if value:
            diag['request_id_header'] = name.lower()
            if re.fullmatch(r'req_[A-Za-z0-9_-]{8,120}|[0-9a-fA-F]{32}|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', value):
                diag['request_id'] = value
            else:
                diag['request_id_sha256'] = hashlib.sha256(value.encode('utf-8', errors='replace')).hexdigest()
            break
    return diag

def check_time(cancel, deadline):
    if cancel.is_set():
        raise ProbeError('CANCELLED')
    if time.monotonic() > deadline:
        raise ProbeError('INFERENCE_TIMEOUT')

MAX_SSE_LINE = 16 * 1024 * 1024
MAX_SSE_EVENT = 16 * 1024 * 1024
MAX_SSE_STREAM = 128 * 1024 * 1024

def sse_events(response, cancel, deadline, diag=None):
    data = []
    event_size = 0
    size = 0
    first = True
    while True:
        check_time(cancel, deadline)
        line = response.readline(MAX_SSE_LINE + 1)
        check_time(cancel, deadline)
        if not line:
            break
        size += len(line)
        if diag is not None:
            diag['stream_bytes_read'] = size
            diag['stream_max_line_bytes'] = max(diag.get('stream_max_line_bytes', 0), len(line))
        if len(line) > MAX_SSE_LINE or size > MAX_SSE_STREAM:
            if diag is not None:
                diag['stream_limit_kind'] = 'LINE' if len(line) > MAX_SSE_LINE else 'TOTAL'
                diag['stream_limit_bytes'] = MAX_SSE_LINE if len(line) > MAX_SSE_LINE else MAX_SSE_STREAM
            raise ProbeError('STREAM_TOO_LARGE')
        if first:
            first = False
            if line.startswith(b'\xef\xbb\xbf'):
                line = line[3:]
        line = line.rstrip(b'\r\n')
        if not line:
            if data:
                raw = b'\n'.join(data)
                data = []
                event_size = 0
                if raw == b'[DONE]':
                    if diag is not None:
                        diag['done_sentinel_seen'] = True
                    return
                try:
                    obj = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise ProbeError('INVALID_STREAM_JSON') from None
                if not isinstance(obj, dict) or not isinstance(obj.get('type'), str):
                    raise ProbeError('INVALID_STREAM_JSON')
                yield obj
        elif line.startswith(b'data:') or line == b'data':
            field = line[5:] if line.startswith(b'data:') else b''
            field = field[1:] if field.startswith(b' ') else field
            event_size += len(field) + 1
            if event_size > MAX_SSE_EVENT:
                if diag is not None:
                    diag['stream_limit_kind'] = 'EVENT'
                    diag['stream_limit_bytes'] = MAX_SSE_EVENT
                raise ProbeError('STREAM_TOO_LARGE')
            data.append(field)
        elif line.startswith((b':', b'event:', b'id:', b'retry:')) or line in (b'event', b'id', b'retry'):
            continue
        elif line.lstrip().startswith((b'<', b'{', b'[')) or b':' not in line:
            # Raw JSON/HTML or a non-SSE text response must never become PASS.
            raise ProbeError('INVALID_STREAM_FORMAT')
        # Unknown SSE fields are ignored; an actual typed event is still required.
    if data:
        raise ProbeError('STREAM_TRUNCATED')

def consume_stream(events, diag=None, marker='HUNGPV_GPT2API_OK'):
    text = []
    for event in events:
        typ = event.get('type')
        if not isinstance(typ, str):
            raise ProbeError('INVALID_STREAM_JSON')
        if diag is not None:
            diag['stream_event_count'] = diag.get('stream_event_count', 0) + 1
            diag['last_event_type'] = typ if typ in KNOWN_EVENTS else 'OTHER'
            diag['stream_format'] = 'SSE_TYPED_EVENT'
        if typ == 'response.output_text.delta' and isinstance(event.get('delta'), str):
            text.append(event['delta'])
        elif typ in {'response.failed', 'response.incomplete', 'error'}:
            r = event.get('response')
            err = r.get('error') if isinstance(r, dict) else event.get('error')
            raw_code = event.get('code') or (err.get('code') if isinstance(err, dict) else err)
            raise ProbeError(safe_code(raw_code) if raw_code else 'RESPONSE_NOT_COMPLETED')
        elif typ == 'response.completed':
            r = event.get('response')
            if not isinstance(r, dict) or r.get('status') not in (None, 'completed'):
                raise ProbeError('RESPONSE_NOT_COMPLETED')
            if diag is not None:
                diag['response_completed'] = True
            final = []
            output = r.get('output') or []
            if not isinstance(output, list):
                raise ProbeError('INVALID_COMPLETED_RESPONSE')
            for item in output:
                if isinstance(item, dict) and item.get('type') == 'message':
                    content = item.get('content') or []
                    if not isinstance(content, list):
                        raise ProbeError('INVALID_COMPLETED_RESPONSE')
                    for c in content:
                        if isinstance(c, dict) and c.get('type') == 'output_text' and isinstance(c.get('text'), str):
                            final.append(c['text'])
            answer = ''.join(final) or ''.join(text)
            if not answer.strip():
                raise ProbeError('EMPTY_COMPLETED_RESPONSE')
            # The final text wins when available, but conflicting sources are not accepted.
            if final and text and ''.join(final).strip() != ''.join(text).strip():
                raise ProbeError('FINAL_DELTA_TEXT_MISMATCH')
            return answer.strip() == marker
    raise ProbeError('STREAM_NO_COMPLETION')

def inspect_stream(response, cancel, deadline, diag, marker='HUNGPV_GPT2API_OK'):
    response_metadata(response, diag)
    diag.update(stream_event_count=0, stream_bytes_read=0, response_completed=False,
                done_sentinel_seen=False, stream_format='NOT_VERIFIED')
    status = diag['http_status']
    if status is None:
        raise ProbeError('HTTP_STATUS_UNAVAILABLE')
    if not 200 <= status < 300:
        raise ProbeError('HTTP_STATUS_NOT_SUCCESS', status)
    if diag['content_type_mode'] == 'NON_SSE_HEADER':
        raise ProbeError('UNEXPECTED_STREAM_CONTENT_TYPE', status)
    # OpenAI's documented devkit permits a missing/empty Content-Type on the
    # direct route. No other explicit MIME type is treated as SSE.
    try:
        exact = consume_stream(sse_events(response, cancel, deadline, diag), diag, marker)
        check_time(cancel, deadline)
        return exact
    except ProbeError as exc:
        raise ProbeError(exc.code, exc.http if exc.http is not None else status) from None
    except HTTPException:
        raise ProbeError('STREAM_INTERRUPTED', status) from None
    except (OSError, TimeoutError):
        raise ProbeError('NETWORK_OR_TIMEOUT', status) from None
