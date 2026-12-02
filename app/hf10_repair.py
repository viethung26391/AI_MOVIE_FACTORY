"""Conservative local repair. Never approve an asset or change creative data."""
import io,json,zipfile
from . import gpt_gateway_link as link

def repair_master_locks(raw):
    manifest=link.inspect(raw,'PRODUCTION_PACKAGE')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files={n:z.read(n) for n in z.namelist() if n!='manifest.json'}
    plan=json.loads(files['result.json']); doc=json.loads(files['production/image_jobs.json'])
    if any(plan.get(k)!=manifest[k] for k in ('project_id','request_id','base_revision','task_type')):raise ValueError('DRAFT_REQUEST_MISMATCH')
    def unique(items,key):
        out={x[key]:x for x in items}
        if len(out)!=len(items):raise ValueError('AMBIGUOUS_KEYS')
        return out
    slots=unique(plan['asset_slots'],'asset_key'); jobs=unique(doc['jobs'],'output_asset_key')
    chars=unique(plan['characters'],'key'); envs=unique(plan['environments'],'key')
    def master(ent,kind):
        k=ent['master_asset_key'];s=slots[k]
        if (s['owner_type'],s['owner_key'],s['role'])!=(kind,ent['key'],'master'):raise ValueError('AMBIGUOUS_MASTER')
        return k
    def refs(ent):
        return [master(chars[k],'character') for k in ent.get('character_keys',[])]+([master(envs[ent['environment_key']],'environment')] if ent.get('environment_key') else [])
    changes=[]
    def fix(k,kind,owner,needed):
        s=slots[k];j=jobs[k]
        if (s['owner_type'],s['owner_key'])!=(kind,owner) or any(j.get(f)!=s[f] for f in ('owner_type','owner_key','role')):raise ValueError('AMBIGUOUS_OWNER')
        lists=[j[f] for f in ('reference_asset_keys','depends_on_asset_keys','required_locked_asset_keys')]
        if any(not isinstance(a,list) or any(not isinstance(x,str) or x not in slots or x==k for x in a) or len(set(a))!=len(a) for a in lists):raise ValueError('AMBIGUOUS_DEPENDENCY')
        ref,dep,locked=lists
        if not set(needed)<=set(ref)&set(dep):return # never invent a missing reference/dependency
        missing=[x for x in dict.fromkeys(needed) if x not in locked]
        if missing:locked.extend(missing);changes.append({'asset_key':k,'added_locked_keys':missing})
    for kind,entities in [('character',chars),('environment',envs)]:
        for owner,ent in entities.items():
            m=master(ent,kind)
            for k,s in slots.items():
                if k!=m and k in jobs and (s['owner_type'],s['owner_key'])==(kind,owner):fix(k,kind,owner,[m])
    for s in plan['scenes']:fix(s['storyboard_asset_key'],'storyboard',s['key'],refs(s))
    for s in plan['shots']:
        for k in [s['first_keyframe_asset_key']]+([s['last_keyframe_asset_key']] if s.get('last_keyframe_asset_key') else []):fix(k,'keyframe',s['key'],refs(s))
    if not changes:return raw,[]
    key='production/image_jobs.json';files[key]=json.dumps(doc,ensure_ascii=False,indent=2).encode()
    for item in manifest['files']:
        if item['path']==key:item.update(bytes=len(files[key]),sha256=link.sha(files[key]))
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2));
        for name,data in files.items():z.writestr(name,data)
    repaired=out.getvalue();link.inspect(repaired,'PRODUCTION_PACKAGE');return repaired,changes


def preflight(store,pid,path):
    from .production import inspect_production_zip
    from .production_control import audit_plan
    from .contracts import ContractError
    rows=[]
    try:
        _,plan=inspect_production_zip(path,audit=lambda m,p,r:rows.extend(audit_plan(store,pid,m,p,r)))
        from .cp07_studio_candidate import owner_path,read_owner
        if owner_path(store.path.parent,pid).is_file():
            try:
                owner=read_owner(store.path.parent,pid)
                if 'ufs_recipe_plan' in owner:
                    from .cp07_ufs_batch import validate_episode_coverage
                    validate_episode_coverage(plan['scenes'],store.project(pid)['episodes'])
            except (OSError,ValueError,TypeError,KeyError) as ex:raise ContractError(str(ex)) from ex
        if any(x['status']=='FAIL' for x in rows):raise ContractError('Checklist độc lập chưa đạt')
        # Rehearse the complete stage/apply transaction on an isolated DB snapshot.
        # Native schema has no new media in ZIP; approved existing media is read-only.
        import sqlite3,tempfile
        from pathlib import Path
        from contextlib import closing
        from .storage import Store
        from .bridge import import_result
        manifest=link.inspect(Path(path).read_bytes(),'PRODUCTION_PACKAGE')
        if (store.path.parent/'packages'/'incoming'/pid/manifest['request_id']).exists():
            raise ContractError('Request đã nhập hoặc staging tồn tại; kiểm tra thủ công')
        from .workspace_paths import runtime_directory
        with tempfile.TemporaryDirectory(prefix='hf10_preflight_',dir=runtime_directory()) as tmp:
            target=Path(tmp)/'studio.db'
            with closing(sqlite3.connect(target)) as conn:store.db.backup(conn)
            with closing(Store(target,recover_progress=False)) as clone:
                prop=import_result(clone,path,'GPT2API',expected_pid=pid,repair_episode=True)
                clone.apply_proposal(pid,prop)
    except ContractError as ex:
        from .progress import clean_progress_detail
        return {'ok':False,'error':clean_progress_detail(ex),'failed_checks':[x['code'] for x in rows if x['status']=='FAIL'],'findings':[x for x in rows if x['status'] in ('FAIL','WARNING','D_ESTIMATE') or x['code']=='D_ESTIMATE']}
    return {'ok':True,'error':'','failed_checks':[],'findings':[x for x in rows if x['code']=='D_ESTIMATE']}
