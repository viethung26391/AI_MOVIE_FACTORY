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
    r.catalog_choice(recipe_id,data['library_data'],inputs)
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
    r.catalog_choice(rec['recipe_id'],data['library_data'],rec['recipe_inputs'])
    return {'recipe_bundle':raw,'recipe_id':rec['recipe_id'],'recipe_inputs':rec['recipe_inputs']}
