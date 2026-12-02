"""Local batch manifest for distinct native projects, not a second renderer.
Creation is atomic in Store; no provider or production authorization here.
"""
from pathlib import Path
from copy import deepcopy
import re
import uuid
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

SCHEMA='UFS_SERIES_BATCH_V1'
MAX_SERIES=1000


def count(inputs):
    n=(inputs or {}).get('so_bo',1)
    if type(n) is not int or not 1<=n<=MAX_SERIES:raise RouteError('UFS_BATCH_COUNT')
    return n


def normalized_rows(rows,expected):
    if not isinstance(rows,list) or len(rows)!=expected or not 2<=expected<=MAX_SERIES:
        raise RouteError('UFS_BATCH_ROW_COUNT')
    clean=[];titles=set();ideas=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'title','idea','episodes','schedule'}:
            raise RouteError('UFS_BATCH_ROW_SCHEMA')
        title,idea,schedule=(row[k] for k in ('title','idea','schedule'))
        if (not all(isinstance(x,str) and '\x00' not in x for x in (title,idea,schedule))
            or not title.strip() or not idea.strip() or len(title)>500 or len(idea)>200000 or len(schedule)>10000
            or type(row['episodes']) is not int or not 1<=row['episodes']<=1000):
            raise RouteError('UFS_BATCH_ROW_VALUE')
        t=' '.join(title.casefold().split());i=' '.join(idea.casefold().split())
        if t in titles or i in ideas:raise RouteError('UFS_BATCH_DUPLICATE_STORY_OR_TITLE')
        titles.add(t);ideas.add(i)
        clean.append(dict(row,title=title.strip(),idea=idea.strip(),schedule=schedule.strip()))
    return clean


def child_setups(prepared,rows):
    if prepared.get('recipe_id')!='PHIMBO_VN':raise RouteError('UFS_BATCH_RECIPE_REQUIRED')
    rows=normalized_rows(rows,count(prepared['recipe_inputs']))
    out=[]
    for row in rows:
        child=deepcopy(prepared);inputs=child['recipe_inputs']
        inputs['so_bo']=1;inputs['so_tap']=row['episodes']
        if row['schedule']:inputs['lich_chieu']=row['schedule']
        else:inputs.pop('lich_chieu',None)
        out.append(child)
    return rows,out


def paths(home,bid):
    if not isinstance(bid,str) or not re.fullmatch(r'BATCH_[A-F0-9]{20}',bid):raise RouteError('UFS_BATCH_ID')
    root=Path(home).resolve()/'hf16'/'ufs_batches'/bid
    if root.resolve()!=root:raise RouteError('UFS_BATCH_PATH_SCOPE')
    return root


def member_path(home,pid):
    p=Path(home).resolve()/'hf16'/require_id(pid)/'ufs_batch_ref.json'
    if p.resolve()!=p or p.is_symlink():raise RouteError('UFS_BATCH_MEMBER_SCOPE')
    return p


def persist(home,projects,setups):
    """Caller holds Store's create-project transaction. IDs never reused."""
    if len(projects)!=len(setups) or not 2<=len(projects)<=MAX_SERIES:raise RouteError('UFS_BATCH_ROW_COUNT')
    bid='BATCH_'+uuid.uuid4().hex[:20].upper();root=paths(home,bid)
    members=[];seen=set()
    for index,(p,setup) in enumerate(zip(projects,setups),1):
        pid=require_id(p['id'])
        if pid in seen or member_path(home,pid).exists():raise RouteError('UFS_BATCH_DUPLICATE_MEMBER')
        seen.add(pid)
        members.append({'index':index,'project_id':pid,'episodes':p['episodes'],
                        'project_sha256':digest({k:v for k,v in p.items() if k!='revision'}),
                        'setup_sha256':digest(setup)})
    body={'schema':SCHEMA,'batch_id':bid,'members':members,'total_episodes':sum(m['episodes'] for m in members),
          'authorization':'NOT_GRANTED','workflow':'EXISTING_NATIVE_PROJECTS'}
    rec=dict(body,sha256=digest(body));p=root/'manifest.json'
    if p.exists() or p.is_symlink():raise RouteError('UFS_BATCH_EXISTS')
    link.save(p,rec)
    for m in members:
        ref={'schema':SCHEMA,'batch_id':bid,'project_id':m['project_id'],'manifest_sha256':rec['sha256']}
        link.save(member_path(home,m['project_id']),dict(ref,sha256=digest(ref)))
    return rec


