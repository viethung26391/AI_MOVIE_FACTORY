"""Validated multimedia package protocol 2.0 for offline ChatGPT Web ZIP bridge.

A package is untrusted. It never carries executable code or account credentials.
Media paths are allowlisted, ZIP members are streamed and hash checked, and every
reference is verified against its owner before the package can be staged.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from .contracts import CONTRACT, ContractError, dump_json, utcnow, validate_result, sha256

VERSION = '2.0'
MAX_ZIP_BYTES = 512 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
MAX_MEDIA = 12 * 1024 * 1024
MAX_DOCUMENT = 3 * 1024 * 1024
MAX_FILES = 2300
MAX_RATIO = 200
REQUIRED_DOCS = (
    'script/story_bible.md', 'script/screenplay.md', 'script/continuity.md',
    'script/audio_plan.md', 'qc/checklist.json', 'skills/skill_report.json'
)
MEDIA_TYPES = {'.png', '.jpg', '.jpeg', '.webp'}
SAFE_ID = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,119}$')
SAFE_PATH = re.compile(r'^[A-Za-z0-9_./-]+$')


def _check_member(name):
    if (not isinstance(name, str) or not name or len(name) > 260 or
            not SAFE_PATH.fullmatch(name) or name.startswith('/') or
            any(x in ('', '.', '..') for x in name.split('/')) or '\\' in name):
        raise ContractError('Đường dẫn ZIP không an toàn: ' + str(name)[:160])


def _hash_stream(fd):
    digest = hashlib.sha256()
    count = 0
    while True:
        block = fd.read(1024 * 1024)
        if not block:
            break
        count += len(block)
        digest.update(block)
    return count, digest.hexdigest()


def _valid_image(data):
    return (data.startswith(b'\x89PNG\r\n\x1a\n') or
            data.startswith(b'\xff\xd8\xff') or
            (data.startswith(b'RIFF') and data[8:12] == b'WEBP'))


def _validate_plan(plan, members):
    validate_result(plan)
    if plan['task_type'] != 'PRODUCTION_PACKAGE':
        raise ContractError('PRODUCTION_PACKAGE yêu cầu task_type=PRODUCTION_PACKAGE')
    assets = plan.get('assets')
    if not isinstance(assets, list) or not assets:
        raise ContractError('Production Package cần ảnh thật khai báo trong assets')
    if len(assets) > 1800:
        raise ContractError('Có quá nhiều ảnh asset')
    if not plan.get('scenes') or not plan.get('shots'):
        raise ContractError('Thiếu Scene/Shot; không thể lập kế hoạch sản xuất')
    chars = {x['key'] for x in plan['characters']}
    envs = {x['key'] for x in plan['environments']}
    scenes = {x['key'] for x in plan['scenes']}
    shotkeys = {x['key'] for x in plan['shots']}
    keys = set()
    owned = set()
    for a in assets:
        if not isinstance(a, dict): raise ContractError('Asset không phải object')
        key = a.get('asset_key')
        if not isinstance(key, str) or not SAFE_ID.fullmatch(key) or key in keys:
            raise ContractError('Asset key sai/trùng: ' + str(key))
        keys.add(key)
        path = a.get('path')
        _check_member(path)
        if not path.startswith('assets/') or Path(path).suffix.lower() not in MEDIA_TYPES:
            raise ContractError('Ảnh asset phải nằm trong assets/ và có đuôi ảnh hỗ trợ')
        if path not in members:
            raise ContractError('Khai báo ảnh nhưng thiếu file thật: ' + path)
        if not isinstance(a.get('sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', a['sha256']):
            raise ContractError('Asset thiếu SHA-256')
        owner = a.get('owner_type')
        oid = a.get('owner_key')
        if owner == 'character' and oid not in chars: raise ContractError('Asset không có nhân vật: '+str(oid))
        if owner == 'environment' and oid not in envs: raise ContractError('Asset không có bối cảnh: '+str(oid))
        if owner == 'storyboard' and oid not in scenes: raise ContractError('Asset không có Scene: '+str(oid))
        if owner not in ('character', 'environment', 'storyboard'):
            raise ContractError('Loại chủ thể asset không hợp lệ: '+str(owner))
        if not isinstance(a.get('role'), str) or len(a['role']) > 90:
            raise ContractError('Thiếu role ảnh')
        owned.add((owner, oid))
    paths=[a['path'] for a in assets]
    if len(set(paths))!=len(paths):raise ContractError('Một ảnh file không được đăng ký thành nhiều asset khác nhau')
    by_key={a['asset_key']:a for a in assets}

    for c in chars:
        if ('character', c) not in owned: raise ContractError('Thiếu ảnh thật nhân vật: '+c)
    for e in envs:
        if ('environment', e) not in owned: raise ContractError('Thiếu ảnh thật bối cảnh: '+e)
    for s in scenes:
        if ('storyboard', s) not in owned: raise ContractError('Thiếu storyboard ảnh cho Scene: '+s)
    for shot in plan['shots']:
        if shot['scene_key'] not in scenes: raise ContractError('Shot tham chiếu Scene không tồn tại')
        refs = shot.get('reference_asset_keys')
        if not isinstance(refs, list) or not refs or len(refs) > 10 or len(set(refs)) != len(refs):
            raise ContractError('Mỗi Shot cần 1–10 reference_asset_keys đúng thứ tự, không trùng')
        if any(k not in keys for k in refs): raise ContractError('Shot trỏ đến ảnh không có trong ZIP')
        for required_c in shot.get('character_keys',[]):
            if not any(by_key[k]['owner_type']=='character' and by_key[k]['owner_key']==required_c for k in refs):
                raise ContractError('Shot thiếu ảnh reference cho nhân vật: '+required_c)
        required_e=shot.get('environment_key')
        if required_e and not any(by_key[k]['owner_type']=='environment' and by_key[k]['owner_key']==required_e for k in refs):
            raise ContractError('Shot thiếu ảnh reference cho bối cảnh: '+required_e)
        for ref in refs:
            a=by_key[ref]
            if a['owner_type']=='character' and a['owner_key'] not in shot.get('character_keys',[]):
                raise ContractError('Shot reference hình nhân vật không xuất hiện trong Shot')
            if a['owner_type']=='environment' and a['owner_key']!=shot.get('environment_key'):
                raise ContractError('Shot reference hình bối cảnh sai')
            if a['owner_type']=='storyboard' and a['owner_key']!=shot['scene_key']:
                raise ContractError('Shot reference storyboard sai Scene')
        if any(c not in chars for c in shot.get('character_keys', [])):
            raise ContractError('Shot dùng Character Key không tồn tại')
        env = shot.get('environment_key')
        if env and env not in envs: raise ContractError('Shot dùng Environment Key không tồn tại')
        for field in ('camera', 'action', 'lighting', 'audio'):
            if field not in shot or not isinstance(shot[field], (str, dict)):
                raise ContractError('Shot thiếu phần đạo diễn: '+field)
    for scene in plan['scenes']:
        if any(c not in chars for c in scene.get('character_keys', [])):
            raise ContractError('Scene dùng Character Key không tồn tại')
        if scene.get('environment_key') and scene['environment_key'] not in envs:
            raise ContractError('Scene dùng Environment Key không tồn tại')
        for dia in scene.get('dialogues', []):
            if dia['speaker_key'] not in scene.get('character_keys', []):
                raise ContractError('Dialogue speaker không nằm trong Scene')
    for path in REQUIRED_DOCS:
        if path not in members: raise ContractError('Thiếu tài liệu bắt buộc: '+path)
    status = plan.get('production_readiness')
    if status != 'READY_FOR_REVIEW':
        raise ContractError('Gói chưa sẵn sàng để duyệt: production_readiness phải là READY_FOR_REVIEW')
    if plan.get('missing_assets'):
        raise ContractError('Gói khai báo thiếu ảnh; không được đánh dấu PRODUCTION_PACKAGE đầy đủ')
    return plan


def inspect_production_zip(path, expected_type='PRODUCTION_PACKAGE', progress=None, audit=None):
    """Stream-verify every entry; no extraction or large ZIP reads into RAM."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_ZIP_BYTES:
        raise ContractError('Production ZIP không tồn tại hoặc quá 512 MB')
    with zipfile.ZipFile(path, 'r') as z:
        infos = z.infolist()
        if not infos or len(infos) > MAX_FILES: raise ContractError('Số file ZIP bất thường')
        names = [i.filename for i in infos]
        if len(names) != len(set(x.casefold() for x in names)): raise ContractError('ZIP chứa tên file trùng')
        total = 0
        hashed = {}
        for file_ix, info in enumerate(infos, 1):
            name = info.filename
            _check_member(name)
            ext=Path(name).suffix.lower()
            if name.startswith('assets/'):
                if ext not in MEDIA_TYPES:raise ContractError('assets/ chỉ nhận ảnh PNG/JPG/WEBP')
            elif ext not in ('.json','.md','.txt','.srt','.vtt','.csv'):
                raise ContractError('File dữ liệu không hỗ trợ trong ZIP: '+name)
            if info.is_dir() or info.flag_bits & 0x1:
                raise ContractError('Không nhận folder hay file mã hóa trong ZIP')
            mode=(info.external_attr >> 16) & 0o170000
            if mode not in (0,0o100000):raise ContractError('ZIP chứa symbolic link/entry đặc biệt')
            size_limit = MAX_MEDIA if name.startswith('assets/') else MAX_DOCUMENT
            if info.file_size > size_limit:
                raise ContractError('File vượt giới hạn: '+name)
            if info.file_size > max(info.compress_size, 1) * MAX_RATIO:
                raise ContractError('ZIP có tỷ lệ nén bất thường: '+name)
            total += info.file_size
            if total > MAX_UNPACKED: raise ContractError('ZIP giải nén vượt 1 GB')
            with z.open(info) as f:
                n, digest = _hash_stream(f)
            if n != info.file_size: raise ContractError('Kích thước thực không khớp: '+name)
            hashed[name] = (n, digest)
            if progress:
                progress('Kiểm tra ZIP và SHA-256',file_ix,len(infos),'Đã kiểm tra '+str(file_ix)+'/'+str(len(infos))+' tệp')
        if 'manifest.json' not in hashed or 'result.json' not in hashed:
            raise ContractError('Thiếu manifest/result.json')
        try:
            manifest = json.loads(z.read('manifest.json').decode('utf-8'))
            plan = json.loads(z.read('result.json').decode('utf-8'))
        except (ValueError, UnicodeError) as e:
            raise ContractError('manifest/result.json không hợp lệ') from e
        if (manifest.get('contract') != CONTRACT or manifest.get('schema_version') not in (VERSION,'3.0') or
                manifest.get('package_type') != expected_type):
            raise ContractError('ZIP không phải '+expected_type+' schema 2.0')
        listed = manifest.get('files')
        if not isinstance(listed, list) or len(listed)!=len(hashed)-1:
            raise ContractError('Danh sách files manifest không hợp lệ')
        recorded={}
        for entry in listed:
            if not isinstance(entry,dict) or entry.get('path') in recorded:
                raise ContractError('Manifest trùng đường dẫn')
            recorded[entry['path']] = (entry.get('bytes'),entry.get('sha256'))
        if recorded != {k:v for k,v in hashed.items() if k!='manifest.json'}:
            raise ContractError('Có tệp sai hash/kích thước hoặc chưa đăng ký trong manifest')
        for key in ('project_id','request_id','base_revision','task_type'):
            if manifest.get(key) != plan.get(key):
                raise ContractError('Manifest/result không khớp: '+key)
        if audit is not None:audit(manifest,plan,lambda name:json.loads(z.read(name)))
        if manifest['schema_version']=='3.0':
            from .native import validate
            validate(plan,hashed,json.loads(z.read('production/image_jobs.json')),json.loads(z.read('production/storyboard_plan.json')))
        else:
            _validate_plan(plan,hashed)
        referenced_media={a['path'] for a in plan['assets']}
        supplied_media={x for x in hashed if x.startswith('assets/')}
        if supplied_media!=referenced_media:
            raise ContractError('Có ảnh thiếu đăng ký trong result.json hoặc khai báo không nhất quán')
        try:
            with z.open('skills/skill_report.json') as f: skill_report=json.load(f)
            with z.open('qc/checklist.json') as f: qc_report=json.load(f)
            if not isinstance(skill_report,dict) or not isinstance(skill_report.get('skills'),list):
                raise ContractError('skill_report.json không có danh sách skills')
            if not isinstance(qc_report,dict):
                raise ContractError('QC checklist phải là JSON object')
        except (ValueError,UnicodeError) as e:
            raise ContractError('Skills/QC JSON không hợp lệ') from e
        for asset_ix, asset in enumerate(plan['assets'],1):
            if hashed[asset['path']][1] != asset['sha256']:
                raise ContractError('Asset sai SHA-256: '+asset['asset_key'])
            if progress:
                progress('Xác minh ảnh tham chiếu',asset_ix,len(plan['assets']),
                         'Ảnh '+str(asset_ix)+'/'+str(len(plan['assets']))+': '+asset['asset_key'])
            with z.open(asset['path']) as f:
                if not _valid_image(f.read(16)):
                    raise ContractError('Ảnh không có định dạng PNG/JPG/WEBP đúng: '+asset['path'])
            try:
                from PIL import Image
                Image.MAX_IMAGE_PIXELS = 60_000_000
                with z.open(asset['path']) as f:
                    with Image.open(f) as img:
                        if img.width < 64 or img.height < 64:
                            raise ContractError('Ảnh quá nhỏ để làm reference: '+asset['path'])
                        img.verify()
            except (OSError,ValueError,Image.DecompressionBombError) as ex:
                raise ContractError('Ảnh không đọc được: '+asset['path']) from ex
        for req in REQUIRED_DOCS:
            if hashed[req][0] < 8:
                raise ContractError('Tài liệu gần như trống: '+req)
    return manifest, plan


