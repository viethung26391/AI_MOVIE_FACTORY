"""Read-only action planning for Canvas 3. Actual submits/approvals revalidate via native/store.
No automatic approval, no automatic resubmit of unknown jobs, no cross-project jobs.
"""
import json
from pathlib import Path
from . import native, asset_reuse
from .progress import remote_percent

ACTIVE=('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')

def episode_label(ep):
    if len(ep)==6 and ep.startswith('S') and ep[3]=='E':return f'Mùa {ep[1:3]} · Tập {ep[4:6]}'
    return ep

def navigation(scenes):
    result=[('Toàn bộ phim',None)]
    for ep in dict.fromkeys(s['episode_id'] for s in scenes):
        result.append((episode_label(ep),(ep,'')))
        for i,s in enumerate((s for s in scenes if s['episode_id']==ep),1):
            result.append((f'    Cảnh {i:02d} — {s["title"]}',(ep,s['id'])))
    return result

def action(code,label,target='',reason='',**extra):
    return dict(code=code,label=label,target=target,reason=reason,**extra)

ROLE_LABELS={'ufs_prop_master':'Master đạo cụ','master':'Master','first_keyframe':'khung hình đầu','last_keyframe':'khung hình cuối','storyboard':'Storyboard','keyframe':'khung hình','character_sheet':'hồ sơ nhân vật','environment_sheet':'hồ sơ bối cảnh','reference':'tham chiếu'}
def role_label(role):
    from .pro_master import LABELS
    return LABELS.get(role,ROLE_LABELS.get(role,role))

def exists(p):return bool(p and Path(p).is_file())

