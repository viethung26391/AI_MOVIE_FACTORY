"""HungPV Movie ZIP 1.0: deterministic, strict, non-executable import/export."""
from __future__ import annotations
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile
from datetime import datetime, timezone
from typing import Any

CONTRACT = 'HUNGPV_MOVIE_ZIP'
SCHEMA_VERSION = '1.0'
MAX_ZIP = 40 * 1024 * 1024
MAX_ENTRY = 12 * 1024 * 1024
MAX_TOTAL_UNPACKED = 48 * 1024 * 1024
MAX_FILES = 40
ALLOWED = re.compile(r'^[a-zA-Z0-9_./-]+$')
ALLOWED_OUT = {'result.json', 'preview.md', 'changes.json', 'report/review_required.json'}
VALID_MODES = {'FULL_MOVIE','TV_SERIES','SHORT_FILM','ANIMATED_REELS','VERTICAL_MINI_SERIES','TRAILER','MOVIE_TO_REELS','ANIMATION','FACEBOOK_REELS','SHORTS_TIKTOK','AFFILIATE','UGC','PRODUCT_AD','PRODUCT_DEMO','DOCUMENTARY','EDUCATION','MUSIC_VIDEO'}
TASK_TYPES = {'STORY_PACKAGE','SCENE_REVISION','CHARACTER_MASTER','ENVIRONMENT_MASTER','STORYBOARD','MUSE_PROMPTS','PRODUCTION_PACKAGE'}

class ContractError(ValueError):
    pass

def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _check_path(name: str):
    if not name or name.startswith('/') or '\\' in name or ':' in name or any(p in ('','..','.') for p in name.split('/')) or not ALLOWED.fullmatch(name):
        raise ContractError(f'Tên file không an toàn: {name!r}')

def make_zip(path: Path, metadata: dict, files: dict[str, Any]) -> Path:
    if 'manifest.json' in files:
        raise ContractError('manifest.json dành riêng cho bộ đóng gói')
    contents = {}
    for name, val in files.items():
        _check_path(name)
        contents[name] = val if isinstance(val, bytes) else (val.encode('utf-8') if isinstance(val, str) else dump_json(val))
        if len(contents[name]) > MAX_ENTRY:
            raise ContractError(f'File quá lớn: {name}')
    manifest = dict(metadata)
    manifest.update({'contract':CONTRACT,'schema_version':SCHEMA_VERSION,'created_at':utcnow(),
                     'files':[{'path':n,'sha256':sha256(v),'bytes':len(v)} for n,v in sorted(contents.items())]})
    contents['manifest.json']=dump_json(manifest)
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=7) as z:
        for name, content in sorted(contents.items()):
            z.writestr(name,content)
    return path

def load_zip(path: Path, expected_type: str | None = None) -> tuple[dict,dict[str,bytes]]:
    p=Path(path)
    if not p.is_file() or p.stat().st_size>MAX_ZIP:
        raise ContractError('ZIP không tồn tại hoặc vượt giới hạn 40 MB')
    try:
        with zipfile.ZipFile(p) as z:
            infos=z.infolist()
            if not infos or len(infos)>MAX_FILES or len({i.filename for i in infos}) != len(infos):
                raise ContractError('Danh sách file ZIP bất thường/trùng tên')
            total=0; contents={}
            for info in infos:
                name=info.filename
                _check_path(name)
                if info.is_dir() or info.file_size>MAX_ENTRY or info.flag_bits & 0x1:
                    raise ContractError('ZIP chứa folder, file quá lớn hoặc file mã hóa')
                total += info.file_size
                if total>MAX_TOTAL_UNPACKED:
                    raise ContractError('Tổng dung lượng giải nén vượt giới hạn')
                # No extraction to disk; reject symlinks/non-regular Unix entries.
                mode=(info.external_attr >> 16) & 0o170000
                if mode not in (0,0o100000):
                    raise ContractError('ZIP có mục không phải file thông thường')
                with z.open(info) as f:
                    data=f.read(MAX_ENTRY+1)
                if len(data)!=info.file_size:
                    raise ContractError('Kích thước file ZIP không hợp lệ')
                contents[name]=data
    except (zipfile.BadZipFile, OSError, RuntimeError) as ex:
        raise ContractError(f'ZIP không hợp lệ: {ex}') from ex
    if 'manifest.json' not in contents:
        raise ContractError('Thiếu manifest.json')
    try:
        manifest=json.loads(contents['manifest.json'])
    except (ValueError,UnicodeError) as ex:
        raise ContractError('Manifest không phải JSON UTF-8') from ex
    if manifest.get('contract')!=CONTRACT or manifest.get('schema_version')!=SCHEMA_VERSION:
        raise ContractError('Sai loại hoặc phiên bản schema ZIP')
    if expected_type and manifest.get('package_type')!=expected_type:
        raise ContractError(f'Yêu cầu ZIP {expected_type}, nhận {manifest.get("package_type")}')
    listed=manifest.get('files',[])
    if not isinstance(listed,list) or {i.get('path') for i in listed if isinstance(i,dict)} != (set(contents)-{'manifest.json'}):
        raise ContractError('Manifest không khớp danh sách file')
    for item in listed:
        name=item['path']
        if item.get('bytes')!=len(contents[name]) or item.get('sha256')!=sha256(contents[name]):
            raise ContractError(f'SHA-256 hoặc kích thước sai: {name}')
    return manifest,contents