def _file_hash(path):
    with Path(path).open('rb') as f:return _hash_stream(f)[1]


def package_zip(target, metadata, files):
    """Files mapping: name -> raw bytes/JSON/text or Path for streamed media."""
    target=Path(target)
    if 'manifest.json' in files: raise ContractError('manifest reserved')
    items=[]
    for name,value in files.items():
        _check_member(name)
        if isinstance(value,Path):
            path=value
            if not path.is_file():raise ContractError('Thiếu file ảnh: '+str(path))
            with path.open('rb') as f: n,digest=_hash_stream(f)
        else:
            content=(value if isinstance(value,bytes) else
                     value.encode('utf-8') if isinstance(value,str) else dump_json(value))
            n=len(content);digest=sha256(content)
        if n>(MAX_MEDIA if name.startswith('assets/') else MAX_DOCUMENT):
            raise ContractError('File quá lớn: '+name)
        items.append({'path':name,'bytes':n,'sha256':digest})
    manifest={'contract':CONTRACT,'schema_version':VERSION,'created_at':utcnow(),**metadata,
              'files':sorted(items,key=lambda x:x['path'])}
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,value in sorted(files.items()):
            if isinstance(value,Path):z.write(value,name)
            else:z.writestr(name,(value if isinstance(value,bytes) else
                value.encode('utf-8') if isinstance(value,str) else dump_json(value)))
        z.writestr('manifest.json',dump_json(manifest))
    return target


