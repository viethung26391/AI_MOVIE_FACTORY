"""Explicit observation-only check using the existing Center SDK.

Part of the next consolidated Studio upgrade; not an installer. Center issues
the scoped ai_movie_factory credential. Never read AFF/admin credentials,
register tools, open a dashboard, start a service or send AI jobs.
"""
import argparse
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from app.cp07_hub_boundary import inspect_center, HubNotReady, CENTER_SOURCE_COMMIT

SDK_HASHES = {
    'hub/__init__.py':'f1810e0aa63c3a90df112f764c8dac20ae5d9e1b38425c2a898f371e8b0c4b65',
    'hub/artifact_handoff.py':'2d2a8e8cc4d7a19b141d97c89a77af7df6887ea2c32ed469d36d33fd59b49088',
    'hub/connect_sdk.py':'3254f61c3a7de3d0041a7a25899959c363337688f70ac7933642b5332e54684c',
    'hub/local_auth.py':'37f6992350774df737587aac54620cf0706509938bbf850a93bef53cd763339d',
}

def physical(path):
    path=Path(path)
    if not path.is_absolute():raise HubNotReady('CENTER_ABSOLUTE_PATH_REQUIRED')
    if path.resolve(strict=True)!=path:raise HubNotReady('CENTER_PATH_ALIAS_REJECTED')
    for p in (path,*path.parents):
        if p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&1024:
            raise HubNotReady('CENTER_REPARSE_REJECTED')
    return path

def verified_sources(root):
    root=physical(root)
    result={}
    for name,digest in SDK_HASHES.items():
        path=physical(root/name)
        if not path.is_file() or path.stat().st_size>256*1024:raise HubNotReady('CENTER_SDK_SOURCE_INVALID')
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise HubNotReady('CENTER_SDK_SHA256_MISMATCH')
        result[name]=raw
    return result

def load_sdk(root):
    # Standalone CLI only: do not alter a running Studio's module namespace.
    # Execute the exact checked source bytes, never an unchecked pyc or SDK copy.
    sources=verified_sources(root)
    if any(k=='hub' or k.startswith('hub.') for k in sys.modules):
        raise HubNotReady('CENTER_SDK_MODULE_ALREADY_LOADED')
    loaded=[]
    try:
        for name,raw in sources.items():
            pkg=name=='hub/__init__.py'
            module_name='hub' if pkg else 'hub.'+Path(name).stem
            spec=importlib.util.spec_from_file_location(module_name,Path(root)/name,
                submodule_search_locations=[] if pkg else None)
            module=importlib.util.module_from_spec(spec)
            sys.modules[module_name]=module;loaded.append(module_name)
            exec(compile(raw,str(Path(root)/name),'exec'),module.__dict__)
        return sys.modules['hub.connect_sdk'].GatewayClient,sys.modules['hub.local_auth'].dpapi
    except BaseException:
        for name in reversed(loaded):sys.modules.pop(name,None)
        raise

def main():
    parser=argparse.ArgumentParser(description='Kiểm tra Gateway Center chỉ đọc; không sản xuất AI.')
    parser.add_argument('--sdk-root',required=True,help='Thư mục vật lý bản Center đã kiểm toán, chứa hub/')
    parser.add_argument('--credential',required=True,help='Tệp DPAPI của riêng ai_movie_factory')
    args=parser.parse_args()
    try:
        client_class,dpapi=load_sdk(args.sdk_root)
        p=physical(args.credential)
        if not p.is_file() or not 0<p.stat().st_size<=8192:raise HubNotReady('CENTER_CREDENTIAL_INVALID')
        token=dpapi(p.read_bytes(),False).decode('ascii')
        if not re.fullmatch(r'hc_[A-Za-z0-9_-]{43}',token):raise HubNotReady('CENTER_TOOL_TOKEN_REQUIRED')
        report=inspect_center(client_class(token),required_providers=('gpt','muse'))
        print(json.dumps(dict(report, sdk_source_commit=CENTER_SOURCE_COMMIT),ensure_ascii=False))
    except Exception:
        raise SystemExit('CENTER PREFLIGHT BLOCKED: kiểm tra SHA-256 SDK, token riêng và trạng thái Center; không gửi AI.') from None

if __name__=='__main__':main()
