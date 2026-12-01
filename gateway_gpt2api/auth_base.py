"""HungPV GPT2API account probe. Official SIWC OAuth, local personal use only."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, queue, secrets, ssl, struct, sys, threading, time, uuid, webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler, HTTPSHandler, ProxyHandler
from urllib.error import HTTPError, URLError
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import jwt

VERSION = '1.0-Gateway'
APP = 'HungPV GPT2API Gateway'
AUTH = 'https://auth.openai.com'
RESOURCE = 'https://api.openai.com/v1'
SCOPE = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
MARKER = 'HUNGPV_GPT2API_OK'
BASE = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'HungPV' / 'GPT2API_AccountTest'
from stream_probe import (ProbeError, safe_code, error_code, response_metadata,
                          sse_events, consume_stream, inspect_stream)

def utc(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def b64(data): return base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')
def challenge(verifier): return b64(hashlib.sha256(verifier.encode('ascii')).digest())
def atomic_json(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('x',encoding='utf-8') as f:
            json.dump(value,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if temp.exists(): temp.unlink()

def load_registration():
    p=BASE/'registration.json'
    if p.exists():
        v=json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(v,dict) or not isinstance(v.get('host_id'),str) or not v['host_id'].startswith('urn:uuid:'):
            raise ProbeError('LOCAL_REGISTRATION_INVALID')
        if v.get('client_id') and not valid_client(v['client_id']): raise ProbeError('LOCAL_REGISTRATION_INVALID')
        return v
    v={'host_id':'urn:uuid:'+str(uuid.uuid4())}
    atomic_json(p,v); return v

def valid_client(value):
    return isinstance(value,str) and value.startswith('oaiapp_') and 8<len(value)<=256 and all(c.isascii() and (c.isalnum() or c in '_-') for c in value)

def subject_hash(host, subject): return hashlib.sha256((host+'\0'+subject).encode()).hexdigest()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

OPENER=build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), NoRedirect())
ALLOWED={AUTH+'/api/accounts/oauth/token',AUTH+'/.well-known/jwks.json',RESOURCE+'/models',RESOURCE+'/responses'}

def chat_model_allowed(model):
    return isinstance(model, str) and bool(model.strip()) and not any(
        word in model.casefold() for word in ('codex', 'work'))

def remote(url, *, token=None, form=None, payload=None, stream=False, diagnostics=None):
    if url not in ALLOWED: raise ProbeError('ENDPOINT_NOT_ALLOWED')
    if url == RESOURCE+'/responses' and (not isinstance(payload, dict) or not chat_model_allowed(payload.get('model')) or ('mode' in payload and not chat_model_allowed(payload['mode']))):
        raise ProbeError('GPT_CHAT_ONLY_POLICY')
    headers={'Accept':'text/event-stream' if stream else 'application/json','User-Agent':'HungPV-GPT2API-AccountTest/'+VERSION}
    data=None
    if token: headers['Authorization']='Bearer '+token
    if form is not None:
        headers['Content-Type']='application/x-www-form-urlencoded'; data=urlencode(form).encode()
    if payload is not None:
        headers['Content-Type']='application/json'; data=json.dumps(payload).encode()
    try:
        response=OPENER.open(Request(url,data=data,headers=headers),timeout=45)
        if diagnostics is not None: response_metadata(response,diagnostics)
        return response
    except HTTPError as e:
        code='UNCLASSIFIED_REMOTE_ERROR'
        try:
            if diagnostics is not None: response_metadata(e,diagnostics)
            obj=json.loads(e.read(65536)); code=error_code(obj)
        except Exception: pass
        finally: e.close()
        raise ProbeError(code,e.code) from None
    except (URLError, TimeoutError, OSError): raise ProbeError('NETWORK_OR_TLS_ERROR') from None

def remote_json(url,**kw):
    with remote(url,**kw) as response:
        data=response.read(2_000_001)
        if len(data)>2_000_000: raise ProbeError('RESPONSE_TOO_LARGE')
    try: obj=json.loads(data)
    except (ValueError,UnicodeError): raise ProbeError('INVALID_JSON') from None
    if not isinstance(obj,dict): raise ProbeError('INVALID_JSON')
    return obj

def parse_callback(target,state,expected_client):
    p=urlsplit(target)
    if p.path!='/auth/callback' or p.fragment: raise ProbeError('INVALID_CALLBACK_PATH')
    q=parse_qs(p.query,keep_blank_values=True,max_num_fields=30)
    def get(k):
        a=q.get(k,[])
        if len(a)>1: raise ProbeError('DUPLICATE_CALLBACK_FIELD')
        return a[0] if a else ''
    if not hmac.compare_digest(get('state').encode(),state.encode()): raise ProbeError('STATE_MISMATCH')
    if get('error'): raise ProbeError(safe_code(get('error')))
    client=get('client_id') or expected_client
    if not valid_client(client) or (expected_client and expected_client!=client): raise ProbeError('ISSUED_CLIENT_INVALID')
    code=get('code')
    if not code or len(code)>8192: raise ProbeError('AUTH_CODE_MISSING')
    return client,code

def wait_oauth(reg,cancel,progress):
    state=secrets.token_urlsafe(32); nonce=secrets.token_urlsafe(32); verifier=secrets.token_urlsafe(48)
    result=[]; expected=reg.get('client_id')
    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            super().setup(); self.connection.settimeout(3)
        def log_message(self,*args): pass
        def do_GET(self):
            if urlsplit(self.path).path!='/auth/callback':
                self.send_error(404); return
            try:
                parsed=parse_callback(self.path,state,expected)
            except (ProbeError,ValueError) as exc:
                err=exc if isinstance(exc,ProbeError) else ProbeError('INVALID_CALLBACK')
                # Unrelated/malicious requests must not consume the pending authorization.
                if err.code=='STATE_MISMATCH': self.send_error(400,'Invalid state'); return
                result.append(err); ok=False
            else: result.append(parsed); ok=True
            body=('Authorization received. Return to HungPV to see the verified result.' if ok else 'Authorization not completed. Return to HungPV.').encode()
            self.send_response(200 if ok else 400); self.send_header('Content-Type','text/plain; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Referrer-Policy','no-referrer'); self.end_headers()
            try: self.wfile.write(body)
            except OSError: pass
    with HTTPServer(('127.0.0.1',0),Callback) as server:
        server.timeout=.25
        redirect=f'http://127.0.0.1:{server.server_port}/auth/callback'
        params={'client_id':expected or 'dynamic_agent_client','ext_agent_host_id':reg['host_id'],'response_type':'code','redirect_uri':redirect,'scope':SCOPE,'resource':RESOURCE,'state':state,'nonce':nonce,'code_challenge_method':'S256','code_challenge':challenge(verifier)}
        if not expected: params['agent_name_hint']=APP
        progress('browser','WAIT','Đang chờ bạn đăng nhập và cấp quyền trong trình duyệt (tối đa 5 phút).')
        if not webbrowser.open(AUTH+'/api/accounts/authorize?'+urlencode(params),new=1): raise ProbeError('BROWSER_OPEN_FAILED')
        deadline=time.monotonic()+300
        while not result and time.monotonic()<deadline and not cancel.is_set(): server.handle_request()
    if cancel.is_set(): raise ProbeError('CANCELLED')
    if not result: raise ProbeError('CALLBACK_TIMEOUT')
    if isinstance(result[0],ProbeError): raise result[0]
    client,code=result[0]
    return client,code,verifier,redirect,nonce

def verify_id_token(token,client,nonce,jwks):
    if not isinstance(token,str) or not token: raise ProbeError('ID_TOKEN_MISSING')
    try:
        header=jwt.get_unverified_header(token)
        if header.get('alg')!='RS256' or not isinstance(header.get('kid'),str): raise ValueError()
        keys=[k for k in jwks.get('keys',[]) if k.get('kid')==header['kid'] and k.get('kty')=='RSA' and k.get('use','sig')=='sig' and k.get('alg','RS256')=='RS256']
        if len(keys)!=1: raise ValueError()
        key=jwt.PyJWK.from_dict(keys[0],algorithm='RS256').key
        claims=jwt.decode(token,key,algorithms=['RS256'],audience=client,issuer=AUTH,options={'require':['iss','aud','exp','iat','sub','nonce']})
        if claims.get('azp',client)!=client or (isinstance(claims['aud'],list) and len(claims['aud'])>1 and claims.get('azp')!=client): raise ValueError()
        if not isinstance(claims['nonce'],str) or not hmac.compare_digest(claims['nonce'].encode(),nonce.encode()): raise ValueError()
        if not isinstance(claims['sub'],str) or not claims['sub']: raise ValueError()
        return claims
    except Exception: raise ProbeError('ID_TOKEN_VERIFICATION_FAILED') from None

def get_models(obj):
    models=obj.get('models')
    if not isinstance(models,list): raise ProbeError('MODEL_CATALOG_UNEXPECTED')
    items=[]; seen=set()
    for item in models:
        if not isinstance(item,dict) or item.get('visibility')!='list': continue
        slug=item.get('slug'); name=item.get('display_name')
        if not chat_model_allowed(slug) or ('mode' in item and item['mode'] is not None and not chat_model_allowed(item['mode'])): continue
        if isinstance(slug,str) and slug and len(slug)<=200 and all(c.isascii() and (c.isalnum() or c in '-_.:') for c in slug) and slug not in seen:
            items.append((slug,name if isinstance(name,str) and len(name)<=150 and name.isprintable() else slug)); seen.add(slug)
    if not items: raise ProbeError('NO_VISIBLE_MODELS')
    return items

