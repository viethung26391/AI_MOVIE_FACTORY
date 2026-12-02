"""ZIP bridge for ChatGPT Web (manual transfer) and Gemini API (same contract)."""
from __future__ import annotations
import json
from pathlib import Path
import uuid
import zipfile
from .contracts import make_zip,load_zip,get_json,validate_result,ContractError,TASK_TYPES

OUTPUT_GUIDE='''# HƯỚNG DẪN CHO CHATGPT WEB — HUNGPV MOVIE RESULT.ZIP

Đây là yêu cầu từ HungPV AI Movie Studio, không phải yêu cầu tự cài/cập nhật phần mềm.
1. Đọc `task.json` và mọi tài liệu ở `context/`. Giữ ràng buộc V3.5 Muse Only.
2. Chỉ giải quyết `task_type` của yêu cầu; không tự đổi project_id, request_id, base_revision.
3. Trả duy nhất gói `HUNGPV_RESULT.zip` theo CONTRACT v1.0, không trả text thay thế file nếu công cụ tạo file khả dụng.
4. File `result.json` phải có keys: `project_id`, `request_id`, `base_revision` (int), `task_type`,
   `characters` (array), `environments` (array), `scenes` (array), `shots` (array).
5. Mỗi item phải có `key` là khóa tạm duy nhất trong nhóm. Tham chiếu khóa tạm trong cùng gói,
   hoặc ID đã tồn tại như `CHAR_001`, `LOC_001`, `S01E01_SC001` trong context. Tool mới cấp ID chính thức.
6. Characters: `{key,name,description}`. Environments: `{key,name,description}`.
7. Scenes: `{key,episode_id,title,script,estimated_seconds,character_keys,environment_key,dialogues}`;
   thoại `{speaker_key,text,language,subtitle_vi,subtitle_en}`. Đúng người nói.
8. Shots: `{key,scene_key,prompt,estimated_seconds,character_keys,environment_key}`.
9. Tất cả nội dung chỉ là DRAFT, không đánh dấu gate đã duyệt. Không bịa đã tạo video, reference hay bản phê duyệt.
10. Không thêm API key, thông tin đăng nhập, mã chạy hoặc path tùy ý trong ZIP.
11. manifest.json: `contract=HUNGPV_MOVIE_ZIP`, `schema_version=1.0`, `package_type=RESULT`,
    `project_id`, `request_id`, `base_revision`, `task_type`, `files` gồm path/sha256/bytes.
12. Gói ZIP chỉ chứa: manifest.json, result.json, preview.md, changes.json (tùy chọn).
13. Tất cả văn bản JSON UTF-8; SHA-256 của nội dung từng file phải đúng.
14. Nếu chưa đủ dữ liệu, chỉ tạo dữ liệu có cơ sở, nêu rõ thiếu trong `preview.md`;
    không phát sinh nhân vật, địa điểm, tình tiết trái Bible được duyệt.
15. Không đính kèm tệp thực thi, scripts hay file media lớn trong gói trao đổi này.
'''

RESULT_EXAMPLE={
    'project_id':'__PROJECT_ID__', 'request_id':'__REQUEST_ID__', 'base_revision':0,
    'task_type':'STORY_PACKAGE',
    'characters':[{'key':'boy','name':'Cậu bé','description':'5 tuổi, tính cách tò mò'}],
    'environments':[{'key':'village','name':'Ngôi làng','description':'Kiến trúc thống nhất theo Style Bible'}],
    'scenes':[{'key':'first_scene','episode_id':'S01E01','title':'Cuộc gặp đầu tiên','script':'Cậu bé gặp người bạn mới.',
               'estimated_seconds':30,'character_keys':['boy'],'environment_key':'village',
               'dialogues':[{'speaker_key':'boy','text':'Xin chào!','language':'vi-VN','subtitle_vi':'Xin chào!','subtitle_en':'Hello!'}]}],
    'shots':[{'key':'shot_1','scene_key':'first_scene','prompt':'Cinematic wide shot, village morning, CHAR_001 from approved character master, gentle camera pan','estimated_seconds':10,'character_keys':['boy'],'environment_key':'village'}]
}

def request_payload(store,pid,task_type,target_scene_id='',user_note='',*,request_id=None):
    if task_type not in TASK_TYPES:raise ValueError('Sai task_type')
    proj=store.project(pid)
    if not proj:raise ValueError('Chưa chọn dự án')
    req_id='REQ_'+uuid.uuid4().hex[:14].upper() if request_id is None else request_id
    if request_id is not None:
        import re
        if not isinstance(req_id,str) or not re.fullmatch(r'REQ_[0-9A-F]{14}',req_id):raise ValueError('INVALID_EXPLICIT_REQUEST_ID')
    context={
        'project':proj,
        'characters':store.characters(pid),
        'environments':store.environments(pid),
        'scenes':store.scenes(pid),
        'shots':store.shots(pid)
    }
    task={'project_id':pid,'request_id':req_id,'base_revision':proj['revision'],
          'task_type':task_type,'target_scene_id':target_scene_id,'user_note':user_note,
          'requirements':{'muse_only':True,'scene_gates':['A','B','C'],
            'no_openai_api':True,'production_modes':['FULL_MOVIE','TV_SERIES','SHORT_FILM','ANIMATED_REELS','VERTICAL_MINI_SERIES','TRAILER','MOVIE_TO_REELS'],
            'character_identity_lock':True,'speaker_id_lock':True,'preserve_approved_revisions':True}}
    return task,context

