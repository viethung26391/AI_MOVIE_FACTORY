"""Copy explicitly selected, reviewed Masters into the existing native registry.
No cross-project shared mutable path; no automatic creative approval of new images.
"""
import json
import uuid
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError, require_id
from .media import file_sha256

FIELDS={'HH3D_US':'avatar_refs','LATMAT_VN':'dna_refs'}
TABLES={'character':'characters','environment':'environments'}
PREFIX={'character':'CHAR_','environment':'LOC_'}


def source_record(store,source_pid,kind,owner_id):
    from .asset_reuse import reviewed_master
    from .dialogue_r7 import voice_profiles
    require_id(source_pid);require_id(owner_id)
    if kind not in TABLES:raise RouteError('UFS_SEED_TYPE')
    owner=store.one('SELECT * FROM '+TABLES[kind]+' WHERE project_id=? AND id=?',(source_pid,owner_id))
    asset=reviewed_master(store,source_pid,kind,owner_id)
    if not owner or not asset:raise RouteError('UFS_SEED_MASTER_NOT_REVIEWED')
    path=Path(asset['local_path'])
    if path.stat().st_size>12*1024*1024:raise RouteError('UFS_SEED_MEDIA_LIMIT')
    return {'source_project_id':source_pid,'source_owner_id':owner_id,'source_asset_id':asset['asset_id'],
            'source_revision':owner['revision'],'kind':kind,'name':owner['name'],'description':owner['description'],
            'sha256':asset['sha256'],'suffix':path.suffix.lower(),
            'voice_profile':voice_profiles(store,source_pid).get(owner_id) if kind=='character' else None},path


def normalize_selection(store,recipe_id,selections):
    if not selections:return []
    if recipe_id not in FIELDS or not isinstance(selections,list) or len(selections)>30:
        raise RouteError('UFS_SEED_SELECTION')
    rows=[];counts=dict.fromkeys(TABLES,0);names=set();seen=set()
    for source_pid,kind,owner_id in selections:
        if recipe_id=='HH3D_US' and kind!='character':raise RouteError('UFS_SEED_AVATAR_TYPE')
        if (source_pid,kind,owner_id) in seen:raise RouteError('UFS_SEED_DUPLICATE')
        seen.add((source_pid,kind,owner_id))
        row,_=source_record(store,source_pid,kind,owner_id)
        name=(kind,' '.join(row['name'].casefold().split()))
        if name in names:raise RouteError('UFS_SEED_DUPLICATE_NAME')
        names.add(name);counts[kind]+=1
        row['target_owner_id']=PREFIX[kind]+str(counts[kind]).zfill(3)
        rows.append(row)
    return rows


def selected_rows(recipe_id,inputs):
    field=FIELDS.get(recipe_id)
    if field is None:return []
    rows=inputs.get(field,[])
    if not isinstance(rows,list) or len(rows)>30:raise RouteError('UFS_SEED_SCHEMA')
    expected={'source_project_id','source_owner_id','source_asset_id','source_revision','kind','name','description','sha256','suffix','voice_profile','target_owner_id'}
    ids=set();names=set();counts=dict.fromkeys(TABLES,0)
    for row in rows:
        if not isinstance(row,dict) or set(row)!=expected or row['kind'] not in TABLES:
            raise RouteError('UFS_SEED_SCHEMA')
        kind=row['kind'];counts[kind]+=1
        if recipe_id=='HH3D_US' and kind!='character':raise RouteError('UFS_SEED_AVATAR_TYPE')
        for k in ('source_project_id','source_owner_id','source_asset_id','target_owner_id'):require_id(row[k])
        if (row['target_owner_id']!=PREFIX[kind]+str(counts[kind]).zfill(3) or not isinstance(row['name'],str)
            or not row['name'].strip() or not isinstance(row['description'],str) or not isinstance(row['sha256'],str)
            or not link.SHA.fullmatch(row['sha256']) or row['suffix'] not in ('.png','.jpg','.jpeg','.webp')
            or type(row['source_revision']) is not int or row['source_revision']<1
            or (row['voice_profile'] is not None and (kind!='character' or not isinstance(row['voice_profile'],dict)))):
            raise RouteError('UFS_SEED_SCHEMA')
        name=(kind,' '.join(row['name'].casefold().split()));key=(row['source_project_id'],kind,row['source_owner_id'])
        if name in names or key in ids:raise RouteError('UFS_SEED_DUPLICATE')
        names.add(name);ids.add(key)
    return rows