def get_json(files: dict[str,bytes], name:str):
    if name not in files:
        raise ContractError(f'Thiếu {name}')
    try:
        return json.loads(files[name].decode('utf-8'))
    except (ValueError,UnicodeError) as ex:
        raise ContractError(f'{name} không phải JSON UTF-8') from ex

def _text(obj:dict,key:str,max_len:int=15000,required=False):
    v=obj.get(key,'')
    if not isinstance(v,str) or len(v)>max_len or (required and not v.strip()):
        raise ContractError(f'Trường {key} phải là chuỗi phù hợp')
    return v

def validate_result(result:dict):
    """Allowlisted data only, no arbitrary code, no media from ZIP in R1."""
    if not isinstance(result,dict):
        raise ContractError('result.json phải là object')
    for key in ('project_id','request_id','task_type'):
        _text(result,key,140,True)
    if result['task_type'] not in TASK_TYPES:
        raise ContractError('task_type không hợp lệ')
    if not isinstance(result.get('base_revision'),int) or result['base_revision']<0:
        raise ContractError('base_revision không hợp lệ')
    caps={'characters':200,'environments':200,'scenes':400,'shots':1200}
    for k,lim in caps.items():
        arr=result.get(k,[])
        if not isinstance(arr,list) or len(arr)>lim:
            raise ContractError(f'Danh sách {k} sai kiểu/quá nhiều')
        seen=set()
        for item in arr:
            if not isinstance(item,dict): raise ContractError(f'{k} chứa item không phải object')
            key=_text(item,'key',120,True)
            if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,119}',key):
                raise ContractError(f'{k} key không hợp lệ: {key}')
            if key in seen: raise ContractError(f'{k} trùng key: {key}')
            seen.add(key)
            if k in ('characters','environments'):
                _text(item,'name',240,True)
                _text(item,'description',6000)
                if 'existing_id' in item: _text(item,'existing_id',100)
            if k=='scenes':
                _text(item,'title',240,True)
                _text(item,'script',20000)
                _text(item,'episode_id',30,True)
                if 'existing_id' in item: _text(item,'existing_id',100)
                if not isinstance(item.get('estimated_seconds',0),(int,float)) or not 0<=item.get('estimated_seconds',0)<=10800:
                    raise ContractError('Thời lượng Scene không hợp lệ')
                for field in ('character_keys','dialogues'):
                    if not isinstance(item.get(field,[]),list): raise ContractError(f'{field} phải là array')
                for dia in item.get('dialogues',[]):
                    if not isinstance(dia,dict): raise ContractError('Dialogue phải là object')
                    _text(dia,'speaker_key',120,True)
                    _text(dia,'text',3000,True)
            if k=='shots':
                _text(item,'scene_key',120,True)
                _text(item,'prompt',12000,True)
                if not isinstance(item.get('estimated_seconds',10),(int,float)) or not 0<item.get('estimated_seconds',10)<=180:
                    raise ContractError('Thời lượng Shot không hợp lệ')
                if not isinstance(item.get('character_keys',[]),list):raise ContractError('Shot character_keys sai kiểu')
    return result