def export_request(store,pid,task_type,out_path,target_scene_id='',user_note=''):
    from .cp07_studio_candidate import assert_non_ufs
    assert_non_ufs(store.path.parent,pid)
    if task_type=='PRODUCTION_PACKAGE':
        from .production import export_production_request
        guide=(Path(__file__).resolve().parents[1]/'workflows'/'PRODUCTION_PACKAGE_V4_CONTRACT.md')
        return export_production_request(store,pid,out_path,user_note,guide.read_text(encoding='utf-8') if guide.is_file() else '')
    task,context=request_payload(store,pid,task_type,target_scene_id,user_note)
    files={'task.json':task,'context/project.json':context['project'],
           'context/characters.json':context['characters'],
           'context/environments.json':context['environments'],
           'context/scenes.json':context['scenes'],
           'context/shots.json':context['shots'],
           'instructions/output_contract.md':OUTPUT_GUIDE,
           'instructions/example_result.json':RESULT_EXAMPLE}
    metadata={'package_type':'REQUEST','project_id':pid,'request_id':task['request_id'],
              'base_revision':task['base_revision'],'task_type':task_type}
    make_zip(Path(out_path),metadata,files)
    store.create_package(pid,task['request_id'],task_type,task['base_revision'],out_path)
    return task['request_id']

def import_result(store,path,source='CHATGPT_WEB',progress=None,expected_pid=None,repair_episode=False):
    # v2 packages carry actual PNG/JPG/WEBP references; v1 legacy text packages remain supported.
    try:
        with zipfile.ZipFile(path) as z:
            head=json.loads(z.read('manifest.json').decode('utf-8'))
    except (OSError,zipfile.BadZipFile,KeyError,ValueError) as ex:
        raise ContractError('Không đọc được manifest ZIP: '+str(ex)) from ex
    if expected_pid is not None and head.get('project_id')!=expected_pid:raise ContractError('ZIP không thuộc dự án đang chọn')
    if head.get('schema_version')=='3.0':
        from .native import stage_native
        return stage_native(store,path,source,progress,expected_pid,repair_episode)
    if head.get('schema_version')=='2.0':
        from .production import import_production_package
        return import_production_package(store,path,store.path.parent,source,progress=progress)
    if head.get('task_type')=='PRODUCTION_PACKAGE':
        raise ContractError('Production Package bắt buộc schema 2.0 kèm ảnh thật')
    manifest,files=load_zip(path,expected_type='RESULT')
    if set(files)-{'manifest.json'}-{'result.json','preview.md','changes.json','report/review_required.json'}:
        raise ContractError('ZIP có các tệp không nằm trong danh sách cho phép')
    data=validate_result(get_json(files,'result.json'))
    for key in ('project_id','request_id','base_revision','task_type'):
        if manifest.get(key)!=data.get(key):raise ContractError(f'Manifest và result khác nhau: {key}')
    return store.stage(data['project_id'],data['request_id'],data['base_revision'],data,source)

def create_result_zip(path,payload,preview=''):
    validate_result(payload)
    meta={key:payload[key] for key in ('project_id','request_id','base_revision','task_type')}
    meta['package_type']='RESULT'
    return make_zip(Path(path),meta,{'result.json':payload,'preview.md':preview or 'DRAFT: Chờ người dùng kiểm tra và áp dụng trong tool.'})

def proposal_preview(store,pid,propid):
    row=store.one('SELECT * FROM proposals WHERE id=? AND project_id=?',(propid,pid))
    if not row:raise ValueError('Không tìm thấy proposal')
    data=json.loads(row['data'])
    lines=[f'PROPOSAL: {propid}',f'Source: {row["source"]}',f'Base revision: {row["base_revision"]}',
           f'Current revision: {store.project(pid)["revision"]}',f'Status: {row["status"]}','']
    for key in ('characters','environments','scenes','shots'):
        arr=data.get(key,[])
        lines.append(f'{key.upper()}: {len(arr)}')
        for x in arr[:30]:lines.append('  - '+str(x.get('name') or x.get('title') or x.get('key'))[:200])
        if len(arr)>30:lines.append(f'  ... còn {len(arr)-30} items')
    if data.get('task_type')=='PRODUCTION_PACKAGE':
        assets=data.get('assets',[])
        lines.extend(['','ẢNH THAM CHIẾU THẬT: '+str(len(assets)),
                      'Dùng gallery Tab 03/04, vẫn phải tự duyệt Master và Gate A/B/C.'])
        for a in assets[:25]:lines.append('  '+a['asset_key']+' | '+a['owner_type']+':'+a['owner_key']+' | '+a['role'])
    lines.append('\nCHÚ Ý: Import/Apply chỉ tạo bản DRAFT. Không tự duyệt A/B/C.')
    return '\n'.join(lines)
