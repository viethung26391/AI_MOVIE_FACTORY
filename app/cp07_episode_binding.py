"""Episode-local provenance for CP06 drafts, captured before/after rendering.
No extra database, no AI calls, no retroactive stamping of legacy drafts.
Only hashes of existing Studio projection and draft record are persisted.
"""
from pathlib import Path
from .cp07_unified_router import digest,RouteError
from .cp07_series_evidence import SHA,ID

KEY='episode_evidence_binding'
SCHEMA='CP07_EPISODE_EVIDENCE_BINDING_V1'
MAX_REVISION_DIRS=4096

def context_digest(project,masters,voices,ep,scenes):
    """Exclude global revision and unrelated episode edits. Bind exact projected
    episode scene/shot data, relevant master/voice records and project settings.
    Evidence read from files is excluded to avoid a recursive hash.
    """
    chars=set();envs=set();rows=[]
    for sc in scenes:
        if sc['episode_id']!=ep:raise RouteError('EPISODE_BINDING_SCOPE')
        chars.update(sc['character_ids'])
        if sc['environment_id']:envs.add(sc['environment_id'])
        shot_rows=[]
        for sh in sc['shots']:
            chars.update(sh['character_ids'])
            if sh['environment_id']:envs.add(sh['environment_id'])
            shot_rows.append({k:v for k,v in sh.items() if k not in ('actual_local_evidence','recorded_muse_evidence')})
        rows.append(dict(sc,shots=shot_rows))
    p={k:v for k,v in project.items() if k not in ('revision','episodes')}
    return digest({'schema':'CP07_EPISODE_CONTEXT_V1','project':p,'episode_id':ep,'scenes':rows,
                   'characters':[x for x in masters['characters'] if x['id'] in chars],
                   'environments':[x for x in masters['environments'] if x['id'] in envs],
                   'voice_profiles':[x for x in voices if x['character_id'] in chars]})

def capture(db_path,pid,ep,revision):
    from .cp07_series_memory import snapshot
    source=snapshot(db_path,pid)
    if source['project']['revision']!=revision or ep not in source['episodes']:
        raise RouteError('EPISODE_BINDING_CAPTURE_CHANGED')
    return context_digest(source['project'],source['masters'],source['voice_profiles'],ep,source['episodes'][ep]['scenes'])

def draft_digest(draft):
    return digest({k:v for k,v in draft.items() if k!=KEY})

def finish_binding(db_path,pid,ep,revision,before,draft):
    if not isinstance(before,str) or not SHA.fullmatch(before):
        raise RouteError('EPISODE_BINDING_CAPTURE_MISSING')
    if (draft.get('project_id'),draft.get('episode'),draft.get('revision'))!=(pid,ep,revision) or draft.get('editorial_engine')!='SCRIPT_FIRST_FINAL_EDITOR_V1':
        raise RouteError('EPISODE_BINDING_DRAFT_SCOPE')
    if capture(db_path,pid,ep,revision)!=before:
        raise RouteError('EPISODE_BINDING_CONTEXT_CHANGED')
    record={'schema':SCHEMA,'project_id':pid,'episode_id':ep,'render_revision':revision,
            'episode_context_sha256':before,'draft_sha256':draft_digest(draft)}
    return dict(record,sha256=digest(record))

def check_binding(draft,context_sha):
    r=draft.get(KEY)
    if not isinstance(r,dict) or not isinstance(context_sha,str) or not SHA.fullmatch(context_sha):return False
    expected={'schema':SCHEMA,'project_id':draft.get('project_id'),'episode_id':draft.get('episode'),
              'render_revision':draft.get('revision'),'episode_context_sha256':context_sha,
              'draft_sha256':draft_digest(draft)}
    return r==dict(expected,sha256=digest(expected))

def choose_draft(root,pid,ep,revision):
    """Prefer exact revision. If absent, inspect latest earlier draft only;
    no silent fallback past a newer invalid/unbound review.
    Never follow directory symlinks out of the expected project scope.
    """
    if not ID.fullmatch(pid) or not ID.fullmatch(ep) or type(revision) is not int or revision<0:return None
    folder=root/'fix01j'/pid/'edit'/ep
    if not folder.is_dir() or folder.resolve()!=folder:return None
    def ref_for(n):
        expected=folder/str(n)/'draft_ref.json'
        return expected if expected.is_file() and expected.resolve()==expected else None
    current=ref_for(revision)
    if current is not None:return current,revision
    # A present but redirected current record is not a reason to use an older draft.
    if (folder/str(revision)/'draft_ref.json').exists():return None
    latest=None
    for count,entry in enumerate(folder.iterdir(),1):
        if count>MAX_REVISION_DIRS:raise RouteError('EPISODE_BINDING_REVISION_SCAN_LIMIT')
        if not entry.name.isascii() or not entry.name.isdecimal() or len(entry.name)>12:continue
        n=int(entry.name)
        if str(n)!=entry.name or not 0<=n<revision:continue
        if (entry/'draft_ref.json').exists() and (latest is None or n>latest):latest=n
    if latest is None:return None
    ref=ref_for(latest)
    return (ref,latest) if ref is not None else None
