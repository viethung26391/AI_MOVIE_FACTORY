"""V8.6 planned budgets and measured cut evidence; no creative cut guessing."""
import re, json, subprocess
from pathlib import Path
from fractions import Fraction
from . import gpt_gateway_link as link

def interval(shot):
    duration=round(shot['estimated_seconds']*1000)
    def marker(field,name,default):
        vals=re.findall(r'\b'+name+r'\s*=\s*(\d+)\b',str(shot.get(field,'')),re.I)
        if len(vals)>1:raise ValueError('Duplicate '+name+': '+shot['key'])
        return int(vals[0]) if vals else default,bool(vals)
    a,explicit_a=marker('continuity_in','CUT_IN_MS',0);b,explicit_b=marker('continuity_out','CUT_OUT_MS',duration)
    if not 0<=a<b<=duration:raise ValueError('Planned cut outside source: '+shot['key'])
    return {'shot_key':shot['key'],'source_ms':duration,'keep_in_ms':a,'keep_out_ms':b,'keep_ms':b-a,'head_handle_ms':a,'tail_handle_ms':duration-b,'explicit':explicit_a and explicit_b,'basis':'PLANNED_NOT_MEASURED'}

def part_targets(project_id,scene_keys,target_ms):
    # Explicit user-approved pilot scope; never infer other projects' split.
    if project_id=='MOV_4AF69AA540' and len(scene_keys)==3 and target_ms==180000:return {k:60000 for k in scene_keys}
    return {}

def budget(plan,target_ms=None,strict=False):
    scenes={s['key']:s for s in plan['scenes']};groups={};rows=[]
    lines={d['dialogue_id']:d for s in plan['scenes'] for d in s.get('dialogues',[])}
    for shot in plan['shots']:
        row=interval(shot);ep=scenes[shot['scene_key']]['episode_id'];row['episode_id']=ep;row['scene_key']=shot['scene_key'];row['dialogue_conflicts']=[]
        for did in shot.get('audio',{}).get('dialogue_ids',[]):
            line=lines[did]
            if row['keep_in_ms']>line.get('shot_start_ms',0) or row['keep_out_ms']<line.get('shot_end_ms',0):row['dialogue_conflicts'].append(did)
        if strict and (not row['explicit'] or row['dialogue_conflicts']):raise ValueError('Missing explicit planned cut or cut intersects planned speech: '+shot['key'])
        rows.append(row);g=groups.setdefault(ep,{'source_ms':0,'keep_ms':0,'reserve_ms':0});g['source_ms']+=row['source_ms'];g['keep_ms']+=row['keep_ms'];g['reserve_ms']+=row['source_ms']-row['keep_ms']
    if target_ms is not None:
        for ep,g in groups.items():
            goal=target_ms.get(ep) if isinstance(target_ms,dict) else target_ms
            g['target_ms']=goal;g['delta_ms']=g['keep_ms']-goal if goal is not None else None
            if strict and (goal is None or g['delta_ms']!=0):raise ValueError('Planned duration differs from requested part budget: '+ep)
    parts={}
    for r in rows:
        g=parts.setdefault(r['scene_key'],{'source_ms':0,'keep_ms':0,'reserve_ms':0});g['source_ms']+=r['source_ms'];g['keep_ms']+=r['keep_ms'];g['reserve_ms']+=r['source_ms']-r['keep_ms']
    targets=part_targets(plan.get('project_id'),list(parts),target_ms)
    for key,goal in targets.items():
        parts[key]['target_ms']=goal;parts[key]['delta_ms']=parts[key]['keep_ms']-goal
        if strict and parts[key]['delta_ms']!=0:raise ValueError('Planned part duration mismatch: '+key)
    return {'basis':'PLANNED_NOT_MEASURED','parts':parts,'groups':groups,'shots':rows,'source_ms':sum(x['source_ms'] for x in rows),'keep_ms':sum(x['keep_ms'] for x in rows),'reserve_ms':sum(x['source_ms']-x['keep_ms'] for x in rows)}

def cut_evidence(frames,rate,root):
    """Exact CFR decoded frame indices from already validated EDL; no semantic verdict."""
    from .media import _tool,file_sha256
    root=Path(root);root.mkdir(parents=True,exist_ok=True);rows=[]
    for i,f in enumerate(frames):
        if file_sha256(f['path'])!=f['sha256']:raise ValueError('Source changed before seam evidence')
        for role,index in [('in',f['start_frame']),('out',f['end_frame_exclusive']-1)]:
            dest=root/f'{i:03}_{role}.jpg'
            subprocess.run([_tool('ffmpeg'),'-v','error','-nostdin','-y','-i',f['path'],'-vf',f'select=eq(n\\,{index}),scale=640:-2','-frames:v','1',str(dest)],check=True,capture_output=True,timeout=60)
            if not dest.is_file():raise ValueError('Cut frame missing')
            rows.append({'shot_id':f['shot_id'],'source_sha256':f['sha256'],'role':role,'frame_index':index,'source_ms':round(Fraction(index)*1000/rate,3).__float__(),'file':dest.name,'sha256':file_sha256(dest)})
        if file_sha256(f['path'])!=f['sha256']:raise ValueError('Source changed during seam evidence')
    report={'status':'REVIEW_REQUIRED','basis':'DECODED_CFR_CUT_FRAMES_NOT_SEMANTIC_QC','frames':rows};link.save(root/'seams.json',report);return report
