"""Same-user Windows managed gateway transport. Never logs or exports secrets."""
from __future__ import annotations
import ctypes, json, os, re, socket, tempfile, urllib.request, urllib.error, struct, subprocess, sys, secrets
from pathlib import Path

PORT=8766
PROTOCOL='HUNGPV_GPT_CONTROL_V1'
MAX_REPLY=24_000_000
class ManagedError(RuntimeError): pass

def home():
    return Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'HungPV' / 'GPT2API_Gateway'

def atomic(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.managed-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def dpapi(data,protect):
    if os.name!='nt':raise ManagedError('WINDOWS_DPAPI_REQUIRED')
    from ctypes import wintypes as w
    class Blob(ctypes.Structure):
        _fields_=[('cbData',w.DWORD),('pbData',ctypes.POINTER(ctypes.c_ubyte))]
    crypt=ctypes.WinDLL('crypt32',use_last_error=True); kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data); src=Blob(len(data),buf);out=Blob()
    fn=crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    fn.argtypes=[ctypes.POINTER(Blob),w.LPCWSTR if protect else ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,w.DWORD,ctypes.POINTER(Blob)];fn.restype=w.BOOL
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(out)):raise ManagedError('DPAPI_FAILED')
    try:return ctypes.string_at(out.pbData,out.cbData)
    finally:kernel.LocalFree(ctypes.cast(out.pbData,ctypes.c_void_p))

def write_descriptor(path,data):atomic(path,dpapi(json.dumps(data,separators=(',',':')).encode(),True))
def read_descriptor(path=None):
    p=Path(path or home()/'managed_connection.dpapi')
    try:
        if p.stat().st_size>65536:raise ValueError()
        d=json.loads(dpapi(p.read_bytes(),False))
        if not isinstance(d,dict) or d.get('protocol')!=PROTOCOL or d.get('port')!=PORT:raise ValueError()
        for key in ('admin_key','api_key'):
            if not isinstance(d.get(key),str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,100}',d[key]):raise ValueError()
        for key in ('instance','gateway_id'):
            if not isinstance(d.get(key),str) or not re.fullmatch(r'[a-f0-9]{32}',d[key]):raise ValueError()
        return d
    except Exception:raise ManagedError('MANAGED_CONNECTION_NOT_AVAILABLE') from None

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request(path,token,body=None,port=PORT,timeout=5):
    from .center_only_policy import require_legacy_allowed
    require_legacy_allowed('GPT_LOCAL_MANAGEMENT')
    if port not in (PORT,18610):raise ManagedError('PORT_INVALID')
    if not isinstance(path,str) or not path.startswith('/') or path.startswith('//'):raise ManagedError('PATH_INVALID')
    data=None if body is None else json.dumps(body,separators=(',',':'),ensure_ascii=False).encode()
    headers={'Accept':'application/json','Content-Type':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=data,headers=headers,method='GET' if data is None else 'POST')
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(req,timeout=timeout) as r:
            raw=r.read(MAX_REPLY+1)
            if len(raw)>MAX_REPLY:raise ManagedError('REPLY_TOO_LARGE')
            obj=json.loads(raw)
            if not isinstance(obj,dict):raise ManagedError('BAD_REPLY')
            return obj
    except urllib.error.HTTPError as e:
        try:code=json.loads(e.read(4096)).get('error','')
        except Exception:code=''
        if not isinstance(code,str) or not re.fullmatch('[A-Za-z0-9_]{1,100}',code):code='HTTP_ERROR'
        raise ManagedError(f'HTTP_{e.code}_{code}') from None
    except ManagedError:raise
    except Exception:raise ManagedError('GATEWAY_UNREACHABLE') from None

def port_busy(port=PORT):
    with socket.socket() as s:s.settimeout(.5);return s.connect_ex(('127.0.0.1',port))==0

def status(descriptor=None):
    d=descriptor or read_descriptor();r=request('/control/v1/status',d['admin_key'])
    if r.get('protocol')!=PROTOCOL or r.get('instance')!=d['instance'] or r.get('gateway_id')!=d['gateway_id']:raise ManagedError('GATEWAY_IDENTITY_MISMATCH')
    return r

def action(descriptor,name,**data):
    return request('/control/v1/action',descriptor['admin_key'],{'action':name,'instance':descriptor['instance'],**data},timeout=15)

# Local API keys are independent of ChatGPT OAuth sessions. No plaintext fallback.
def key_valid(value):
    return isinstance(value,str) and 20<=len(value)<=256 and all(33<=ord(c)<=126 for c in value)

def save_local_keys(path,values):
    if not isinstance(values,dict) or not values or not all(isinstance(k,str) and key_valid(v) for k,v in values.items()):raise ManagedError('INVALID_LOCAL_KEY')
    atomic(path,dpapi(json.dumps(values,separators=(',',':')).encode(),True))

def load_local_keys(path):
    path=Path(path)
    try:
        if path.stat().st_size>65536:raise ValueError()
        data=json.loads(dpapi(path.read_bytes(),False))
        if not isinstance(data,dict) or not data or not all(isinstance(k,str) and key_valid(v) for k,v in data.items()):raise ValueError()
        return data
    except Exception:raise ManagedError('LOCAL_KEY_CANNOT_DECRYPT') from None

def persistent_api_key(root):
    path=Path(root)/'local_api_key.dpapi'
    if path.exists():
        data=load_local_keys(path)
        if set(data)!={'api_key'} or not re.fullmatch(r'[A-Za-z0-9_-]{40,100}',data['api_key']):raise ManagedError('LOCAL_KEY_INVALID')
        return data['api_key']
    key=secrets.token_urlsafe(32);save_local_keys(path,{'api_key':key});return key
