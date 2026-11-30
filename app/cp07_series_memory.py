"""FIX04 P3B1: revision-bound long series context from the existing Studio DB.

Read one consistent SQLite snapshot. No new authoritative story database,
no creative summaries or provider calls. Optional scoped local evidence reads. Database approval
and media metadata are recorded facts, not verified physical continuity.
Required episodes and master descriptions are never silently truncated.
"""
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from .cp07_intelligence import require,TRANSPORT_LIMIT
from .cp07_unified_router import require_id,digest
from .cp07_adaptive_capsule import size
from .storage import re_episode

SCHEMA='CP07_SERIES_MEMORY_V1'
MAX_SCENES=20000
MAX_SHOTS=100000

def decode(value,kind):
    obj=json.loads(value)
    require(isinstance(obj,kind),'SERIES_MEMORY_SOURCE_SCHEMA')
    return obj

def pick(row,fields):
    return {k:row[k] for k in fields}

def snapshot(db_path,pid,*,evidence_home=None,evidence_episode_ids=()):
    """Use the same project/scene/shot IDs and revisions as Studio.
    Only whitelisted creative fields enter the snapshot. No local media paths,
    proxy/account data, raw provider responses or credentials are selected.
    """
    require_id(pid)
    require(isinstance(evidence_episode_ids,(list,tuple)) and all(re_episode(x) for x in evidence_episode_ids)
            and (evidence_home is not None or not evidence_episode_ids),'SERIES_EVIDENCE_SCOPE')
    scope=sorted(set(evidence_episode_ids))
    scope_set=set(scope)
    from .cp07_series_evidence import SnapshotMediaHashes
    media_hashes=SnapshotMediaHashes()
    path=Path(db_path).resolve()
    require(path.is_file(),'SERIES_MEMORY_DB_MISSING')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN')
        def rows(sql):
            return [dict(r) for r in db.execute(sql,(pid,))]
        projects=rows('SELECT id,title,idea,mode,style,language,subtitles,aspect,episodes,target_sec,revision FROM projects WHERE id=?')
        require(len(projects)==1,'SERIES_MEMORY_PROJECT_MISSING')
        project=projects[0]
        masters={}
        for table in ('characters','environments'):
            masters[table]=rows('SELECT id,name,description,status,revision FROM '+table+' WHERE project_id=? ORDER BY id')
        voices=rows('SELECT character_id,profile FROM r7_voice WHERE project_id=? ORDER BY character_id')
        for v in voices:v['profile']=decode(v['profile'],dict)
        scenes=rows('SELECT id,episode_id,title,script,duration_sec,character_ids,environment_id,dialogues,script_rev,board_rev,video_rev,a_rev,b_rev,c_rev FROM scenes WHERE project_id=? ORDER BY episode_id,id')
        shots=rows('SELECT id,scene_id,position,prompt,duration_sec,character_ids,environment_id,status,qc_note,media_hash,media_path,production_json,reference_asset_ids FROM shots WHERE project_id=? ORDER BY scene_id,position,id')
        require(len(scenes)<=MAX_SCENES and len(shots)<=MAX_SHOTS,'SERIES_MEMORY_SOURCE_TOO_LARGE')
        scene_map={s['id']:s for s in scenes}
        char_ids={x['id'] for x in masters['characters']}
        env_ids={x['id'] for x in masters['environments']}
        def refs(row):
            row['character_ids']=decode(row['character_ids'],list)
            require(all(isinstance(x,str) and x in char_ids for x in row['character_ids']) and
                    (not row['environment_id'] or row['environment_id'] in env_ids),'SERIES_MEMORY_MASTER_REFERENCE')
        require(all(v['character_id'] in char_ids for v in voices),'SERIES_MEMORY_VOICE_REFERENCE')
        for s in scenes:
            require_id(s['id']);require(re_episode(s['episode_id']),'SERIES_MEMORY_EPISODE_ID')
            refs(s);s['dialogues']=decode(s['dialogues'],list);s['shots']=[]
        # Gate evidence is from this same SQLite transaction, not a new story store.
        approvals=rows('SELECT id,scene_id,gate,revision,note,approved_at FROM approvals WHERE project_id=? ORDER BY approved_at,id')
        by_scene={}
        for a in approvals:
            by_scene.setdefault(a['scene_id'],[]).append(a)
        for sc in scenes:
            active=True; evidence=[]
            for gate,approved,current in (('A','a_rev','script_rev'),('B','b_rev','board_rev'),('C','c_rev','video_rev')):
                active=active and sc[approved]==sc[current] and sc[approved] is not None
                matches=[a for a in by_scene.get(sc['id'],[]) if a['gate']==gate and a['revision']==sc[current]]
                if active and matches:
                    evidence.append(matches[-1])
                else:
                    active=False
            sc['recorded_approval_evidence']=evidence
        scoped_sources={}
        for sh in shots:
            require_id(sh['id']);require(sh['scene_id'] in scene_map,'SERIES_MEMORY_SHOT_SCOPE')
            refs(sh)
            local_path=sh.pop('media_path')
            if scene_map[sh['scene_id']]['episode_id'] in scope_set:
                from .cp07_series_evidence import local_evidence
                sh['actual_local_evidence']=local_evidence(evidence_home,pid,sh,local_path,media_hash_reader=media_hashes.read)
                from .cp07_series_observed import shot_observations
                import hashlib
                ph=hashlib.sha256(sh['prompt'].encode()).hexdigest()
                rr=db.execute('SELECT report FROM r7_audio WHERE project_id=? AND shot_id=? AND media_hash=? AND prompt_hash=?',
                              (pid,sh['id'],sh['media_hash'],ph)).fetchone()
                sh['recorded_muse_evidence']=shot_observations(sh,local_path,rr['report'] if rr else None,media_hash_reader=media_hashes.read)
                scoped_sources[sh['id']]=local_path
            prod=decode(sh.pop('production_json'),dict)
            sh['dialogue_lock']=prod.get('dialogue_lock',[])
            require(isinstance(sh['dialogue_lock'],list),'SERIES_MEMORY_DIALOGUE_LOCK')
            sh['reference_asset_ids']=decode(sh['reference_asset_ids'],list)
            # Keep exact known creative fields, not arbitrary provider/media metadata.
            sh['planned_detail']={k:prod[k] for k in ('camera','action','lighting','audio','continuity_in','continuity_out','r7_strict','native_reference_slots','native_required_slots') if k in prod}
            scene_map[sh['scene_id']]['shots'].append(sh)
        episodes={}
        for s in scenes:episodes.setdefault(s['episode_id'],[]).append(s)
        episode_rows={}
        for ep,group in episodes.items():
            row={'episode_id':ep,'scenes':group}
            if ep in scope_set:
                from .cp07_series_observed import episode_observations
                from .cp07_episode_binding import context_digest
                context_sha=context_digest(project,masters,voices,ep,group)
                row['recorded_cp06_evidence']=episode_observations(path.parent,pid,ep,project['revision'],group,scoped_sources,context_sha=context_sha,media_hash_reader=media_hashes.read)
            row['sha256']=episode_digest(row)
            episode_rows[ep]=row
        body={'schema':SCHEMA,'project':project,'masters':masters,'voice_profiles':voices,'episodes':episode_rows,
              'basis':'LOCAL_PLANNED_SCRIPT_AND_RECORDED_STATUS_NOT_VERIFIED_FOOTAGE'}
        if scope:
            body['evidence_episode_ids']=scope
            body['basis']='PLANNED_SCRIPT_RECORDED_APPROVAL_AND_SCOPED_QC_OBSERVATIONS_NOT_INDEPENDENTLY_VERIFIED'
        media_hashes.verify()
        return dict(body,sha256=digest(body))