def import_production_package(store, zip_path, workspace, source='CHATGPT_WEB', progress=None):
    """Stage full ZIP, retaining immutable verified image copies for later approval."""
    manifest, plan = inspect_production_zip(zip_path, progress=progress)
    if source!='CHATGPT_WEB':
        raise ContractError('Production Package v2 hiện yêu cầu REQUEST từ ChatGPT Web')
    pid, rid=plan['project_id'],plan['request_id']
    project=store.project(pid)
    if not project or project['revision']!=plan['base_revision']:
        raise ContractError('Dự án hoặc revision đã thay đổi; xuất REQUEST mới')
    request=store.one('SELECT * FROM package_requests WHERE request_id=?',(rid,))
    if (not request or request['project_id']!=pid or
            request['base_revision']!=plan['base_revision'] or
            request['task_type']!='PRODUCTION_PACKAGE'):
        raise ContractError('Không khớp Production REQUEST do tool đã xuất')
    incoming=Path(workspace)/'packages'/'incoming'/pid/rid
    if incoming.exists():raise ContractError('Request này đã có bản nhập trong workspace')
    incoming.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='import_',dir=incoming.parent))
    try:
        with zipfile.ZipFile(zip_path) as z:
            count_total=len(plan['assets'])+len(REQUIRED_DOCS)
            extracted=0
            for a in plan['assets']:
                dst=tmp/a['path']
                dst.parent.mkdir(parents=True,exist_ok=True)
                with z.open(a['path']) as src, dst.open('xb') as out:
                    shutil.copyfileobj(src,out,1024*1024)
                with dst.open('rb') as f:
                    if _hash_stream(f)[1] != a['sha256']:
                        raise ContractError('Ảnh bị sửa trong khi import: '+a['path'])
                extracted += 1
                if progress:progress('Trích xuất ảnh/tài liệu',extracted,count_total,'Đã lưu '+a['asset_key'])
            # Store auxiliary planning documents for examination without executing them.
            for name in REQUIRED_DOCS:
                dst=tmp/name;dst.parent.mkdir(parents=True,exist_ok=True)
                with z.open(name) as src, dst.open('xb') as out:shutil.copyfileobj(src,out)
                extracted += 1
                if progress:progress('Trích xuất ảnh/tài liệu',extracted,count_total,'Đã lưu '+name)
        tmp.rename(incoming)
        plan['_production_source']={'staging_dir':str(incoming),'version':VERSION,
                                    'package_file_sha256':_file_hash(Path(zip_path))}
        try:
            return store.stage(pid,rid,plan['base_revision'],plan,source)
        except Exception:
            shutil.rmtree(incoming,ignore_errors=True)
            raise
    except Exception:
        if tmp.exists():shutil.rmtree(tmp,ignore_errors=True)
        raise