class Plan:
    def __init__(self,store,pid):
        self.store=store;self.pid=pid;self.scenes=store.scenes(pid);self.shots=store.shots(pid);self.slots=native.rows(store,pid)
        self.scene_by={s['id']:s for s in self.scenes};self.shot_by={s['id']:s for s in self.shots};self.slot_by={s['slot_id']:s for s in self.slots}
        self.owners={x['id']:x for x in store.characters(pid)+store.environments(pid)}
        self.assets={a['asset_id']:a for a in store.assets(pid)};self.jobs={}
        for j in store.many('SELECT * FROM muse_jobs WHERE project_id=? ORDER BY created_at,id',(pid,)):self.jobs.setdefault(j['shot_id'],[]).append(j)
        self.attempts={}
        for a in store.many('SELECT * FROM native_attempts WHERE project_id=? ORDER BY rowid',(pid,)):self.attempts.setdefault(a['slot_id'],[]).append(a)
    def busy(self,t):
        return next((j for j in reversed(self.jobs.get(t,[])) if j['status'].lower() in ACTIVE),None)
    def waiting(self,j):
        status=j['status'].lower();label='Kiểm tra job' if status=='unknown' else 'Tải kết quả' if status=='completed' and j['asset_id'] else 'Kiểm tra tiến độ'
        pct=remote_percent(json.loads(j.get('response_json') or '{}'));return action('job',label,j['id'],f'Job {status} · không gửi trùng',job_status=status,percent=pct)
    def affected(self,s):
        typ,t=s['owner_type'],s['owner_id']
        if typ=='keyframe':return [self.scene_by[self.shot_by[t]['scene_id']]] if t in self.shot_by else []
        return [c for c in self.scenes if (typ=='character' and t in json.loads(c['character_ids'])) or (typ=='environment' and t==c['environment_id']) or (typ=='storyboard' and t==c['id'])]
    def slot_action(self,s):
        sid=s['slot_id'];spec=json.loads(s['spec']);name=s['role'];aid=s['selected_asset_id']
        if aid:
            a=self.assets.get(aid,{})
            if asset_reuse.is_master(s):
                o=self.owners.get(s['owner_id'],{})
                if not a.get('approved') or o.get('status')!='APPROVED' or o.get('master_path')!=a.get('local_path'):return action('blocked','Kiểm tra Master đã khóa',sid,'Master gốc đã đổi hoặc chưa duyệt; không tự thay')
            return action('view','Xem ảnh đã khóa',sid,'Ảnh đã khóa, không tự thay',asset=aid) if exists(a.get('local_path')) else action('blocked','Thiếu ảnh đã khóa',sid,'Khôi phục ảnh gốc trước khi tiếp tục')
        j=self.busy(sid)
        if j:return self.waiting(j)
        candidates=[self.assets[a['asset_id']] for a in self.attempts.get(sid,[]) if a['asset_id'] in self.assets and exists(self.assets[a['asset_id']]['local_path'])]
        block=asset_reuse.master_block(self.store,self.pid,s,self.slots)
        if block:return action('blocked','Kiểm tra Master dùng chung',sid,block)
        if candidates:return action('approve_slot','Duyệt '+('ảnh Master' if name=='master' else 'ảnh '+role_label(name)),sid,'Chọn và xem đúng ứng viên trước khi khóa',asset=candidates[-1]['asset_id'])
        for c in self.affected(s):
            if not self.store.gates(c)['A']:return action('gate_a','Duyệt kịch bản',c['id'],'Cần duyệt cảnh: '+c['title'])
        for dep in spec.get('depends_on_asset_keys',[]):
            parent=self.slot_by.get(dep);a=self.assets.get(parent['selected_asset_id'],{}) if parent else {}
            if not exists(a.get('local_path')):
                o=self.owners.get(parent['owner_id'],{}) if parent else {};name2=o.get('name') or (parent['role']+' · '+parent['owner_id'] if parent else dep)
                return action('blocked','Chờ ảnh tham chiếu',sid,'Cần ảnh đã khóa: '+name2)
        if s['owner_type']=='prop':return action('blocked','AUTO Master đạo cụ',sid,'Tiếp tục sản xuất phim để dùng đúng hàng đợi và kiểm định Muse')
        if not spec.get('prompt'):return action('blocked','Thiếu prompt',sid,'Cần bổ sung kế hoạch ảnh')
        return action('image',('Tạo lại ảnh ' if self.jobs.get(sid) else 'Tạo ảnh ')+role_label(name),sid,retry=bool(self.jobs.get(sid)))
    def owned(self,typ,t):return [s for s in self.slots if s['owner_type']==typ and s['owner_id']==t]
    def next_slot(self,slots):
        acts=[a for s in slots if (a:=self.slot_action(s))['code']!='view']
        return next((a for code in ('approve_slot','image','gate_a','job','blocked') for a in acts if a['code']==code),None)
    def scope(self,ep='',scene='',shot=''):
        scenes=[s for s in self.scenes if (not ep or s['episode_id']==ep) and (not scene or s['id']==scene)]
        ids={s['id'] for s in scenes};shots=[s for s in self.shots if s['scene_id'] in ids and (not shot or s['id']==shot)]
        cids={c for s in scenes+shots for c in json.loads(s['character_ids'])};envs={s['environment_id'] for s in scenes+shots};shids={s['id'] for s in shots}
        requests={s['request_id'] for s in self.slots if (s['owner_type']=='storyboard' and s['owner_id'] in ids) or (s['owner_type']=='keyframe' and s['owner_id'] in shids)}
        slots=[s for s in self.slots if (not requests or s['request_id'] in requests) and ((s['owner_type']=='character' and s['owner_id'] in cids) or (s['owner_type']=='environment' and s['owner_id'] in envs) or (s['owner_type']=='storyboard' and s['owner_id'] in ids) or (s['owner_type']=='keyframe' and s['owner_id'] in shids))]
        wanted={s['slot_id'] for s in slots};pending=list(wanted)
        while pending:
            s=self.slot_by.get(pending.pop())
            if s:
                for dep in json.loads(s['spec']).get('depends_on_asset_keys',[]):
                    if dep not in wanted:wanted.add(dep);pending.append(dep)
        return scenes,shots,[s for s in self.slots if s['slot_id'] in wanted]
    def gate_b(self,c):
        _,shots,slots=self.scope(c['episode_id'],c['id'])
        from .cp07_master_reference_plan import filter_slots
        slots=filter_slots(self.store,self.pid,self,c,slots)
        for s in slots:
            if not s['selected_asset_id'] or not exists(self.assets.get(s['selected_asset_id'],{}).get('local_path')):return action('blocked','Chờ duyệt ảnh',c['id'],'Còn ảnh chưa khóa: '+s['role']+' · '+s['owner_id'])
        if not exists(c['storyboard_path']):return action('blocked','Thiếu storyboard',c['id'],'Cần ảnh storyboard thực')
        for s in [c]+shots:
            for cid in json.loads(s['character_ids'])+[s['environment_id']]:
                if cid and (self.owners.get(cid,{}).get('status')!='APPROVED' or not exists(self.owners.get(cid,{}).get('master_path'))):return action('blocked','Chờ duyệt Master',c['id'],'Cần duyệt: '+self.owners.get(cid,{}).get('name',cid))
        return action('gate_b','Duyệt hình ảnh cảnh',c['id'])
    def for_node(self,kind,t,scope_slots=None):
        if kind=='slot':return self.slot_action(self.slot_by[t])
        if kind in ('character','environment'):
            o=self.owners[t];a=self.next_slot([s for s in (scope_slots if scope_slots is not None else self.slots) if s['owner_type']==kind and s['owner_id']==t])
            if a:return a
            if o['status']=='APPROVED' and exists(o['master_path']):return action('view','Xem Master',t)
            if any(exists(a['local_path']) for a in self.assets.values() if a['owner_type']==kind and a['owner_id']==t) or exists(o['master_path']):return action('approve_master','Duyệt ảnh Master',t)
            j=self.busy(t)
            return self.waiting(j) if j else action('legacy_image','Tạo ảnh Master',t)
        if kind=='scene':
            c=self.scene_by[t];g=self.store.gates(c)
            if not g['A']:return action('gate_a','Duyệt kịch bản',t)
            a=self.next_slot(self.owned('storyboard',t))
            if a:return a
            if not g['B']:return self.gate_b(c)
            return action('open','Xem các Shot',t)
        if kind=='shot':
            sh=self.shot_by[t];c=self.scene_by[sh['scene_id']];j=self.busy(t)
            if exists(sh['media_path']):
                if sh['status']=='QC_PASS':return action('view','Xem video',t)
                if sh['status']=='QC_FAIL':return action('repair','Xuất ZIP sửa Shot',t)
                return action('qc','Xem & duyệt video',t)
            if sh['media_path']:return action('blocked','Video bị thiếu',t,'Khôi phục file; không tự gửi lại')
            if j:return self.waiting(j)
            a=self.next_slot(self.owned('keyframe',t))
            if a:return a
            if not self.store.gates(c)['A']:return action('gate_a','Duyệt kịch bản',c['id'])
            if not self.store.gates(c)['B']:return self.gate_b(c)
            if self.store.active_job_for_shot(self.pid,t):return action('blocked','Kiểm tra job cũ',t,'Job đã tải; không tự gửi lại')
            return action('video','Tạo lại video Muse' if self.jobs.get(t) else 'Tạo video Muse',t,retry=bool(self.jobs.get(t)))
        return action('open','Mở nội dung',t)
    def batch(self,ep='',scene='',shot='',kind='all'):
        _,shots,slots=self.scope(ep,scene,shot)
        images=[self.slot_action(s) for s in slots];videos=[self.for_node('shot',s['id']) for s in shots]
        return ([a for a in images if a['code']=='image' and not a.get('retry')] if kind in ('all','image') else [])+([a for a in videos if a['code']=='video' and not a.get('retry')] if kind in ('all','video') else [])
