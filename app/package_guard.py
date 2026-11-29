"""Fail closed on identity/revision, narrow explicit repair for first episode only."""
import json,re
from .contracts import ContractError,validate_result,sha256,dump_json

def episode_changes(store,pid,plan):
    """Only EP01 -> S01E01 for a fresh project; all other malformed IDs rejected."""
    scenes=plan.get('scenes',[]);bad=[s for s in scenes if not re.fullmatch(r'S\d{2}E\d{2}',str(s.get('episode_id','')))]
    if not bad:return []
    if store.scenes(pid) or any(s.get('existing_id') for s in scenes) or {s.get('episode_id') for s in scenes}!={'EP01'}:
        raise ContractError('episode_id phải dạng S01E01. Không thể xác định tập/mùa duy nhất; yêu cầu GPT sửa ZIP.')
    # Only known field is rewritten. Reject compound IDs referencing legacy episode elsewhere.
    for s in scenes:
        if any('EP01' in str(s.get(k,'')) for k in ('key','existing_id')):raise ContractError('EP01 xuất hiện trong khóa Scene; cần GPT sửa mọi tham chiếu')
    for sh in plan.get('shots',[]):
        if 'EP01' in str(sh.get('key','')) or 'EP01' in str(sh.get('scene_key','')):raise ContractError('EP01 nằm trong khóa Shot; cần GPT sửa')
    return [{'scene_key':s['key'],'old':'EP01','new':'S01E01'} for s in bad]

def apply_episode_changes(plan,changes):
    ids={x['scene_key'] for x in changes}
    for s in plan['scenes']:
        if s['key'] in ids:s['episode_id']='S01E01'
    plan['_episode_repair']=changes

def validate_episodes(plan):
    for s in plan.get('scenes',[]):
        if not re.fullmatch(r'S\d{2}E\d{2}',str(s.get('episode_id',''))):raise ContractError('episode_id phải dạng S01E01: '+str(s.get('key'))+' = '+str(s.get('episode_id')))

def check_duration(plan):
    if plan.get('workflow_version')!='7.0':return
    sums={s['key']:0 for s in plan['scenes']}
    for sh in plan['shots']:
        if sh['scene_key'] not in sums:raise ContractError('Shot sai Scene')
        sums[sh['scene_key']]+=sh['estimated_seconds']
    for s in plan['scenes']:
        if sums[s['key']]!=s['estimated_seconds']:raise ContractError('Tổng thời lượng Shot không bằng Scene '+s['key'])

def repair_staged(store,pid,propid,confirm=False):
    p=store.one('SELECT * FROM proposals WHERE project_id=? AND id=?',(pid,propid))
    if not p or p['status']!='STAGED' or store.project(pid)['revision']!=p['base_revision']:raise ContractError('Đề xuất không còn hợp lệ hoặc revision đã đổi')
    plan=json.loads(p['data']);validate_result(plan)
    if plan.get('project_id')!=pid or plan.get('request_id')!=p['request_id'] or plan.get('base_revision')!=p['base_revision']:raise ContractError('Đề xuất sai identity')
    src=plan.get('_production_source',{})
    if src.get('version')!='3.0':raise ContractError('Chỉ sửa gói native schema 3.0')
    changes=episode_changes(store,pid,plan)
    if not changes:
        validate_episodes(plan);check_duration(plan);return []
    if not confirm:return changes
    old=sha256(p['data'].encode());apply_episode_changes(plan,changes);validate_episodes(plan);check_duration(plan)
    plan['_episode_original_data_sha256']=old
    # Save the exact previous staged content locally before changing it.
    folder=store.path.parent/'packages'/'repair_history'/pid;folder.mkdir(parents=True,exist_ok=True)
    prior=folder/(propid+'_'+old+'.json')
    if not prior.exists():
        with prior.open('x',encoding='utf-8',newline='') as f:f.write(p['data'])
    elif sha256(prior.read_bytes())!=old:raise ContractError('Bản sao dữ liệu gốc không khớp hash')
    with store.transaction():
        cur=store.db.execute("UPDATE proposals SET data=? WHERE id=? AND project_id=? AND status='STAGED' AND data=?",(json.dumps(plan,ensure_ascii=False),propid,pid,p['data']))
        if cur.rowcount!=1:raise ContractError('Proposal đã thay đổi')
        store._event(pid,'EPISODE_REPAIR',propid+' '+json.dumps(changes))
    return changes