def export_production_request(store,pid,path,user_note='',workflow_guide=''):
    from .cp07_studio_candidate import assert_non_ufs
    assert_non_ufs(store.path.parent,pid)
    """V2 production request with the real approved reference images, if present."""
    from .bridge import request_payload
    task,context=request_payload(store,pid,'PRODUCTION_PACKAGE',user_note=user_note)
    task['requirements']['package_schema_version']=VERSION
    task['requirements']['production_package_must_include_real_images']=True
    import copy
    public=copy.deepcopy(context)
    for key in ('characters','environments'):
        for obj in public[key]:obj['master_path']=''
    for obj in public['scenes']:
        obj['scene_video']='';obj['storyboard_path']=''
    for obj in public['shots']:
        obj['media_path']=''
    files={
        'task.json':task,
        'context/project.json':public['project'],
        'context/characters.json':public['characters'],
        'context/environments.json':public['environments'],
        'context/scenes.json':public['scenes'],
        'context/shots.json':public['shots'],
        'instructions/production_package_v4.md':workflow_guide or
            'Return full validated Production Package schema 2.0. Never claim images exist unless they are inside ZIP.'
    }
    for kind, data in [('characters',context['characters']),('environments',context['environments'])]:
        for obj in data:
            filename=obj.get('master_path')
            if filename and Path(filename).is_file():
                p=Path(filename)
                if p.suffix.lower() in MEDIA_TYPES and p.stat().st_size <= MAX_MEDIA:
                    rel='context/references/'+kind+'/'+obj['id']+p.suffix.lower()
                    files[rel]=p
                    for entry in public[kind]:
                        if entry['id']==obj['id']:entry['master_path']=rel
    # Replace modified dicts inside the map after reference paths were assigned.
    files['context/characters.json']=public['characters']
    files['context/environments.json']=public['environments']
    meta={k:task[k] for k in ('project_id','request_id','base_revision','task_type')}
    meta['package_type']='REQUEST'
    package_zip(path,meta,files)
    # validate manifest via helper, no v2 result schema for a REQUEST.
    store.create_package(pid,task['request_id'],'PRODUCTION_PACKAGE',task['base_revision'],path)
    return task['request_id']
