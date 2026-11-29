"""Read-only production projection; SQLite remains the source of truth."""
import json
from pathlib import Path
from . import native, asset_reuse
from .canvas_direct import Plan,episode_label

def graph(store,pid,episode='',scene='',shot='',plan=None):
    nodes={}; edges=set()
    def node(key,title,status='',path='',detail='',kind='',target=''):
        nodes[key]={'id':key,'title':title,'status':status,'path':path or '', 'detail':detail,'kind':kind,'target':target or key}
    def edge(a,b):edges.add((a,b))
    def latest_path(typ,owner,preferred=''):
        if preferred and Path(preferred).is_file():return preferred
        records=store.assets(pid,typ,owner)
        return next((a['local_path'] for a in reversed(records) if Path(a['local_path']).is_file()),preferred)
    def cover(sid):
        sc=store.scene(pid,sid)
        if not sc:return ''
        return latest_path('storyboard',sid,sc['storyboard_path']) or latest_path('environment',sc['environment_id'])

    if not pid or not store.project(pid):return [],[]
    p=store.project(pid); scenes=store.scenes(pid); shots=store.shots(pid); plan=plan or Plan(store,pid); _,_,slots=plan.scope(episode,scene,shot)
    if not episode:
        node('movie',p['title'],'Dự án',detail=p['idea'],kind='movie')
        for ep in sorted({s['episode_id'] for s in scenes}):
            group=[s for s in scenes if s['episode_id']==ep]; n=sum(store.gates(s)['C'] for s in group)
            node(ep,episode_label(ep),f'{n}/{len(group)} cảnh đã duyệt',kind='episode');edge('movie',ep)
    elif not scene:
        node(episode,episode_label(episode),'Tập phim',kind='episode')
        for s in scenes:
            if s['episode_id']!=episode:continue
            g=store.gates(s); node(s['id'],s['title'],'Đã duyệt phim' if g['C'] else 'Đã duyệt hình ảnh' if g['B'] else 'Đã duyệt kịch bản' if g['A'] else 'Chờ duyệt kịch bản',cover(s['id']),s['script'],'scene');edge(episode,s['id'])
    else:
        sc=next((s for s in scenes if s['id']==scene and s['episode_id']==episode),None)
        if not sc:return [],[]
        ss=[s for s in shots if s['scene_id']==scene and (not shot or s['id']==shot)]
        cids=set(json.loads(sc['character_ids'])); cids.update(cid for sh in ss for cid in json.loads(sh['character_ids'])); env=sc['environment_id']; envs={env}|{sh['environment_id'] for sh in ss}
        node(scene,sc['title'],'Đã duyệt kịch bản' if store.gates(sc)['A'] else 'Chờ duyệt kịch bản',cover(scene),sc['script'],'scene')
        for typ,owners in [('character',store.characters(pid)),('environment',store.environments(pid))]:
            for o in owners:
                if (typ=='character' and o['id'] not in cids) or (typ=='environment' and o['id'] not in envs):continue
                owner_slots=[s for s in slots if asset_reuse.is_master(s) and s['owner_type']==typ and s['owner_id']==o['id']]
                locked=bool(owner_slots) and all(s['selected_asset_id'] for s in owner_slots)
                status='Đã duyệt · Đã khóa' if locked and o['status']=='APPROVED' else o['status']
                node(o['id'],o['name'],status,latest_path(typ,o['id'],o['master_path']),o['description'],typ);edge(o['id'],scene)
        for sh in ss:
            detail=json.loads(sh.get('production_json') or '{}'); dialogue=detail.get('dialogue_lock',[])
            node(sh['id'],f"Shot {next(i for i,x in enumerate([x for x in shots if x['scene_id']==scene],1) if x['id']==sh['id']):02d}",sh['status'],sh['media_path'] or latest_path('keyframe',sh['id']), '\n'.join(str(d.get('text','')) for d in dialogue)+'\n\n'+sh['prompt'],'shot');edge(scene,sh['id'])
            nodes[sh['id']]['duration']=sh['duration_sec']
            nodes[sh['id']]['preview_path']=latest_path('keyframe',sh['id'])
            nodes[sh['id']]['dialogue']='\n'.join(str(d.get('text','')) for d in dialogue)
        if shot:
            aliases={s['slot_id']:s['owner_id'] for s in slots if asset_reuse.is_master(s)}
            for s in slots:
                if asset_reuse.is_master(s):continue
                if not ((s['owner_type']=='character' and s['owner_id'] in cids) or (s['owner_type']=='environment' and s['owner_id'] in envs) or s['owner_id'] in (scene,shot)):continue
                a=store.asset(pid,s['selected_asset_id']) if s['selected_asset_id'] else None
                candidate=store.one('SELECT l.local_path FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.slot_id=? AND n.project_id=? ORDER BY n.rowid DESC LIMIT 1',(s['slot_id'],pid))
                j=store.one('SELECT status FROM muse_jobs WHERE project_id=? AND shot_id=? ORDER BY created_at DESC LIMIT 1',(pid,s['slot_id']))
                node(s['slot_id'],s['role']+' · '+s['owner_id'],'Đã khóa' if a else 'Chờ duyệt' if candidate else j['status'] if j else 'Chờ tạo', (a or candidate or {}).get('local_path',''),json.loads(s['spec']).get('prompt',''),'slot');edge(s['owner_id'],s['slot_id'])
                for parent in json.loads(s['spec']).get('depends_on_asset_keys',[]):edge(aliases.get(parent,parent),s['slot_id'])
    for n in nodes.values():
        n['action']=plan.for_node(n['kind'],n['target'],slots)
        if n['action']['code']=='job':n['status']=n['action']['job_status']
        elif n['action']['code']=='approve_slot':n['status']='Chờ duyệt ảnh'
        a=plan.assets.get(n['action'].get('asset'),{})
        if a and n['action']['code']=='approve_slot':n['preview_path']=a['local_path']
    return list(nodes.values()),sorted((a,b) for a,b in edges if a in nodes and b in nodes and a!=b)

def layout(nodes):
    columns={'movie':0,'episode':1,'character':0,'environment':0,'scene':1,'shot':2,'slot':3}; counts={}; out={}
    for n in nodes:
        c=columns.get(n['kind'],0);i=counts.get(c,0);counts[c]=i+1
        out[n['id']]=(c*440,i*414)
    return out

def ready_images(store,pid,limit):
    ready=[]
    for s in native.rows(store,pid):
        if len(ready)>=limit:break
        if store.one("SELECT 1 FROM native_attempts WHERE slot_id=? AND asset_id!=''",(s['slot_id'],)):continue
        try:ready.append(native.prepare(store,pid,s['slot_id']))
        except (ValueError,RuntimeError,OSError):continue
    return ready