def destination(store,pid,row):
    from .workspace_paths import media_directory
    root=media_directory(store.path.parent,pid,'ufs_master_seed').absolute()
    if root.resolve()!=root:raise RouteError('UFS_SEED_PATH_SCOPE')
    return root/(row['target_owner_id']+row['suffix'])


def seed_new_project(store,pid,prepared):
    """Called inside the existing create-project transaction; never commits it."""
    from .contracts import utcnow
    rows=selected_rows(prepared['recipe_id'],prepared['recipe_inputs'])
    for row in rows:
        current,src=source_record(store,row['source_project_id'],row['kind'],row['source_owner_id'])
        if current!={k:v for k,v in row.items() if k!='target_owner_id'}:
            raise RouteError('UFS_SEED_SOURCE_CHANGED')
        dest=destination(store,pid,row)
        if dest.exists() or dest.is_symlink():raise RouteError('UFS_SEED_DESTINATION_EXISTS')
        raw=src.read_bytes()
        if len(raw)>12*1024*1024 or link.sha(raw)!=row['sha256']:raise RouteError('UFS_SEED_SOURCE_CHANGED')
        link.atomic(dest,raw)
        kind=row['kind'];oid=row['target_owner_id'];aid='AST_'+uuid.uuid4().hex[:14].upper()
        store.db.execute('INSERT INTO '+TABLES[kind]+'(project_id,id,name,description,master_path,status,revision) VALUES(?,?,?,?,?,?,?)',
                         (pid,oid,row['name'],row['description'],str(dest),'APPROVED',1))
        store.db.execute('INSERT INTO asset_library VALUES(?,?,?,?,?,?,?,?,?,?)',
                         (aid,pid,kind,oid,'ufs_reviewed_master_reuse',str(dest),row['sha256'],1,row['source_asset_id'],utcnow()))
        if row['voice_profile'] is not None:
            store.db.execute('INSERT INTO r7_voice VALUES(?,?,?)',(pid,oid,json.dumps(row['voice_profile'],ensure_ascii=False)))
    verify_initial_registry(store,pid,rows)


def verify_initial_registry(store,pid,rows):
    """Exact seeded state only; arbitrary assets/history never become fresh."""
    from .dialogue_r7 import voice_profiles
    from .canvas_actions import image_path
    owners={('character',x['id']):x for x in store.characters(pid)}
    owners.update({('environment',x['id']):x for x in store.environments(pid)})
    assets=store.assets(pid);voices=voice_profiles(store,pid)
    if len(owners)!=len(rows) or len(assets)!=len(rows):raise RouteError('UFS_SEED_REGISTRY_CHANGED')
    expected_voices={r['target_owner_id']:r['voice_profile'] for r in rows if r['voice_profile'] is not None}
    if voices!=expected_voices:raise RouteError('UFS_SEED_VOICE_CHANGED')
    for row in rows:
        kind=row['kind'];oid=row['target_owner_id'];obj=owners.get((kind,oid));dest=destination(store,pid,row)
        if (not obj or obj['name']!=row['name'] or obj['description']!=row['description'] or obj['status']!='APPROVED'
            or obj['revision']!=1 or obj['master_path']!=str(dest)):
            raise RouteError('UFS_SEED_OWNER_CHANGED')
        match=[a for a in assets if (a['owner_type'],a['owner_id'])==(kind,oid)]
        if (len(match)!=1 or match[0]['local_path']!=str(dest) or match[0]['sha256']!=row['sha256']
            or match[0]['role']!='ufs_reviewed_master_reuse' or match[0]['source_asset_key']!=row['source_asset_id'] or match[0]['approved']!=1):
            raise RouteError('UFS_SEED_ASSET_CHANGED')
        if dest.is_symlink() or not dest.is_file() or file_sha256(dest)!=row['sha256']:
            raise RouteError('UFS_SEED_FILE_CHANGED')
        image_path(str(dest),row['sha256'])
