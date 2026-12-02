"""Local, immutable Skill First selection for a fresh Studio project.

Uses the approved archive by content hash. No provider call, no creative
preset, and no migration of an existing project. The normal CP07 owner still
owns production authorization and all downstream gates.
"""
from pathlib import Path
from . import film_skill_recipe as r, gpt_gateway_link as link
from .cp07_unified_router import require_id, RouteError

SCHEMA='UFS_PROJECT_SETUP_V1'
LABELS=(('Hoạt hình 3D Mỹ','HH3D_US'),('Lật mặt Việt Nam','LATMAT_VN'),
        ('Phim bộ Việt Nam','PHIMBO_VN'),('Phim tổng hợp','GENERAL_FILM'))
FIELDS={'HH3D_US':'cong_thuc','LATMAT_VN':'motif','PHIMBO_VN':'drama_engine'}
CREATIVE_FIELDS=frozenset(('so_tap','so_bo','strict_serial','che_do_chay','phong_cach_may_quay','style_id','audio_mode','nhan_tap','vung_giong','bien_the','visual_style','ten_kenh','lich_chieu'))


def validate_creative_fields(data,recipe_id,inputs):
    fields={x['id']:x for x in data['recipes'][recipe_id]['o_nhap']}
    for key in CREATIVE_FIELDS & inputs.keys():
        if key not in fields:raise RouteError('UFS_SETUP_UNKNOWN_FIELD')
        row=fields[key];v=inputs[key]
        if key=='so_tap':
            validate_episode_selection(recipe_id,v)
            continue
        if key=='che_do_chay':
            from .cp07_ufs_auto import requested
            requested(inputs)
            continue
        if key=='so_bo':
            from .cp07_ufs_batch import count
            count(inputs)
            continue
        if key=='strict_serial':
            from .cp07_ufs_serial import requested
            requested(recipe_id,inputs)
            continue
        if row['kieu']=='chon_nhanh':
            choices=[x[0] if isinstance(x,list) else x for x in row['lua_chon']]
            if not isinstance(v,str) or v not in ['AUTO',*choices]:raise RouteError('UFS_SETUP_INVALID_CHOICE')
        elif not isinstance(v,str) or len(v)>10000 or '\x00' in v:
            raise RouteError('UFS_SETUP_INVALID_TEXT')


def validate_episode_selection(recipe_id,value):
    # CUSTOM delegates to the existing project episode selector. Never invent
    # or silently substitute a recipe preset for an explicit project count.
    if value=='CUSTOM' and recipe_id in ('HH3D_US','LATMAT_VN','PHIMBO_VN'):return
    if type(value) is not int or not 1<=value<=1000:
        raise RouteError('UFS_SETUP_EPISODE_COUNT_INVALID')


def verify_project_inputs(recipe_id,inputs,episodes):
    """New project/owner admission only; never rewrite historical input bytes."""
    from .cp07_ufs_auto import requested as auto_requested
    from .cp07_ufs_serial import requested as serial_requested
    from .cp07_ufs_batch import count
    if type(episodes) is not int or not 1<=episodes<=1000:
        raise RouteError('UFS_SETUP_PROJECT_EPISODES_INVALID')
    if count(inputs)!=1:raise RouteError('UFS_BATCH_USE_CREATE_PROJECT_BATCH')
    auto_requested(inputs);serial_requested(recipe_id,inputs)
    if 'so_tap' in inputs:
        selected=inputs['so_tap'];validate_episode_selection(recipe_id,selected)
        if selected!='CUSTOM' and selected!=episodes:
            raise RouteError('UFS_SETUP_EPISODE_COUNT_CONFLICT · Dùng số tập trong dự án, không tự đổi.')


def selection_path(home,pid):
    return Path(home)/'hf16'/require_id(pid)/'ufs_project_setup.json'


def cache_path(home):
    return Path(home)/'ufs_library'/(r.BUNDLE_SHA+'.zip')


def scoped(path):
    path=Path(path)
    if path.is_symlink() or path.resolve()!=path.absolute():
        raise RouteError('UFS_SETUP_PATH_SCOPE')
    return path


def prepare(home,raw,recipe_id,inputs):
    data=r.audit_bundle(raw)
    r.preview_selection(data,recipe_id,{},inputs)
    if CREATIVE_FIELDS & inputs.keys():validate_creative_fields(data,recipe_id,inputs)
    r.catalog_choice(recipe_id,data['library_data'],inputs)
    from .cp07_ufs_master_seed import selected_rows
    selected_rows(recipe_id,inputs)
    p=scoped(cache_path(home))
    if p.exists():
        if r.read_pinned_bundle(p)!=raw:raise RouteError('UFS_SETUP_CACHE_CHANGED')
    else:link.atomic(p,raw)
    return {'bundle_sha256':r.BUNDLE_SHA,'recipe_id':recipe_id,'recipe_inputs':inputs}


def save_selection(home,pid,prepared):
    p=scoped(selection_path(home,pid))
    if p.exists():raise RouteError('UFS_SETUP_ALREADY_LOCKED')
    body={'schema':SCHEMA,'project_id':pid,**prepared}
    link.save(p,dict(body,sha256=r.digest(body)))


def load_selection(home,pid):
    p=scoped(selection_path(home,pid))
    if not p.exists():return None
    rec=link.load(p)
    if (not isinstance(rec,dict) or set(rec)!={'schema','project_id','bundle_sha256','recipe_id','recipe_inputs','sha256'}
        or rec['schema']!=SCHEMA or rec['project_id']!=pid or rec['bundle_sha256']!=r.BUNDLE_SHA
        or r.digest({k:v for k,v in rec.items() if k!='sha256'})!=rec['sha256']):
        raise RouteError('UFS_SETUP_INTEGRITY')
    raw=r.read_pinned_bundle(scoped(cache_path(home)))
    data=r.audit_bundle(raw)
    r.preview_selection(data,rec['recipe_id'],{},rec['recipe_inputs'])
    if CREATIVE_FIELDS & rec['recipe_inputs'].keys():validate_creative_fields(data,rec['recipe_id'],rec['recipe_inputs'])
    r.catalog_choice(rec['recipe_id'],data['library_data'],rec['recipe_inputs'])
    from .cp07_ufs_master_seed import selected_rows
    selected_rows(rec['recipe_id'],rec['recipe_inputs'])
    return {'recipe_bundle':raw,'recipe_id':rec['recipe_id'],'recipe_inputs':rec['recipe_inputs']}
