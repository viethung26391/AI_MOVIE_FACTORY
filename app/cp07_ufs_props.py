"""Frozen planned prop identities for strict-serial UFS episodes.
Never infer visual identity, approve media, or introduce a new asset owner type.
"""
from pathlib import Path
import json
import re
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

VERSION='UFS_SERIAL_PROP_REGISTRY_V1'
MAX_PROPS=300


def path_for(home,pid,ep):
    p=Path(home).resolve()/'hf16'/require_id(pid)/'ufs_serial'/(require_id(ep)+'.props.json')
    if p.resolve()!=p or p.is_symlink():raise RouteError('UFS_PROP_SCOPE')
    return p


def merge(previous,occurrences):
    """Keep earliest validated descriptor, record exact conflicting aliases.
    Ambiguous descriptors are not silently merged or treated as visual proof.
    """
    rows={x['id']:dict(x) for x in previous}
    for x in occurrences:
        if (not isinstance(x,dict) or set(x)!={'id','description','source_shot','input_sha256'}
            or not re.fullmatch(r'PROP_[A-Za-z0-9_]{1,100}',x['id'])
            or not isinstance(x['description'],str) or not 0<len(x['description'].strip())<=3000
            or not link.SHA.fullmatch(x['input_sha256'])):
            raise RouteError('UFS_PROP_RECORD_INVALID')
        require_id(x['source_shot'])
        rows.setdefault(x['id'],dict(x))
    if len(rows)>MAX_PROPS:raise RouteError('UFS_PROP_REGISTRY_LIMIT')
    return [rows[k] for k in sorted(rows)]


def aliases(rows):
    groups={}
    for x in rows:groups.setdefault(' '.join(x['description'].casefold().split()),[]).append(x['id'])
    return sorted(sorted(ids) for ids in groups.values() if len(ids)>1)


def read(home,pid,ep,receipt):
    p=path_for(home,pid,ep)
    if not p.is_file():raise RouteError('UFS_PROP_REGISTRY_MISSING')
    rec=link.load(p)
    if (not isinstance(rec,dict) or set(rec)!={'schema','project_id','episode','owner_sha256','draft_sha256','rows','alias_groups','missing_shots','sha256'}
        or rec['schema']!=VERSION or rec['project_id']!=pid or rec['episode']!=ep
        or rec['owner_sha256']!=receipt['owner_sha256'] or rec['draft_sha256']!=receipt['draft_sha256']
        or rec['sha256']!=receipt.get('prop_registry_sha256')
        or digest({k:v for k,v in rec.items() if k!='sha256'})!=rec['sha256']
        or merge([],rec['rows'])!=rec['rows'] or aliases(rec['rows'])!=rec['alias_groups']):
        raise RouteError('UFS_PROP_REGISTRY_CHANGED')
    return rec


def previous(store,pid,ep,owner):
    from .cp07_ufs_serial import episode_ids,read_receipt
    ids=episode_ids(store.scenes(pid))
    if ep not in ids:raise RouteError('UFS_PROP_EPISODE_SCOPE')
    i=ids.index(ep)
    if i==0:return [],None
    prior=ids[i-1];receipt=read_receipt(store.path.parent,pid,prior)
    if receipt is None or receipt['owner_sha256']!=owner['sha256']:
        raise RouteError('UFS_PROP_PREDECESSOR_REQUIRED')
    rec=read(store.path.parent,pid,prior,receipt)
    # Existing exact-descriptor validator must not force arbitrary alias choices
    # where older independently directed scenes used ambiguous duplicate IDs.
    ambiguous={x for group in rec['alias_groups'] for x in group}
    return [x for x in rec['rows'] if x['id'] not in ambiguous],rec


def freeze(store,pid,ep,owner,draft_sha):
    from .hf16_direction import context_for,DirectionJournal,validate
    _,prior=previous(store,pid,ep,owner)
    rows=prior['rows'] if prior else []
    journal=DirectionJournal(store.path.parent);memo={};occurrences=[];missing=[]
    for sc in store.scenes(pid):
        if sc['episode_id']!=ep:continue
        for sh in store.shots(pid,sc['id']):
            ctx=context_for(store,pid,sh,memo)
            history=journal.rows(ctx['input_sha256'])
            if not history or history[-1]['state']!='PASS':missing.append(sh['id']);continue
            obj=json.loads(history[-1]['response'])
            if validate(ctx,obj):missing.append(sh['id']);continue
            for prop in obj['props']:
                occurrences.append({'id':prop['id'],'description':prop['description'],
                                    'source_shot':sh['id'],'input_sha256':ctx['input_sha256']})
    rows=merge(rows,occurrences)
    body={'schema':VERSION,'project_id':pid,'episode':ep,'owner_sha256':owner['sha256'],
          'draft_sha256':draft_sha,'rows':rows,'alias_groups':aliases(rows),'missing_shots':sorted(set(missing))}
    rec=dict(body,sha256=digest(body));p=path_for(store.path.parent,pid,ep)
    if p.exists() and link.load(p)!=rec:raise RouteError('UFS_PROP_REGISTRY_CHANGED_NO_OVERWRITE')
    if not p.exists():link.save(p,rec)
    return rec['sha256']