def read_member(store,pid,*,verify_setup=True):
    home=store.path.parent;p=member_path(home,pid)
    if not p.exists():return None
    ref=link.load(p)
    if (not isinstance(ref,dict) or set(ref)!={'schema','batch_id','project_id','manifest_sha256','sha256'}
        or ref['schema']!=SCHEMA or ref['project_id']!=pid or digest({k:v for k,v in ref.items() if k!='sha256'})!=ref['sha256']):
        raise RouteError('UFS_BATCH_MEMBER_CHANGED')
    root=paths(home,ref['batch_id']);mp=root/'manifest.json'
    if mp.is_symlink() or not mp.is_file():raise RouteError('UFS_BATCH_MANIFEST_MISSING')
    rec=link.load(mp)
    if (not isinstance(rec,dict) or set(rec)!={'schema','batch_id','members','total_episodes','authorization','workflow','sha256'}
        or rec['schema']!=SCHEMA or rec['batch_id']!=ref['batch_id'] or rec['authorization']!='NOT_GRANTED'
        or rec['workflow']!='EXISTING_NATIVE_PROJECTS' or rec['sha256']!=ref['manifest_sha256']
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec['sha256']):
        raise RouteError('UFS_BATCH_MANIFEST_CHANGED')
    members=rec['members']
    if not isinstance(members,list) or not 2<=len(members)<=MAX_SERIES:raise RouteError('UFS_BATCH_MANIFEST_CHANGED')
    ids=[];total=0
    for index,m in enumerate(members,1):
        if (not isinstance(m,dict) or set(m)!={'index','project_id','episodes','project_sha256','setup_sha256'}
            or m['index']!=index or type(m['episodes']) is not int or not 1<=m['episodes']<=1000):
            raise RouteError('UFS_BATCH_MANIFEST_CHANGED')
        ids.append(require_id(m['project_id']));total+=m['episodes']
    if len(set(ids))!=len(ids) or pid not in ids or total!=rec['total_episodes']:raise RouteError('UFS_BATCH_MANIFEST_CHANGED')
    member=members[ids.index(pid)];project=store.project(pid)
    if not project or digest({k:v for k,v in project.items() if k!='revision'})!=member['project_sha256']:
        raise RouteError('UFS_BATCH_PROJECT_CHANGED')
    if verify_setup:
        from .cp07_ufs_setup import load_selection
        got=load_selection(home,pid)
        if got is None:raise RouteError('UFS_BATCH_SETUP_MISSING')
        from .film_skill_recipe import BUNDLE_SHA
        prepared={'bundle_sha256':BUNDLE_SHA,'recipe_id':got['recipe_id'],'recipe_inputs':got['recipe_inputs']}
        if digest(prepared)!=member['setup_sha256']:raise RouteError('UFS_BATCH_SETUP_CHANGED')
    return rec,member


def validate_episode_coverage(scenes,expected):
    """A package cannot silently deliver fewer or extra episodes than requested."""
    from .cp07_ufs_serial import episode_ids
    if type(expected) is not int or not 1<=expected<=1000:raise RouteError('UFS_EPISODE_COUNT_INVALID')
    ids=episode_ids(scenes)
    if len(ids)!=expected:raise RouteError('UFS_EPISODE_COUNT_MISMATCH:'+str(len(ids))+'/'+str(expected))
    # Accept contiguous seasons only, start at S01E01. No extra episode IDs.
    seasons=sorted({int(ep[1:3]) for ep in ids})
    if seasons!=list(range(1,len(seasons)+1)):raise RouteError('UFS_EPISODE_SEASON_GAP')
    return ids