def episode_digest(row):
    if 'recorded_cp06_evidence' in row:
        return digest({'scenes':row['scenes'],'recorded_cp06_evidence':row['recorded_cp06_evidence']})
    return digest(row['scenes'])

def verify(snapshot_value):
    require(isinstance(snapshot_value,dict) and snapshot_value.get('schema')==SCHEMA and
            digest({k:v for k,v in snapshot_value.items() if k!='sha256'})==snapshot_value.get('sha256'),
            'SERIES_MEMORY_SNAPSHOT_INTEGRITY')
    for ep,row in snapshot_value['episodes'].items():
        require(re_episode(ep) and row['episode_id']==ep and episode_digest(row)==row['sha256'],
                'SERIES_MEMORY_EPISODE_INTEGRITY')

def previous_episode(ep):
    """Within the same season only; season boundary must be explicit."""
    n=int(ep[-2:])
    return ep[:4]+str(n-1).zfill(2) if n>1 else None

def capsule(source,episode_id,*,required_episodes=(),optional_budget_bytes=256000,limit=TRANSPORT_LIMIT):
    """Mandatory: project, masters, voices, full episode index, target, exact
    preceding episode within same season if applicable, explicit dependencies.
    Optional: earlier whole episodes, relevant shared entities first, then
    recency. A future episode enters only via explicit dependency.
    Missing predecessor is reported and not silently replaced by older one.
    """
    verify(source)
    require(re_episode(episode_id) and episode_id in source['episodes'],'SERIES_MEMORY_TARGET_MISSING')
    require(isinstance(required_episodes,(list,tuple)) and all(re_episode(x) for x in required_episodes),
            'SERIES_MEMORY_DEPENDENCIES')
    require(type(limit) is int and 1<=limit<=TRANSPORT_LIMIT and type(optional_budget_bytes) is int and
            0<=optional_budget_bytes<=TRANSPORT_LIMIT,'SERIES_MEMORY_BUDGET')
    episodes=source['episodes']
    mandatory={episode_id,*required_episodes}
    require(mandatory<=set(episodes),'SERIES_MEMORY_DEPENDENCY_MISSING')
    prev=previous_episode(episode_id)
    if prev in episodes:mandatory.add(prev)
    def counts(row):
        group=row['scenes']
        return {'episode_id':row['episode_id'],'sha256':row['sha256'],'scene_count':len(group),
                'shot_count':sum(len(s['shots']) for s in group)}
    index=[counts(episodes[k]) for k in sorted(episodes)]
    base={'schema':'CP07_SERIES_CONTEXT_V1','source_sha256':source['sha256'],
          'project':source['project'],'masters':source['masters'],'voice_profiles':source['voice_profiles'],
          'episode_id':episode_id,'episode_index':index,'required_episode_ids':sorted(mandatory),
          'previous_episode_id':prev,'previous_episode_state':
              'PRESENT' if prev in episodes else 'MISSING' if prev else 'SEASON_START_OR_BOUNDARY',
          'episode_records':[episodes[k] for k in sorted(mandatory)],
          'basis':source['basis']}
    if 'evidence_episode_ids' in source:
        base['evidence_episode_ids']=source['evidence_episode_ids']
    initial=size(base)
    require(initial<=limit,'SERIES_MEMORY_MANDATORY_TOO_LARGE')
    def entities(row):
        out=set()
        for sc in row['scenes']:
            out.update(('character',x) for x in sc['character_ids'])
            if sc['environment_id']:out.add(('environment',sc['environment_id']))
            for sh in sc['shots']:
                out.update(('character',x) for x in sh['character_ids'])
                if sh['environment_id']:out.add(('environment',sh['environment_id']))
        return out
    target=entities(episodes[episode_id]);eligible=[k for k in episodes if k<episode_id and k not in mandatory]
    order=sorted(eligible,key=lambda k:(len(entities(episodes[k])&target),k),reverse=True)
    selected=set(mandatory);optional=[]
    # A nonempty compact JSON array adds one comma and the object's byte size.
    ceiling=min(limit,initial+optional_budget_bytes)
    running=initial
    for k in order:
        if running>=ceiling:break
        increment=1+size(episodes[k])
        if running+increment<=ceiling:
            selected.add(k);optional.append(k);running+=increment
    body=dict(base,episode_records=[episodes[x] for x in sorted(selected)])
    final=size(body)
    require(final==running and final<=ceiling,'SERIES_MEMORY_SERIALIZED_BUDGET')
    rec={'schema':'CP07_SERIES_CONTEXT_RECEIPT_V1','source_sha256':source['sha256'],
         'project_id':source['project']['id'],'project_revision':source['project']['revision'],
         'episode_id':episode_id,'required_episode_ids':sorted(mandatory),'optional_episode_ids':sorted(optional),
         'omitted_earlier_episode_ids':sorted(set(eligible)-selected),
         'not_requested_future_episode_ids':sorted(k for k in episodes if k>episode_id and k not in mandatory),
         'body_sha256':digest(body),'body_bytes':final,'mandatory_bytes':initial,'optional_bytes':final-initial,
         'limit_bytes':limit,'dispatch_authorized':False,
         'size_basis':'CANONICAL_APP_JSON_NOT_HTTP_OR_TOKENS'}
    return body,dict(rec,sha256=digest(rec))

def assert_current(db_path,source,*,evidence_home=None):
    verify(source)
    current=snapshot(db_path,source['project']['id'],evidence_home=evidence_home,
                     evidence_episode_ids=source.get('evidence_episode_ids',[]))
    require(current['sha256']==source['sha256'],'SERIES_MEMORY_SOURCE_CHANGED')
    return True
