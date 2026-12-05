"""R8 bounded concurrent HTTP submission, single-writer resumable production coordinator. No Qt, no synthetic media.
All paid submits are journaled before HTTP. Unknown without task ID is never retried.
Technical acceptance is not human creative approval. Existing locked media is immutable.
"""
from pathlib import Path
import json, os, time, uuid, threading, tempfile, shutil
from filelock import FileLock
from . import native, asset_reuse, dialogue_r7, postproduction, pro_master, muse_pool, production_control as control
from concurrent.futures import ThreadPoolExecutor
from .canvas_direct import Plan
from .media import file_sha256, probe_media, render_clips, export_editing_tracks, concat_scenes, burn_subtitles
from .asr_worker import ASRWorker
from .providers import verify_response_job, ReferenceErrorBeforeSend, MuseClient
from .progress import clean_progress_detail
from . import hf16_autonomous as autonomous_engine

ACTIVE={'submitting','unknown','started','queued','pending','running','processing','in_progress','completed'}
FAILED={'failed','error','cancelled','canceled','preflight_failed'}
# These exact historical errors were raised locally in HF04 before _request (not HTTP errors).
OLD_LOCAL_ERRORS={'Reference phải là JPG, PNG hoặc WEBP','Ảnh reference không tồn tại hoặc vượt 12 MB','Ảnh tham chiếu thay đổi'}
MAX_ATTEMPTS=3

def atomic_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.r8_',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        from .hf16_cp07_recovery import replace_file
        replace_file(tmp,path)
    finally:
        try:Path(tmp).unlink(missing_ok=True)
        except OSError:pass

def read_json(p):
    try:return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError,ValueError):return {}

def checkpoint(home,pid):return Path(home)/'r8'/pid/'run.json'
def outputs(home,pid):
    from .workspace_paths import output_folder
    return output_folder(home,pid)
def film_record(home,pid,ep):return read_json(outputs(home,pid)/(ep+'.json'))

def technical_image(path):
    from PIL import Image
    with Image.open(path) as im:
        if min(im.size)<64:raise ValueError('Ảnh quá nhỏ')
        im.verify()

def scene_signature(store,pid,sc):
    shots=store.shots(pid,sc['id'])
    return [{'id':s['id'],'sha256':s['media_hash'],'prompt_sha256':dialogue_r7.sha256(s['prompt'].encode())} for s in shots]

def episode_signature(store,pid,ep):
    return [{'scene':s['id'],'scene_video':s['scene_video'],'shots':scene_signature(store,pid,s)} for s in store.scenes(pid) if s['episode_id']==ep]

def valid_derivative(v):
    try:return Path(v['path']).is_file() and file_sha256(v['path'])==v['sha256']
    except (OSError,KeyError,TypeError):return False

def verify_film(store,home,pid,ep,check_hash=True,allow_settings_change=False):
    r=film_record(home,pid,ep)
    if not r or r.get('signature')!=episode_signature(store,pid,ep):return None
    if (not allow_settings_change and r.get('subtitles_setting')!=store.project(pid)['subtitles']) or r.get('aspect')!=store.project(pid)['aspect']:return None
    try:
        for sc in store.scenes(pid):
            if sc['episode_id']!=ep:continue
            if not store.gates(sc)['C'] or not Path(sc['scene_video']).is_file():return None
            if check_hash and read_json(sc['scene_video']+'.timing.json').get('output_sha256')!=file_sha256(sc['scene_video']):return None
            for sh in store.shots(pid,sc['id']):
                if sh['status']!='QC_PASS' or not Path(sh['media_path']).is_file():return None
                if check_hash:
                    if file_sha256(sh['media_path'])!=sh['media_hash']:return None
                    native.shot_assets(store,pid,sh)
                    from .hf16_shot_scope import verify_video_evidence
                    verify_video_evidence(store,pid,sh)
        for p,h in [(r['path'],r['sha256'])]:
            if not Path(p).is_file() or (check_hash and file_sha256(p)!=h):return None
    except (OSError,KeyError,TypeError,ValueError,RuntimeError):return None
    r=dict(r);r['warnings']=list(r.get('warnings',[]))
    def valid(v):
        try:return Path(v['path']).is_file() and (not check_hash or file_sha256(v['path'])==v['sha256'])
        except (OSError,KeyError,TypeError):return False
    required=('vi','en') if any(dialogue_r7.locked(sh) for sc in store.scenes(pid) if sc['episode_id']==ep for sh in store.shots(pid,sc['id'])) else ()
    for lang in required:
        if lang.upper() in r['subtitles_setting'] and not valid(r.get('subtitles',{}).get(lang,{})):
            r['warnings'].append('Phụ đề '+lang+': thiếu hoặc đổi hash')
    for kind in ('video','audio'):
        if not valid(r.get('editing_tracks',{}).get(kind,{})):r['warnings'].append('Bộ chỉnh sửa: thiếu hoặc đổi hash '+kind)
    burn=control.output_options(store,pid)['burn']
    if burn!=r.get('burn_setting',False):r['warnings'].append('Cần cập nhật lựa chọn phụ đề gắn')
    if burn:
        for lang in required:
            if lang.upper() in r['subtitles_setting'] and not valid(r.get('burned_subtitles',{}).get(lang,{})):r['warnings'].append('Phụ đề gắn '+lang+': thiếu hoặc đổi hash')
    r['warnings']=list(dict.fromkeys(r['warnings']))
    return r

class Engine:
    def __init__(self,store,home,pid,ep,mode,client,model='',capacity=2,stop=None,notify=None,budget=300,wait_limit=1800,allow_refs=False,regen_owner='',resume=False,professional=False,parallel=False,auto_draft=False,max_attempts=MAX_ATTEMPTS,factory_scope=False,direction_gpt=None,shot_ids=None,autonomous=False,refresh_qc=False,post_endpoint=None,production_runtime=None,strict_scene_pool=False,shared_muse_health=None):
        from .center_engine_media import MovieCenterMedia,engine_backend
        from .center_only_policy import center_only
        if mode!='export':engine_backend(client,pid,center_only=center_only())
        from .cp07_studio_candidate import owner_path,authorize_production,assert_non_ufs
        if mode!='export' and not owner_path(home,pid).exists():assert_non_ufs(home,pid)
        if owner_path(home,pid).exists() and mode!='export':
            runtime=authorize_production(store,pid,production_runtime,mode)
            if mode=='film':
                if not allow_refs:raise ValueError('CP07_REQUIRES_MUSE_MEDIA_QC')
                direction_gpt=runtime.production_direction(store) if getattr(runtime,'studio_intelligence',False) else runtime.direction();post_endpoint=runtime.post()
            if getattr(runtime,'studio_intelligence',False):strict_scene_pool=True
        elif production_runtime is not None:raise ValueError('CP07_RUNTIME_OWNER_REQUIRED')
        self.production_runtime=production_runtime
        if type(strict_scene_pool) is not bool or (strict_scene_pool and not autonomous):raise ValueError('SCENE_POOL_REQUIRES_AUTONOMOUS')
        self.strict_scene_pool=strict_scene_pool;self.scene_pool=None;self.scene_pool_admissions=0
        from .cp07_scene_pool import DirectionTurns
        self.direction_turns=DirectionTurns()
        runtime_health=getattr(production_runtime,'muse_health',None)
        if strict_scene_pool and runtime_health is not None:
            if shared_muse_health is not None and shared_muse_health is not runtime_health:raise ValueError('SHARED_MUSE_HEALTH_CONFLICT')
            shared_muse_health=runtime_health
        if shared_muse_health is not None:
            from .cp07_shared_muse_health import SharedMuseHealth
            if not strict_scene_pool or not isinstance(shared_muse_health,SharedMuseHealth):raise ValueError('SHARED_MUSE_HEALTH_REQUIRES_SCENE_POOL')
            shared_muse_health.verify_client(client)
        self.shared_muse_health=shared_muse_health
        self.center_health=None
        if isinstance(client,MovieCenterMedia) and mode!='export':
            from .cp07_shared_muse_health import SharedMuseHealth
            self.center_health=shared_muse_health if shared_muse_health is not None else SharedMuseHealth(client)
        self.autonomous=bool(autonomous);self.pool_view=None;self.resource_wait=False;self.recovery_waiting=False;self.recovery_futures={};self.review_attempts={};self.review_due={};self.deferred_until={};self.recovery_executor=ThreadPoolExecutor(max_workers=2,thread_name_prefix="MuseReconcile") if self.autonomous else None
        self.post_endpoint=post_endpoint
        if post_endpoint is not None:
            from .cp07_cp06_review import check_endpoint
            check_endpoint(post_endpoint,home,pid)
        self.direction_gpt=direction_gpt;self.direction_cache={};self.direction_errors={};self.direction_contexts={};self.shot_ids=None if shot_ids is None else list(shot_ids);self.smart=mode=='film' and direction_gpt is not None
        if self.shot_ids is not None and not self.smart:raise ValueError('Shot scope requires HF16 direction and film mode')
        self.store=store;self.home=Path(home);self.pid=pid;self.ep=ep;self.mode=mode;self.client=client;self.model=model;self.capacity=max(1,int(capacity));self.stop=stop or threading.Event();self.notify=notify or (lambda x:None);self.allow_refs=allow_refs;self.regen_owner=regen_owner
        from .cp07_ufs_auto import auto_master_enabled
        self.ufs_auto=bool(production_runtime is not None and mode in ('master','film') and autonomous and auto_master_enabled(store,pid))
        self.prop_master_enabled=False
        self.serial_owner=None;self.serial_ids=[];self.serial_completed={};self.serial_ep=None
        if production_runtime is not None and mode=='film':
            from .cp07_studio_candidate import read_owner
            from .cp07_ufs_serial import enabled,episode_ids,completed_prefix,next_episode
            owner=read_owner(home,pid)
            from .cp07_ufs_prop_master import enabled as prop_enabled
            self.prop_master_enabled=prop_enabled(owner)
            if self.prop_master_enabled and not self.ufs_auto:raise ValueError('UFS_PROP_MASTER_REQUIRES_AUTO')
            if enabled(owner):
                self.serial_owner=owner;self.serial_ids=episode_ids(store.scenes(pid))
                self.serial_completed=completed_prefix(store,home,pid,owner,self.serial_ids)
                self.serial_ep=next_episode(self.serial_ids,self.serial_completed,ep)
                if shot_ids is not None and self.serial_ep is None:raise ValueError('UFS_SERIAL_NO_PENDING_EPISODE')
        self.path=checkpoint(home,pid) if mode!='export' else Path(home)/'r8'/pid/'export_run.json'
        from .hf16_cp07_recovery import load_resume_checkpoint
        old=load_resume_checkpoint(self.path,pid,ep,mode,self.shot_ids) if resume else read_json(self.path)
        same=resume and old.get('project_id')==pid and old.get('episode')==ep and old.get('mode')==mode and old.get('shot_ids')==self.shot_ids
        self.refresh_ids=set(old.get('refresh_ids',[])) if same else ({sid for sid in self.shot_ids if store.shot(pid,sid)['status']=='QC_PASS'} if self.shot_ids is not None and refresh_qc else set())
        self.refresh_qc=bool(self.refresh_ids);self.refreshed_qc=set()
        self.run_id=uuid.uuid4().hex;self.last_event=None;self.state={'run_id':self.run_id,'project_id':pid,'episode':ep,'mode':mode,'status':'RUNNING','message':'Chuẩn bị','paid_submits':0,'budget':int(budget),'regen_owner':regen_owner,'errors':[],'shot_ids':self.shot_ids,'refresh_qc':self.refresh_qc,'refresh_ids':sorted(self.refresh_ids)}
        if same:
            self.state['resumed_from_run_id']=old['run_id']
            self.state.update({k:old[k] for k in ('paid_submits','budget','regen_owner','new_qc_ids','scoped_post_route','recovered_post_ids') if k in old});self.state['budget']=max(int(budget),int(self.state['budget']));self.regen_owner=self.state['regen_owner']
        from .hf16_cp07_recovery import pending_post, classify_route
        # Revalidate persisted CP07 routes against the current source identity before resuming.
        if resume and self.state.get('scoped_post_route') and mode=='film':
            valid_routes={}
            for sid,route in self.state['scoped_post_route'].items():
                try:
                    sh=store.shot(pid,sid);report=dialogue_r7.report_for(store,pid,sh) or {};qc=report.get('fix01k_p1',{})
                    result={'editor_request_key':qc.get('editor_request_key'),'source_sha256':sh.get('media_hash')} if qc.get('editor_report') else None
                    verdict=classify_route(route,sh,dialogue_r7.sha256(sh['prompt'].encode()),'FIX01L_SMART_POST_V1','SCRIPT_FIRST_FINAL_EDITOR_V1',editor_result=result)
                    if verdict['status'] in ('RECOVERABLE_REQUESTED','RECOVERABLE_EDITOR_RESULT'):valid_routes[sid]=dict(route,shot_id=sid)
                    else:self.state.setdefault('errors',[]).append(sid+' — CP07 route '+verdict['status']+': '+verdict['reason'])
                except (KeyError,TypeError,ValueError):self.state.setdefault('errors',[]).append(sid+' — CP07 route identity unavailable; resume blocked')
            self.state['scoped_post_route']=valid_routes
        from .hf16_cp07_recovery import merge_pending_post
        matching=old.get('project_id')==pid and old.get('episode')==ep and old.get('mode')==mode and old.get('shot_ids')==self.shot_ids
        if matching and mode=='film':
            merge_pending_post(self.state,old,store.shots(pid),lambda sh:dialogue_r7.sha256(sh['prompt'].encode()),validated_only=bool(resume))
        self.batch_regen=isinstance(self.regen_owner,list);self.regen_targets=set(self.regen_owner) if self.batch_regen else set()
        self.auto_draft=bool(auto_draft);self.max_attempts=max(1,min(30,int(max_attempts)));self.factory_scope=bool(factory_scope)
        self.professional=professional;self.parallel=parallel;self.asr_worker=ASRWorker() if parallel else None;self.local_attempts={};self.qc_rechecks=set();self.executor=ThreadPoolExecutor(max_workers=min(self.capacity,20),thread_name_prefix="MuseSubmit") if parallel else None;self.inflight={};self.configured_capacity=self.capacity;self.pool_checked=-1e20;self.pool_count=None;self.wait_limit=wait_limit;self.subtitle_retries=set();self.poll_at={};self.failures={};self.retry_after={};self.local_errors={};self.media_reviewed=set();self.idle_since=time.monotonic();self.initial_revision=store.project(pid)['revision'];self.state['paid_submits']=self.project_submits()
    def review_ufs_master(self,slot,candidates):
        # Existing synchronous path remains for non-production fixtures and
        # legacy clients. Actual UFS production uses independent QC workers.
        if self.parallel and self.ufs_auto and self.strict_scene_pool and isinstance(self.client,MuseClient):
            return self.review_master_async(slot,candidates)
        from .cp07_ufs_auto_master import review_candidate
        from .hf15_auto import MuseTransport
        muse=MuseTransport(self.client,scope=self.pid+'/UFS_MASTER_REVIEW',stop=self.stop,notify=lambda x:self.activity('MASTER_QC',slot['slot_id'],detail=x))
        for a in candidates:
            if self.check_stop():return 'UNCERTAIN'
            try:
                result=review_candidate(self.store,self.pid,slot,a,muse,self.stop)
                if result['decision']=='USE':
                    native.select_candidate(self.store,self.pid,slot['slot_id'],a['asset_id']);return 'USE'
                if result['decision']=='UNCERTAIN':return 'UNCERTAIN'
            except Exception as ex:
                self.local_errors[slot['slot_id']]='Master QC cần đối soát: '+clean_progress_detail(ex)[:200];return 'UNCERTAIN'
        return 'REPAIR'

    def review_master_async(self,slot,candidates):
        from .cp07_master_qc_worker import review_batch,verify_use,verify_repair
        sid=slot['slot_id']
        if not hasattr(self,'master_qc_futures'):
            self.master_qc_futures={};self.master_qc_executor=ThreadPoolExecutor(
                max_workers=min(10,self.configured_capacity),thread_name_prefix='MuseMasterQC')
            self.master_qc_debit=0
        current=self.master_qc_futures.get(sid)
        if current is not None:
            future,signature=current
            if not future.done():return 'WAITING'
            del self.master_qc_futures[sid]
            try:
                if signature!=[(a['asset_id'],a['sha256']) for a in candidates]:
                    raise ValueError('Master candidates changed during QC; preserve evidence')
                verdict,aid=future.result()
                if verdict=='USE':verdict=verify_use(self.store,self.pid,slot,candidates,aid,self.stop)
                elif verdict=='REPAIR':verdict=verify_repair(self.store,self.pid,slot,candidates,self.stop)
                self.activity('MASTER_QC',sid,detail=verdict)
                return verdict
            except Exception as ex:
                self.local_errors[sid]='Master QC cần đối soát: '+clean_progress_detail(ex)[:200]
                return 'UNCERTAIN'
        if sid in self.local_errors:return 'UNCERTAIN'
        if self.check_stop():return 'UNCERTAIN'
        # Count outstanding admissions conservatively between health snapshots.
        # Gateway independently enforces actual account lease/cooldown.
        if self.scene_pool is None or self.scene_pool['free'].get('text',0)<=self.scene_pool_admissions+self.master_qc_debit:
            self.resource_wait=True;return 'WAITING'
        if len(self.master_qc_futures)>=max(1,self.capacity):
            self.resource_wait=True;return 'WAITING'
        client=self.client.fork()
        try:
            future=self.master_qc_executor.submit(review_batch,self.store.path,self.pid,dict(slot),
                [dict(a) for a in candidates],client,self.stop)
        except Exception:
            client.session.close();raise
        self.master_qc_futures[sid]=(future,[(a['asset_id'],a['sha256']) for a in candidates])
        self.master_qc_debit+=1
        self.activity('MASTER_QC',sid,detail='QUEUED · independent QC worker')
        return 'WAITING'

    def regen_done(self,target,name):
        if self.batch_regen:
            self.regen_targets.discard(target);self.regen_owner=sorted(self.regen_targets)
        else:self.regen_owner=''
        self.state['regen_owner']=self.regen_owner;self.say('Đã xử lý yêu cầu tạo lại '+name)
    def project_submits(self):
        return self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE project_id=? AND account_email='AUTO_POOL'",(self.pid,))['n']
    def analyze(self,sh):
        from .hf16_fix01j import settings,recognize
        cfg=settings(self.home,self.pid)
        def run(shot,model):
            self.activity('AUDIO_QC',shot['id'],detail='ASR · '+Path(model).name+' · đang nhận dạng')
            result=self.asr_worker.analyze(shot,model,self.stop) if self.asr_worker else dialogue_r7.analyze_video(shot,model)
            self.activity('AUDIO_QC',shot['id'],detail='ASR · '+Path(model).name+' · đã nhận dạng')
            return result
        return recognize(sh,self.model,cfg,run) if cfg['enabled'] else run(sh,self.model)
    def local_retry(self,key,fn):
        # Bounded retry only for local idempotent operations; no paid submission here.
        for attempt in range(2):
            if self.check_stop():raise RuntimeError('Đã tạm dừng')
            try:return fn()
            except Exception as ex:
                self.activity('LOCAL_RETRY',key,detail=type(ex).__name__)
                if attempt:raise
    def say(self,msg,status='RUNNING',errors=None):
        self.state.update(status=status,message=clean_progress_detail(msg),updated_at=time.time())
        if status!='RUNNING':self.state['activity']={'stage':status,'target':'','profile':'','percent':None,'detail':''}
        if errors is not None:self.state['errors']=[clean_progress_detail(e) for e in errors[:50]]
        atomic_json(self.path,self.state);self.notify(dict(self.state))
        key=(status,self.state['message'])
        if key!=self.last_event:
            control.event(self.store,self.pid,self.run_id,'STATE',detail=key[0]);self.last_event=key
    def activity(self,stage,target='',jid='',detail='',done=None,total=None,pid=None):
        from .progress import units_percent
        pid=pid or self.pid
        control.event(self.store,pid,self.run_id,stage,target,jid,detail)
        name=control.identity(self.store,jid)['profile_label'] if jid else ''
        previous=self.state.get('activity',{});started=previous.get('started_at',time.time()) if previous.get('stage')==stage and previous.get('target')==target else time.time()
        self.state.update(activity={'started_at':started,'stage':stage,'target':target,'profile':name,'percent':units_percent(done,total),'detail':clean_progress_detail(detail)},updated_at=time.time())
        atomic_json(self.path,self.state);self.notify(dict(self.state))
    def progress(self,stage,target='',jid='',pid=None):
        last=[None,0.]
        def report(label,done=None,total=None,detail=''):
            if self.check_stop():raise RuntimeError('Đã yêu cầu tạm dừng an toàn')
            from .progress import units_percent
            now=time.monotonic();pc=units_percent(done,total)
            if pc==last[0] and now-last[1]<2:return
            if now-last[1]<1 and pc!=100:return
            last[:]=[pc,now];self.activity(stage,target,jid,label,done,total,pid)
        return report
    def check_stop(self):return self.stop.is_set()
    def recovery_status(self):
        """Expose a provider-free actionable CP07 checkpoint status."""
        from .hf16_cp07_recovery import checkpoint_status
        return checkpoint_status(self.state,self.store.shots(self.pid),lambda sid: sid in self.state.get('recovered_post_ids',[]) and self.state.get('scoped_post_route',{}).get(sid,{}).get('status') in ('REQUESTED','LOCAL_RETRY_REQUIRED'))
    def jobs(self,t):return self.store.many('SELECT * FROM muse_jobs WHERE project_id=? AND shot_id=? ORDER BY created_at,id',(self.pid,t))
    def pending(self,t):return [j for j in self.jobs(t) if j['status'].lower() in ACTIVE]
    def can_submit(self,t):
        if self.check_stop():return False,'Đã tạm dừng'
        from .hf16_legacy_recovery import refusal_recorded
        refused=[j for j in self.jobs(t) if refusal_recorded(j)]
        if refused:return False,'PROVIDER_REFUSAL_RECORDED · Job '+refused[-1]['id']+' · Không tự gửi lại/đổi Muse; giữ nguyên kết quả cũ'
        if getattr(self,'center_health',None) is not None:
            # This is a shared upper bound, not a local reservation or per-kind quota.
            if self.scene_pool is None or self.scene_pool['shared_available']<=self.scene_pool_admissions+getattr(self,'master_qc_debit',0):
                self.resource_wait=True;return False,'Đang chờ suất chung do Gateway Center báo'
        if self.parallel and not muse_pool.free_memory_ok():return False,'Đang chờ suất Muse (RAM thấp)'
        if self.autonomous:
            kind='image' if native.get_slot(self.store,self.pid,t) else 'video'
            if self.pool_view is None or not self.pool_view['eligible'].get(kind,0):
                self.resource_wait=True;return False,'Đang chờ suất Muse phù hợp ('+kind+')'
            if self.strict_scene_pool:
                from .cp07_scene_pool import admission
                sc=self.store.shot(self.pid,t) if kind=='video' else None
                scene_id=sc['scene_id'] if sc else None
                active_scenes=set()
                if scene_id:
                    active_scenes={x[0] for x in self.store.db.execute(
                        "SELECT DISTINCT s.scene_id FROM muse_jobs j JOIN shots s ON j.project_id=s.project_id AND j.shot_id=s.id WHERE j.project_id=? AND j.kind='video' AND LOWER(j.status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')",(self.pid,))}
                reason=admission(self.scene_pool,kind,self.scene_pool_admissions+getattr(self,'master_qc_debit',0),scene_id,active_scenes)
                if reason=='SCENE_VIDEO_ALREADY_ACTIVE':
                    # An unresolved job locks its scene, not the account pool.
                    # Existing reconciliation decides whether to wait or review.
                    return False,'Scene còn video chưa đối soát; không gửi trùng'
                if reason:
                    self.resource_wait=True;return False,'Đang chờ suất Muse: '+reason
            if time.monotonic()<self.deferred_until.get(t,0):
                self.recovery_waiting=True;return False,'Đang chờ đối soát'
        elif self.parallel and self.pool_count==0:return False,'Đang chờ suất Muse (gateway chưa có tài khoản khả dụng)'
        if self.project_submits()>=self.state['budget']:return False,'Đã hết ngân sách lượt gửi'
        if len(self.jobs(t))>=self.max_attempts:return False,'Đã đạt giới hạn '+str(self.max_attempts)+' lần tạo; cần xem lại'
        if self.pending(t) or any(j['status'].lower()=='legacy_review' for j in self.jobs(t)):return False,'Còn tác vụ chưa có kết quả'
        if self.smart or self.autonomous:
            from .hf16_legacy_recovery import permit,pre_send,response_for
            failed=self.review_failures(t)
            if failed and ((len(failed)>2 and not (self.autonomous and sum(not pre_send(j,response_for(j)) for j in failed)<=1)) or not all(permit(self.home,self.pid,j) for j in failed)):
                return False,'Media Job cần đối soát; dùng XỬ LÝ MEDIA JOB LỖI nếu là timeout cũ đã kiểm tra, không tự gửi trùng' 
        # Truly ambiguous jobs reserve capacity; known local errors are reconciled first.
        active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n']
        if self.autonomous:
            active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed') AND (provider_jobid!='' OR LOWER(status)='submitting')")['n']
        if getattr(self,'center_health',None) is not None:
            from .center_engine_media import recorded_job_backend
            # The Center owns global capacity. Old legacy rows in other projects
            # cannot consume this project's local worker limit. Same-target
            # unresolved jobs still block above, and existing evidence is retained.
            rows=self.store.many('SELECT * FROM muse_jobs WHERE project_id=?',(self.pid,))
            active=sum(1 for j in rows if recorded_job_backend(j)=='HUB' and j['status'].lower() in ACTIVE and (not self.autonomous or j['provider_jobid'] or j['status'].lower()=='submitting'))
        if active+len(getattr(self,'master_qc_futures',{}))>=self.capacity:
            known=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('started','queued','pending','running','processing','in_progress','completed','unknown') AND provider_jobid!=''")['n']
            return False,'Đang chờ suất Muse' if known else 'Job chưa rõ kết quả đang giữ suất Muse' 
        return True,''
    def review_failures(self,t):
        return [j for j in self.jobs(t) if j['status'].lower() in FAILED and not str(j['error'] or '').startswith('R8: HF04 xác nhận lỗi local trước HTTP:')]
    def normalize_old(self,j):
        if j['status'].lower()=='unknown' and not j['provider_jobid'] and j['error'] in OLD_LOCAL_ERRORS:
            self.store.update_job(j['id'],'failed',error='R8: HF04 xác nhận lỗi local trước HTTP: '+j['error']);return True
        return False
    def update_remote(self,jid,r):
        remote=verify_response_job(r);assets=(r.get('result') or {}).get('assets') or []
        j=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(jid,));asset=next((a.get('assetId') for a in assets if a.get('type')==j['kind']),'')
        from .center_engine_media import MovieCenterMedia,engine_backend
        from .center_only_policy import center_only
        if engine_backend(self.client,j['project_id'],center_only=center_only())=='HUB':
            if r.get('backend')!='HUB':raise ValueError('CENTER_RESPONSE_REQUIRED')
            self.client.assert_owned_job(jid,remote,j['kind'])
        elif r.get('backend')=='HUB':raise ValueError('CENTER_RESPONSE_REQUIRES_CENTER_CLIENT')
        if j['provider_jobid'] and j['provider_jobid']!=remote:raise ValueError('Task ID thay đổi, không gắn nhầm kết quả')
        # Never discard a valid remote task ID because account metadata disagrees.
        prior_label=control.identity(self.store,jid)['profile_label']
        try:control.bind_identity(self.store,jid,r)
        except ValueError:
            control.record_identity_conflict(self.store,jid)
            self.activity('MUSE_IDENTITY_CONFLICT',j['shot_id'],jid,'Account ID mâu thuẫn; cần đối soát',pid=j['project_id'])
        self.store.update_job(jid,r.get('status','UNKNOWN'),provider_jobid=remote,asset_id=asset or '',raw=r,error=str(r.get('error') or ''))
        if j['status']!=r.get('status','UNKNOWN') or not j['provider_jobid'] or prior_label!=control.identity(self.store,jid)['profile_label']:
            self.activity('MUSE_STATUS',j['shot_id'],jid,str(r.get('status','UNKNOWN')),pid=j['project_id'])
    def submit(self,t,kind,prompt,refs,size,duration=0,inputs=None):
        from .center_engine_media import engine_backend, engine_prepare_media
        from .center_only_policy import center_only
        backend=engine_backend(self.client,self.pid,center_only=center_only())
        engine_prepare_media(self.client,self.pid,kind,size,duration,center_only=center_only())
        ok,why=self.can_submit(t)
        if not ok:raise ValueError(why)
        # All source hashes are verified before creating local job. Adapter verifies/encodes bytes again.
        for a in refs:
            if file_sha256(a['local_path'])!=a['sha256']:raise ValueError('Ảnh tham chiếu đã đổi')
        if self.smart or self.autonomous:
            from .hf16_legacy_recovery import check_inputs,legacy,pre_send,response_for,approval_path
            for old in self.review_failures(t):
                if not check_inputs(self.home,self.pid,old,kind,prompt,refs,size,duration):raise ValueError('Media Job: nguồn prompt/reference đã đổi; cần review, không tự tạo lại')
                # Fresh exact GET immediately before any replacement; a late result takes precedence.
                try:remote=self._lookup_media(old)
                except Exception:
                    if not self.autonomous:raise
                    self.deferred_until[t]=time.monotonic()+15;self.recovery_waiting=True;raise autonomous_engine.Deferred('Chờ đối soát đúng Job')
                if verify_response_job(remote)!=old['provider_jobid']:raise ValueError('Media Job: remote ID mismatch')
                if remote.get('status')=='completed':
                    if read_json(approval_path(self.home,self.pid,old['id'])).get('decision')=='USER_REVIEWED_COMPLETED_REJECTED_NEW_TAKE':
                        raise ValueError('Kết quả Legacy đã bị QC loại nay có receipt; cần đối soát không tự chọn ảnh đã loại')
                    self.update_remote(old['id'],remote)
                    if self.autonomous:
                        self.recovery_waiting=True;raise autonomous_engine.Deferred('Đã tìm thấy kết quả cũ; tự tiếp tục tải')
                    raise ValueError('Đã tìm thấy kết quả cũ; Tiếp tục để tải, không gửi mới')
                if str(remote.get('status','')).lower() in ACTIVE:
                    self.update_remote(old['id'],remote)
                    if self.autonomous:
                        self.recovery_waiting=True;raise autonomous_engine.Deferred('Job cũ hoạt động lại; tự chờ, không gửi mới')
                    raise ValueError('Job cũ hoạt động lại; không gửi mới')
                if not ((legacy(old,response_for(old)) and legacy(old,remote)) or (pre_send(old,response_for(old)) and pre_send(old,remote))):raise ValueError('Media Job: kết quả đã đổi hoặc chưa rõ; không gửi mới')
        if kind=='video' and refs and not self.allow_refs:raise ValueError('Cần xác nhận thử video reference tại Cài đặt')
        if self.check_stop():return
        jid=self.store.save_job(self.pid,t,'AUTO_POOL',kind,backend='HUB') if backend=='HUB' else self.store.save_job(self.pid,t,'AUTO_POOL',kind)
        if self.strict_scene_pool or getattr(self,'center_health',None) is not None:
            self.scene_pool_admissions+=1
            self.state['scene_pool_admission_debit']=self.scene_pool_admissions
        if kind=='image':
            with self.store.transaction():self.store.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(jid,self.pid,t,json.dumps(inputs or {}),''))
        from .hf14_policy import write
        write(self.home/'hf14'/self.pid/'job_evidence'/(jid+'.json'),{'job_id':jid,'target':t,'kind':kind,'backend':backend,'prompt_sha256':dialogue_r7.sha256(prompt.encode()),'references':[{'asset_id':a['asset_id'],'sha256':a['sha256']} for a in refs],'size':size,'duration':duration,**({'replacement_of':[j['id'] for j in self.review_failures(t)]} if (self.smart or self.autonomous) and self.review_failures(t) else {}),**({'shot_gate':self.shot_gate} if kind=='video' and self.smart else {})})
        write(self.home/'hf16'/self.pid/'muse_prompt_receipts'/(jid+'.json'),{'job_id':jid,'target':t,'kind':kind,'backend':backend,'prompt':prompt,'prompt_sha256':dialogue_r7.sha256(prompt.encode()),'state':'PREPARED_FOR_SUBMISSION_NOT_PROVIDER_CONFIRMED',**({'shot_gate_required':True} if kind=='video' and self.smart else {})})
        self.state['paid_submits']=self.project_submits();self.say('Muse đang nhận yêu cầu '+t);self.activity('MUSE_SUBMIT',t,jid,kind)
        # Snapshot evidence before submitting in a worker.
        references=[dict(a) for a in refs]
        def request():
            # Separate Session per in-flight request; never share SQLite or Qt with HTTP threads.
            client=self.client.fork() if hasattr(self.client,'fork') else self.client
            try:
                from .center_engine_media import engine_submit_media
                from .center_only_policy import center_only
                return engine_submit_media(client,self.pid,jid,kind,prompt,references,size,duration,allow_refs=self.allow_refs,center_only=center_only())
            finally:
                if client is not self.client:client.session.close()
        if self.executor:self.inflight[jid]=(t,self.executor.submit(request))
        else:
            try:self.update_remote(jid,request())
            except Exception as ex:self.submit_error(jid,t,ex)
    def submit_error(self,jid,t,ex):
        if isinstance(ex,ReferenceErrorBeforeSend):
            self.store.update_job(jid,'failed',error=str(ex));self.local_errors[t]=t+' — '+str(ex)[:200]
        else:self.store.update_job(jid,'UNKNOWN',error=clean_progress_detail(ex)[:350])
        self.activity('MUSE_SUBMIT_ERROR',t,jid,type(ex).__name__)
    def drain(self):
        moved=False
        for jid,(t,f) in list(self.inflight.items()):
            if not f.done():continue
            del self.inflight[jid]
            try:self.update_remote(jid,f.result())
            except Exception as ex:self.submit_error(jid,t,ex)
            moved=True
        return moved
    def refresh_pool(self):
        if getattr(self,'center_health',None) is not None:
            if time.monotonic()-self.pool_checked<5:return
            self.pool_checked=time.monotonic()
            from .cp07_shared_muse_health import legacy_view
            from .cp07_scene_pool import refresh_debit
            report=self.center_health.refresh()
            self.scene_pool=report['observation'];self.pool_view=legacy_view(self.scene_pool)
            self.scene_pool_admissions=refresh_debit(self.inflight)
            self.pool_count=None if self.scene_pool is None else self.scene_pool['ready_or_busy_total']
            self.capacity=min(self.configured_capacity,self.pool_count or 0)
            self.state.update(shared_muse_health=report,scene_pool=self.scene_pool,
                scene_pool_capacity=self.capacity,scene_pool_admission_debit=self.scene_pool_admissions,
                pool_count=self.pool_count,pool_capacity=self.capacity,pool_view=self.pool_view)
            return
        if self.autonomous:
            if time.monotonic()-self.pool_checked<5:return
            self.pool_checked=time.monotonic()
            if hasattr(self,'master_qc_futures'):self.master_qc_debit=sum(not f.running() and not f.done() for f,_ in self.master_qc_futures.values())
            try:
                if self.shared_muse_health is not None:
                    from .cp07_shared_muse_health import legacy_view
                    report=self.shared_muse_health.refresh()
                    self.scene_pool=report['observation']
                    self.pool_view=legacy_view(self.scene_pool)
                    from .cp07_scene_pool import refresh_debit
                    self.scene_pool_admissions=refresh_debit(self.inflight)
                    self.state['shared_muse_health']=report
                else:
                    cl=self.client.fork() if hasattr(self.client,'fork') else self.client
                    try:
                        if cl is not self.client:cl.timeout=5
                        accounts=cl.accounts();health=cl.pool_health()
                    finally:
                        if cl is not self.client:cl.session.close()
                    self.pool_view=autonomous_engine.pool_view(accounts,health)
                    if self.strict_scene_pool:
                        from .cp07_scene_pool import observe
                        self.scene_pool=observe(accounts,health)
                        from .cp07_shared_muse_health import legacy_view
                        # Admission and display derive from one conservative view.
                        self.pool_view=legacy_view(self.scene_pool)
                        from .cp07_scene_pool import refresh_debit
                        self.scene_pool_admissions=refresh_debit(self.inflight)
            except Exception:
                self.pool_view=None;self.scene_pool=None
            if self.pool_view is not None:
                n=max(self.pool_view['eligible'].values());self.pool_count=n;self.capacity=max(1,min(self.configured_capacity,n))
            else:self.pool_count=None
            if self.strict_scene_pool:
                self.pool_count=None if self.scene_pool is None else self.scene_pool['ready_or_busy_total']
                self.capacity=min(self.configured_capacity,self.pool_count or 0)
                self.state['scene_pool']=self.scene_pool
                self.state['scene_pool_capacity']=self.capacity
                self.state['scene_pool_admission_debit']=self.scene_pool_admissions
            self.state.update(pool_count=self.pool_count,pool_capacity=self.capacity,pool_view=self.pool_view)
            return
        if not self.parallel or not hasattr(self.client,'accounts') or time.monotonic()-self.pool_checked<30:return
        self.pool_checked=time.monotonic()
        try:
            n=muse_pool.enabled_count(self.client.accounts());self.pool_count=n
            if n is not None:self.capacity=max(1,min(self.configured_capacity,n))
            self.state['pool_count']=n;self.state['pool_capacity']=self.capacity
        except Exception:
            self.pool_count=None;self.capacity=self.configured_capacity;self.state['pool_count']=None;self.state['pool_capacity']=self.capacity
    def download(self,j):
        kind=j['kind'];pid=j['project_id'];target=j['shot_id'];jid=j['id']
        from .workspace_paths import media_directory
        root=media_directory(self.home,pid,'shots' if kind=='video' else 'masters');root.mkdir(parents=True,exist_ok=True)
        from .center_engine_media import engine_download_suffix
        from .center_only_policy import center_only
        suffix=engine_download_suffix(self.client,pid,jid,j['provider_jobid'],j['asset_id'],kind,center_only=center_only())
        path=root/(target+'_'+jid+suffix)
        # A completed result can be recovered after a crash without sending another paid job.
        # If a previous attempt left a file, never overwrite it or assume its origin.
        if path.is_file():path=root/(target+'_'+jid+'_'+uuid.uuid4().hex[:8]+path.suffix)
        self.activity('DOWNLOAD',target,jid,pid=pid)
        if isinstance(self.client, MuseClient):
            self.client.download(j['asset_id'],path,kind,progress=self.progress('DOWNLOAD',target,jid,pid))
        else:self.client.download(j['asset_id'],path,kind)
        digest=file_sha256(path)
        if kind=='video':
            probe_media(path);sh=self.store.shot(pid,target)
            if not sh:raise ValueError('Shot không tồn tại')
            # A stray old completed job must not replace an already reviewed/current clip.
            latest=self.store.one('SELECT id FROM muse_jobs WHERE project_id=? AND shot_id=? ORDER BY created_at DESC,rowid DESC LIMIT 1',(pid,target))
            if latest and latest['id']==jid and (not sh['media_path'] or (sh['status']=='QC_FAIL' and sh['qc_note'].startswith('R8 kỹ thuật tự động'))):self.store.set_shot_media(pid,target,path,digest)
            else:
                with self.store.transaction():self.store._event(pid,'R8_EXTRA_VIDEO_PRESERVED',jid)
        else:
            technical_image(path)
            att=self.store.one('SELECT * FROM native_attempts WHERE job_id=?',(jid,))
            slot=native.get_slot(self.store,pid,att['slot_id']) if att else None
            if slot:
                aid=self.store.register_media_asset(pid,slot['owner_type'],slot['owner_id'],path,slot['role'])
                with self.store.transaction():self.store.db.execute('UPDATE native_attempts SET asset_id=? WHERE job_id=?',(aid,jid))
            else:
                typ=next((t for t in ('character','environment') if asset_reuse.owner(self.store,pid,t,target)),None)
                if not typ:raise ValueError('Không có owner hợp lệ của ảnh')
                self.store.register_media_asset(pid,typ,target,path,'muse_download')
                o=asset_reuse.owner(self.store,pid,typ,target)
                if o['status']!='APPROVED':self.store.set_master_image(pid,native.KINDS[typ],target,path)
        self.store.update_job(jid,'DOWNLOADED',media_path=str(path));self.activity('DOWNLOADED',target,jid,pid=pid)
    def _lookup_media(self,j,client=None):
        from .center_engine_media import engine_lookup_media
        from .center_only_policy import center_only
        return engine_lookup_media(self.client if client is None else client,j,center_only=center_only())
    def _recovery_lookup(self,j):
        client=self.client.fork() if hasattr(self.client,'fork') else self.client
        try:
            if client is not self.client:client.timeout=5
            return self._lookup_media(j,client)
        finally:
            if client is not self.client:client.session.close()
    def reconcile_background(self,targets):
        moved=False;now=time.monotonic();waiting=False
        for jid,(j,f) in list(self.recovery_futures.items()):
            if not f.done():waiting=True;continue
            del self.recovery_futures[jid]
            self.review_due[jid]=now+30
            try:
                response=f.result();remote=verify_response_job(response)
                if j['provider_jobid'] and remote!=j['provider_jobid']:raise ValueError('Remote ID mismatch')
                current=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(jid,))
                if not current or current['status'].lower() not in FAILED|{'unknown','submitting'}:continue
                status=response.get('status')
                if status in ('completed','started') or (not j['provider_jobid'] and status=='failed'):
                    self.update_remote(jid,response);moved=True
                elif status=='failed':
                    self.store.update_job(jid,current['status'],raw=response,error=str(response.get('error') or current['error']))
                    from .hf16_legacy_recovery import permit
                    refreshed=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(jid,))
                    if refreshed and permit(self.home,self.pid,refreshed):moved=True
            except Exception as ex:self.activity('MUSE_REVIEW_LOOKUP',j['shot_id'],jid,type(ex).__name__)
        for j in self.store.jobs(self.pid):
            jid=j['id'];status=j['status'].lower()
            if j['shot_id'] not in targets or j['account_email']!='AUTO_POOL' or jid in self.inflight or jid in self.recovery_futures:continue
            if status not in FAILED and not (status in ('unknown','submitting') and not j['provider_jobid']):continue
            if not j['provider_jobid'] and not hasattr(self.client,'job_by_key'):continue
            if status in FAILED:
                from .hf16_legacy_recovery import permit,response_for
                if permit(self.home,self.pid,j):continue
                from .hf16_legacy_recovery import refusal_recorded
                if refusal_recorded(j):continue
                if any(k['id']!=jid and k['status'].lower() not in FAILED for k in self.jobs(j['shot_id'])):continue
            if self.review_attempts.get(jid,0)>=3:continue
            waiting=True
            if now<self.review_due.get(jid,0) or len(self.recovery_futures)>=2 or self.check_stop():continue
            self.review_attempts[jid]=self.review_attempts.get(jid,0)+1
            self.recovery_futures[jid]=(dict(j),self.recovery_executor.submit(self._recovery_lookup,dict(j)))
        self.state['recovery_pending']=len(self.recovery_futures)
        self.state['recovery_attempts']=dict(self.review_attempts)
        self.recovery_waiting=self.recovery_waiting or waiting
        return moved,waiting
    def collect(self,targets):
        if self.drain():return True,True,[]
        waiting=bool(self.inflight);blocked=[]
        if self.autonomous:
            moved,recovering=self.reconcile_background(targets);waiting=waiting or recovering
            if moved:return True,True,[]
        # FIX01G: a known failed media job is looked up once per run. Only a
        # completed result on the exact remote ID can be recovered; never POST here.
        if self.smart and not self.autonomous and not self.check_stop():
            for j in self.store.jobs(self.pid):
                if (j['shot_id'] not in targets or j['status'].lower() not in FAILED or
                    not j['provider_jobid'] or j['id'] in self.media_reviewed):continue
                self.media_reviewed.add(j['id'])
                try:
                    r=self._lookup_media(j)
                    if verify_response_job(r)!=j['provider_jobid']:raise ValueError('Remote ID mismatch')
                    if r.get('status')=='completed':
                        self.update_remote(j['id'],r);return True,True,[]
                    # Refresh diagnostic only for same task, without promoting state.
                    if r.get('status')=='failed':self.store.update_job(j['id'],j['status'],raw=r,error=str(r.get('error') or j['error']))
                except Exception as ex:self.activity('MUSE_REVIEW_LOOKUP',j['shot_id'],j['id'],type(ex).__name__)
        # Reconcile known remote jobs globally; never submit another project's work.
        jobs=self.store.many("SELECT id,project_id,shot_id,kind,status,provider_jobid,asset_id,account_email,error,response_json FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed') ORDER BY created_at,id")
        for j in jobs:
            from .center_engine_media import MovieCenterMedia
            if (self.factory_scope or isinstance(self.client,MovieCenterMedia)) and j['project_id']!=self.pid:continue
            scoped=j['project_id']==self.pid and j['shot_id'] in targets
            if j['status'].lower() not in ACTIVE:continue
            if not scoped and (not j['provider_jobid'] or j['account_email']!='AUTO_POOL'):continue
            jid=j['id'];status=j['status'].lower()
            if jid in self.inflight or (self.autonomous and jid in self.recovery_futures):
                waiting=True;continue
            if self.normalize_old(j):return True,False,[]
            if not j['provider_jobid']:
                if not self.autonomous and scoped and isinstance(self.client,(MuseClient,MovieCenterMedia)) and jid not in self.media_reviewed and j['account_email']=='AUTO_POOL':
                    self.media_reviewed.add(jid)
                    try:
                        self.update_remote(jid,self._lookup_media(j));return True,True,[]
                    except Exception as ex:self.activity('MUSE_LOOKUP_KEY',j['shot_id'],jid,type(ex).__name__)
                if status=='submitting':self.store.update_job(jid,'UNKNOWN',error='Interrupted before remote ID was saved')
                blocked.append(j['shot_id']+' — chưa rõ kết quả gửi; không gửi trùng');continue
            if self.failures.get(jid,0)>=3:
                if self.parallel and time.monotonic()>=self.retry_after.get(jid,float('inf')):
                    self.failures[jid]=0
                else:
                    blocked.append(j['shot_id']+' — không lấy được kết quả sau 3 lần; chờ kiểm tra lại')
                    if self.parallel:waiting=True
                    continue
            waiting=True
            if self.check_stop() or time.monotonic()<self.poll_at.get(jid,0):continue
            self.poll_at[jid]=time.monotonic()+12
            try:
                if status=='completed' and j['asset_id']:self.download(j)
                else:self.update_remote(jid,self._lookup_media(j))
                self.failures.pop(jid,None)
                # A successful poll of a still-running task isn't progress for idle timeout.
                cur=self.store.one('SELECT status FROM muse_jobs WHERE id=?',(jid,))['status'].lower()
                return cur!=status,True,blocked
            except Exception as ex:
                self.failures[jid]=self.failures.get(jid,0)+1;self.retry_after[jid]=time.monotonic()+60;self.activity('MUSE_POLL_ERROR',j['shot_id'],jid,type(ex).__name__,pid=j['project_id']);blocked.append(j['shot_id']+' — lỗi lấy kết quả: '+str(ex)[:160])
        return False,waiting,blocked
    def candidates(self,slot):
        if pro_master.is_sheet(slot):return pro_master.candidates(self.store,self.pid,slot)
        return self.store.many('SELECT DISTINCT l.* FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.project_id=? AND n.slot_id=? ORDER BY l.created_at DESC',(self.pid,slot['slot_id']))
    def scope(self):
        from .hf16_shot_scope import scope
        p=Plan(self.store,self.pid)
        if self.serial_owner is not None:
            if self.serial_ep is None:return p,[],[],[]
            from .cp07_ufs_serial import scope_guard
            scenes,shots,slots=scope(p,self.serial_ep,self.shot_ids)
            scope_guard(scenes,shots,slots,p.scenes,p.shots,self.serial_ep)
            return p,scenes,shots,slots
        scenes,shots,slots=scope(p,self.ep,self.shot_ids)
        return p,scenes,shots,slots
    def direction(self,sh):
        if self.direction_gpt is None:return None
        from . import hf16_direction as hd
        ctx=hd.context_for(self.store,self.pid,sh);hd.require_production_boundary(ctx);key=ctx['input_sha256'];self.direction_contexts[sh['id']]=ctx
        if key in self.direction_cache and getattr(self.production_runtime,'studio_intelligence',False):
            # Existing completed journal owns provenance; validate planned
            # identity on reuse rather than bypassing with the memory cache.
            from .cp07_direction_bridge import bind_direction
            journal=hd.DirectionJournal(self.home)
            folder=journal.root/self.pid/sh['id']/key
            from filelock import FileLock
            with FileLock(str(folder/'direction.lock'),timeout=0):
                bind_direction(folder,ctx,journal.rows(key),self.direction_gpt)
        if key not in self.direction_cache:
            journal=hd.DirectionJournal(self.home)
            rows=journal.rows(key)
            if self.autonomous and getattr(self.direction_gpt,'mode',None)=='MUSE ONLY' and not (rows and rows[-1]['state']=='PASS') and (self.pool_view is None or not self.pool_view['eligible']['text']):
                self.resource_wait=True;raise autonomous_engine.Deferred('Chờ Muse Text khả dụng')
            if self.smart and not (rows and rows[-1]['state']=='PASS'):
                from contextlib import closing
                import sqlite3
                with closing(sqlite3.connect(journal.dbpath)) as db:
                    old=db.execute("SELECT state FROM attempts WHERE project=? AND shot=? AND input_sha<>? AND state IN ('REFUSED','REQUESTED')",(self.pid,sh['id'],key)).fetchone()
                if old:raise ValueError('HF16 prior '+old[0]+' on changed input; review old Job, no automatic resend')
            try:
                self.direction_cache[key]=journal.run(ctx,self.direction_gpt,lambda m:self.say(m),self.check_stop)
            except Exception as ex:
                # Unified core explicitly persists WAITING_PROVIDER before
                # returning this pre-send error. Retry only the same logical
                # journal attempt, never an unknown/refused request.
                from .cp07_unified_router import RouteError
                if self.autonomous and self.shared_muse_health is not None and isinstance(ex,RouteError) and str(ex)=='NO_READY_PROVIDER_PRE_SEND':
                    self.resource_wait=True
                    raise autonomous_engine.Deferred('Chờ AI khả dụng; giữ Direction Job') from None
                raise
        return self.direction_cache[key]
    def _image(self,slot):
        if self.auto_draft and pro_master.is_sheet(slot):
            s,spec,refs=pro_master.prepare_draft(self.store,self.pid,slot)
            if spec.get('prompt_source')!='GPT':raise ValueError('Thiếu Prompt bảng Master từ GPT; không tự sáng tác')
        elif self.prop_master_enabled and slot['owner_type']=='keyframe':s,spec,refs=native.prepare(self.store,self.pid,slot['slot_id'],ufs_auto_frame=True)
        else:s,spec,refs=native.prepare(self.store,self.pid,slot['slot_id'])
        keys=list(spec['reference_asset_keys']);extra={}
        if self.professional:keys,extra=pro_master.references(self.store,self.pid,s,spec,refs);refs.update(extra)
        from .hf14_policy import sheet_prompt
        prompt=sheet_prompt(s['role'],spec['prompt'],spec.get('prompt_source'))+('\nAvoid: '+spec['negative_prompt'] if spec.get('negative_prompt') else '')
        if self.direction_gpt is not None and s['owner_type']=='keyframe':
            sh=self.store.shot(self.pid,s['owner_id']);direction=self.direction(sh)
            obj=direction[0];tail=s['role']=='last_keyframe';states={k:{part:seg[-1 if tail else 0]['v'] for part,seg in tracks.items()} for k,tracks in obj['actors'].items()}
            if self.prop_master_enabled:
                from .cp07_ufs_prop_master import ensure_for_shot,prompt_binding
                props=ensure_for_shot(self,self.direction_contexts[sh['id']],obj,[refs[x] for x in keys])
                if props is None:return
                for sid,a in props:
                    if a['asset_id'] not in [refs[x]['asset_id'] for x in keys]:keys.append(sid);refs[sid]=a
                prompt+=prompt_binding(props)+'\nHF16 STATIC PROP STATE: '+json.dumps({p['id']:p['tracks'][-1 if tail else 0]['v'] for p in obj['props']},ensure_ascii=False)
            prompt+='\nHF16 STATIC FRAME STATE (authoritative for pose, preserve approved references): '+json.dumps(states,ensure_ascii=False)
        if extra:prompt+='\nAdditional multi-view reference sheets are identity/layout guidance only. Render ONE clean cinematic frame (or the requested storyboard), not a copy of the reference grid.'
        from .film_skill_recipe import media_prompt_for_project
        task={'character':'MASTER_IMAGE','environment':'MASTER_IMAGE','storyboard':'STORYBOARD_IMAGE','keyframe':'KEYFRAME_IMAGE'}.get(s['owner_type'])
        if task is not None:prompt=media_prompt_for_project(self.store,self.pid,prompt,task,target=s['slot_id'])
        self.submit(s['slot_id'],'image',prompt,[refs[x] for x in keys],spec['aspect_ratio'],inputs={k:a['asset_id'] for k,a in refs.items()})
    def _video(self,sh):
        refs=native.shot_assets(self.store,self.pid,sh)
        if refs is None:raise ValueError('Cần gói sản xuất native schema 3.0')
        planned=self.direction(sh);prop_refs=[]
        if self.smart:
            from .hf16_shot_scope import verify_shot_gate,continuity_ready,gate_assets
            from .hf16_direction import context_for
            ctx=context_for(self.store,self.pid,sh)
            if not continuity_ready(self.store,self.pid,sh,ctx,self.local_errors,self.pending):raise ValueError('Shot continuity chưa đủ')
            plan=Plan(self.store,self.pid)
            from .cp07_master_reference_plan import decision
            d=decision(self.store,self.pid,plan,self.store.scene(self.pid,sh['scene_id'])) if self.professional else None
            targeted=bool(self.autonomous and getattr(self.production_runtime,'studio_intelligence',False) and d is not None)
            refs=verify_shot_gate(self.store,self.pid,plan,sh,self.professional,targeted=targeted)
            if self.prop_master_enabled:
                from .cp07_ufs_prop_master import ensure_for_shot,append_refs
                prop_refs=ensure_for_shot(self,ctx,planned[0],refs)
                if prop_refs is None:return
                refs=append_refs(refs,[a for _,a in prop_refs])
            from .hf16_rules import digest
            self.shot_gate={'shot_id':sh['id'],'input_sha256':ctx['input_sha256'],'direction_sha256':digest(planned[0]),'refs':[{ 'asset_id':a['asset_id'],'sha256':a['sha256']} for a in refs], 'state':'SHOT_TECHNICAL_GATE_NOT_SCENE_APPROVAL','professional':self.professional,'assets':gate_assets(self.store,self.pid,plan,sh,self.professional,targeted=targeted)}
            if d is not None:self.shot_gate['master_reference_plan_sha256']=digest(d)
            if targeted:self.shot_gate['reference_scope']='AI_IMAGE_TARGETS_V1'
            if self.prop_master_enabled:self.shot_gate['prop_refs']=[{'slot_id':sid,'asset_id':a['asset_id'],'sha256':a['sha256']} for sid,a in prop_refs]
        prompt=dialogue_r7.prompt_for(sh)
        if planned:prompt+='\n\nHF16 detailed plan takes precedence over generic motion descriptions while preserving approved story and dialogue:\n'+planned[1]
        from .hf16_fix01l import voice_targets
        voices=voice_targets(self.store,self.pid,sh) if dialogue_r7.locked(sh) else {}
        if voices:prompt+='\n\nLOCKED VOICE DESIGN TARGETS (artistic guidance, not a guarantee of exact Hz; preserve identity and natural emotion): '+json.dumps(voices,ensure_ascii=False)
        if prop_refs:
            from .cp07_ufs_prop_master import prompt_binding
            prompt+=prompt_binding(prop_refs)
        prompt+='\n\nSTRICT REFERENCE BINDING: '+', '.join(a['asset_id'] for a in refs)
        if sh['status']=='QC_FAIL' and sh['qc_note'].startswith('R8 kỹ thuật tự động'):
            prompt+='\nTECHNICAL RETRY: Match the full locked dialogue once, with clear foreground speech and natural pace. No missing words, no extra speech; preserve the reference images, intended action and requested clip duration.'
        from .film_skill_recipe import media_prompt_for_project
        prompt=media_prompt_for_project(self.store,self.pid,prompt,'SHOT_VIDEO',target=sh['id'])
        self.submit(sh['id'],'video',prompt,refs,self.store.project(self.pid)['aspect'],sh['duration_sec'])
    def _qc(self,sh,refresh=False):
        if file_sha256(sh['media_path'])!=sh['media_hash']:raise ValueError('Video gốc bị thay đổi')
        self.activity('AUDIO_QC',sh['id'])
        meta=probe_media(sh['media_path']);flags=[]
        if abs(meta['duration_seconds']-sh['duration_sec'])>max(.65,sh['duration_sec']*.12):flags.append('DURATION_MISMATCH')
        if not dialogue_r7.strict(sh):raise ValueError('Shot chưa có Dialogue Lock V7; không tự duyệt')
        r=dialogue_r7.report_for(self.store,self.pid,sh)
        from .hf16_fix01j import settings,review_shot,select_models
        cfg=settings(self.home,self.pid)
        try:
            if r is None or (cfg['enabled'] and (not r.get('fix01j_asr') or r.get('asr_model_paths')!=(list(select_models(sh,self.model,cfg)) if meta['has_audio'] else []))):
                r=self.local_retry(sh['id'],lambda:self.analyze(sh));dialogue_r7.record(self.store,self.pid,sh['id'],r)
        except Exception as ex:
            if not (cfg['enabled'] and cfg['unattended'] and self.mode=='film') or self.stop.is_set() or file_sha256(sh['media_path'])!=sh['media_hash']:raise
            # Preserve prior evidence if still bound to source; otherwise record unavailable, not observed silence.
            r=dialogue_r7.report_for(self.store,self.pid,sh)
            if r is None:
                r=dialogue_r7.compare(dialogue_r7.locked(sh),[],meta['duration_seconds']);r.update(asr_uncertain=True,media_hash=sh['media_hash'],prompt_hash=dialogue_r7.sha256(sh['prompt'].encode()),method='ASR unavailable; no observation',speech_span_seconds=None,speech_percent_estimate=None)
            r['local_asr_error']=clean_progress_detail(ex)[:350]
            r['flags']=list(dict.fromkeys(r.get('flags',[])+['ASR_UNAVAILABLE']))
            dialogue_r7.record(self.store,self.pid,sh['id'],r)
        if not cfg['enabled'] and r.get('asr_uncertain') and sh['id'] not in self.qc_rechecks:
            self.qc_rechecks.add(sh['id']);r=self.local_retry(sh['id'],lambda:self.analyze(sh));dialogue_r7.record(self.store,self.pid,sh['id'],r)
        flags+=r['flags']
        if not dialogue_r7.locked(sh) and not meta['has_audio']:flags=[x for x in flags if x!='NO_AUDIO']
        from .cinema_policy import qc_decision
        decision=qc_decision(r,flags)
        if cfg['enabled'] and cfg['auto_muse_qc'] and self.mode=='film':
            if not self.allow_refs and not cfg['unattended']:raise ValueError('Cần xác nhận quyền gửi media Muse')
            if self.stop.is_set():raise ValueError('Safe stop before Muse QC')
            from .hf15_auto import MuseTransport
            from .hf16_fix01k_p1 import review,VERSION,unavailable_review
            from .providers import ProviderError
            prior=r.get('fix01k_p1',{})
            if refresh or prior.get('version')!=VERSION or prior.get('mode')!=cfg['qc_mode'] or prior.get('thresholds')!={k:cfg[k] for k in ('vi','en')}:
                transport=MuseTransport(self.client,scope=self.pid+'/FIX01K_P1_QC',stop=self.stop)
                try:
                    if not self.allow_refs:raise ProviderError('Không có quyền gửi media; chỉ dùng QC local')
                    if refresh or (hasattr(self.client,'fork') and (self.shot_ids is not None or self.smart)):
                        from .hf16_fix01l import scoped_review
                        r=scoped_review(self.store,self.pid,sh,r,cfg,transport,lambda x:self.activity('MUSE_DUAL_QC',sh['id'],detail=x))
                    else:r=review(self.store,self.pid,sh,r,cfg,transport,lambda x:self.activity('MUSE_DUAL_QC',sh['id'],detail=x))
                except ProviderError as ex:
                    if not cfg['unattended'] or self.stop.is_set():raise
                    if refresh and prior.get('decision') in ('PASS','PASS_WITH_NOTE'):
                        r=dict(r,scoped_qc_note='Muse QC chưa hoàn tất: '+clean_progress_detail(ex));pr=dict(prior,decision='PASS_WITH_NOTE',issues=list(prior.get('issues',[]))+[r['scoped_qc_note']]);r['fix01k_p1']=pr
                    else:r=unavailable_review(self.store,self.pid,sh,r,cfg,'Muse QC unavailable: '+clean_progress_detail(ex))
                except (ValueError,KeyError,TypeError) as ex:
                    # Discard invalid reports, but do not mask technical/context validation errors.
                    eligible_error=isinstance(ex,json.JSONDecodeError) or str(ex).startswith(('Muse FAILED ','Muse UNKNOWN ','Job chưa xác định kết quả','Muse report identity mismatch','Muse observations missing','Invalid observation','Missing QC status','Invalid audio status','AI response size invalid','Duplicate JSON key','Expected JSON object','Nonfinite JSON','Cần cập nhật và khởi động lại Muse2API'))
                    if not eligible_error or not cfg['unattended'] or self.stop.is_set():raise
                    if refresh and prior.get('decision') in ('PASS','PASS_WITH_NOTE'):
                        r=dict(r,scoped_qc_note='Muse QC mới chưa hợp lệ: '+clean_progress_detail(ex));r['fix01k_p1']=dict(prior,decision='PASS_WITH_NOTE',issues=list(prior.get('issues',[]))+[r['scoped_qc_note']])
                    else:r=unavailable_review(self.store,self.pid,sh,r,cfg,'Muse report rejected/unavailable: '+clean_progress_detail(ex))
                dialogue_r7.record(self.store,self.pid,sh['id'],r)
            if self.stop.is_set():raise ValueError('Safe stop after Muse QC')
            pr=r['fix01k_p1'];result=pr['decision'];
            if result=='PASS_WITH_NOTE' and not cfg['unattended']:raise ValueError('P1 QC cần xem lại; chế độ tự tiếp tục đang tắt')
            self.state['last_qc']={'shot_id':sh['id'],'media_hash':sh['media_hash'],'decision':result,'flags':flags}
            self.activity('QC_'+result,sh['id'],detail=' | '.join(pr['issues']))
            note=result+' · đủ điều kiện dựng; '+('chưa xác minh toàn bộ · '+ ' | '.join(pr['issues']) if result=='PASS_WITH_NOTE' else 'Muse QC theo bằng chứng hiện có')
            current=self.store.shot(self.pid,sh['id'])
            if current['status']!='QC_PASS' or current.get('qc_note')!=note:self.store.mark_shot_qc(self.pid,sh['id'],True,note)
            return
        if cfg['enabled'] and cfg['unattended'] and self.mode=='film' and not cfg['auto_muse_qc']:
            from .hf16_fix01k_p1 import unavailable_review
            r=unavailable_review(self.store,self.pid,sh,r,cfg,'Muse QC disabled; local evidence only')
            dialogue_r7.record(self.store,self.pid,sh['id'],r)
            self.state['last_qc']={'shot_id':sh['id'],'media_hash':sh['media_hash'],'decision':'PASS_WITH_NOTE','flags':flags}
            self.store.mark_shot_qc(self.pid,sh['id'],True,'PASS_WITH_NOTE · local evidence only; chưa xác minh Muse')
            return
        if cfg['enabled']:
            # Technical problems are not waived by an AI opinion. Recheck uncertain
            # or mismatched speech with actual Muse media, including pre-QC media.
            hard=set(flags)-{'TRANSCRIPT_DIFF','SHORT_SPEECH_ESTIMATE','LANGUAGE_UNCERTAIN_OR_WRONG'}
            if hard:raise ValueError('FIX01J technical review: '+', '.join(sorted(hard)))
            if cfg['auto_muse_qc']:
                if not self.allow_refs:raise ValueError('Cần xác nhận quyền gửi video Muse trong Cài đặt')
                if self.stop.is_set():raise ValueError('Safe stop before Muse QC')
                rev=r.get('fix01j_review',{})
                if rev.get('status')!='PASS' or rev.get('thresholds')!={k:cfg[k] for k in ('vi','en')}:
                    from .hf15_auto import MuseTransport
                    self.activity('MUSE_CINEMA_QC',sh['id'])
                    transport=MuseTransport(self.client,scope=self.pid+'/FIX01K_CONTEXT_QC',stop=self.stop)
                    r=review_shot(self.store,self.pid,sh,r,cfg,transport,lambda x:self.activity('MUSE_CINEMA_QC',sh['id'],detail=x))
                    dialogue_r7.record(self.store,self.pid,sh['id'],r)
                decision='TECHNICAL_PASS'
            elif decision!='TECHNICAL_PASS':decision='REVIEW'
        self.state['last_qc']={'shot_id':sh['id'],'media_hash':sh['media_hash'],'decision':decision,'flags':flags,'similarity':r.get('text_similarity'),'speech_seconds':r.get('speech_span_seconds')}
        self.activity('QC_'+decision,sh['id'],detail=', '.join(flags))
        if decision=='REVIEW':
            raise ValueError('QC cần nghe/xem lại; giữ video nguồn, không tạo lại tự động: '+(', '.join(flags) or 'ASR_UNCERTAIN'))
        self.store.mark_shot_qc(self.pid,sh['id'],decision=='TECHNICAL_PASS',('FIX01J Muse review + kỹ thuật; chưa nghiệm thu toàn phim. ' if cfg['enabled'] and cfg['auto_muse_qc'] else 'R8 kỹ thuật tự động; chưa duyệt nghệ thuật. ')+(', '.join(flags) if flags else 'ASR + duration đạt'))
    def render_scene(self,sc,shots):
        from .hf16_shot_scope import verify_video_evidence
        for sh in shots:verify_video_evidence(self.store,self.pid,sh)
        from .workspace_paths import media_directory
        dest=media_directory(self.home,self.pid,'scenes')/(sc['id']+'_R8_'+uuid.uuid4().hex[:12]+'.mp4')
        self.activity('RENDER_SCENE',sc['id']);self.local_retry(sc['id'],lambda:postproduction.standard_scene(shots,dest,self.store.project(self.pid)['aspect'],self.progress('RENDER_SCENE',sc['id']),live_progress=True))
        self.store.set_scene_video(self.pid,sc['id'],dest)
        self.store.approve(self.pid,sc['id'],'C','R8 dựng kỹ thuật thành công; chưa duyệt nghệ thuật, người dùng duyệt bản phim cuối')
    def valid_scene(self,sc,shots):
        if not self.store.gates(sc)['C'] or not Path(sc['scene_video']).is_file():return False
        try:
            m=read_json(sc['scene_video']+'.timing.json')
            from .hf16_shot_scope import verify_video_evidence
            for sh in shots:verify_video_evidence(self.store,self.pid,sh)
            return m.get('mode')=='standard' and m.get('output_sha256')==file_sha256(sc['scene_video']) and [(x['id'],x['sha256']) for x in m['clips']]==[(x['id'],x['media_hash']) for x in shots] and all(file_sha256(x['media_path'])==x['media_hash'] for x in shots)
        except (OSError,KeyError,TypeError,ValueError,RuntimeError):return False
    def _subtitles(self,ep,scenes,dest,settings,timing_ok=True,existing=None):
        subs={};warnings=[]
        if not any(dialogue_r7.locked(sh) for sc in scenes for sh in self.store.shots(self.pid,sc['id'])):return subs,warnings
        for lang in ('vi','en'):
            if lang.upper() not in settings:continue
            old=(existing or {}).get(lang,{})
            if valid_derivative(old):subs[lang]=old;continue
            if not timing_ok:warnings.append('Phụ đề '+lang+': thời lượng dựng tập lệch; cần đồng bộ lại');continue
            try:
                self.activity('SUBTITLES',ep,detail=lang)
                # Existing manually reviewed clips may not yet have ASR; analyze once without changing their prior QC status.
                for sc in scenes:
                    for sh in self.store.shots(self.pid,sc['id']):
                        if dialogue_r7.locked(sh) and dialogue_r7.report_for(self.store,self.pid,sh) is None:
                            rr=self.local_retry(sh['id'],lambda:self.analyze(sh));dialogue_r7.record(self.store,self.pid,sh['id'],rr)
                sub=postproduction.episode_subtitles(self.store,self.pid,ep,Path(dest).with_suffix('.'+lang+'_'+uuid.uuid4().hex[:8]+'.srt'),lang)
                subs[lang]={'path':str(sub),'sha256':file_sha256(sub)}
            except Exception as ex:warnings.append('Phụ đề '+lang+': '+clean_progress_detail(ex)[:200])
        return subs,warnings
    def render_episode(self,ep,scenes):
        from .workspace_paths import episode_output_folder
        p=self.store.project(self.pid);root=episode_output_folder(self.home,self.pid);root.mkdir(parents=True,exist_ok=True)
        dest=root/(ep+'_R8_'+uuid.uuid4().hex[:12]+'.mp4');sig=episode_signature(self.store,self.pid,ep)
        self.activity('RENDER_EPISODE',ep)
        durations=[];self.local_retry(ep,lambda:concat_scenes([s['scene_video'] for s in scenes],dest,p['aspect'],progress=self.progress('RENDER_EPISODE',ep),clip_durations=durations))
        timing_ok=len(durations)==len(scenes) and all(abs(d-probe_media(s['scene_video'])['duration_seconds'])<=.08 for d,s in zip(durations,scenes))
        r={'editing_tracks':{},'episode':ep,'path':str(dest),'sha256':file_sha256(dest),'signature':sig,'aspect':p['aspect'],'subtitles_setting':p['subtitles'],'subtitles':{},'warnings':[],'timing_ok':timing_ok,'approved':False,'created_at':time.time()}
        prior=film_record(self.home,self.pid,ep)
        if prior:atomic_json(outputs(self.home,self.pid)/(ep+'_archive_'+uuid.uuid4().hex[:8]+'.json'),prior)
        # Commit core film before exporting derivatives: recover safely after interruption.
        r['warnings']=['Cần xuất bộ thành phẩm'];atomic_json(outputs(self.home,self.pid)/(ep+'.json'),r)
        self.repair_exports(ep,scenes,r);self.subtitle_retries.add(ep)
    def repair_exports(self,ep,scenes,r):
        dest=r['path'];old_subs=r.get('subtitles',{});old_burn=r.get('burned_subtitles',{});subs,warnings=self._subtitles(ep,scenes,dest,r['subtitles_setting'],r.get('timing_ok',True),old_subs);r['subtitles']=subs
        self.activity('EXPORT_TRACKS',ep)
        try:
            if not all(valid_derivative(r.get('editing_tracks',{}).get(k,{})) for k in ('video','audio')):r['editing_tracks']=export_editing_tracks(dest,self.progress('EXPORT_TRACKS',ep))
        except Exception as ex:warnings.append('Bộ chỉnh sửa: '+clean_progress_detail(ex))
        burn=control.output_options(self.store,self.pid)['burn']
        if burn!=r.get('burn_setting',False):r['approved']=False
        r['burn_setting']=burn;r['burned_subtitles']={}
        if burn:
            for lang,v in subs.items():
                if valid_derivative(old_burn.get(lang,{})) and old_burn[lang].get('subtitle_sha256')==v['sha256']:
                    r['burned_subtitles'][lang]=old_burn[lang];continue
                try:
                    self.activity('BURN_SUBTITLES',ep,detail=lang)
                    out=burn_subtitles(dest,v['path'],lang)
                    r['burned_subtitles'][lang]={'path':str(out),'sha256':file_sha256(out),'subtitle_sha256':v['sha256']}
                except Exception as ex:warnings.append('Phụ đề gắn '+lang+': '+clean_progress_detail(ex))
        r['warnings']=warnings
        r['output_metadata']={k:v for k,v in probe_media(dest).items() if k!='path'}
        # A user-readable, path-safe release manifest beside the film. Artistic QC is not claimed.
        files=[{'file':Path(dest).name,'sha256':r['sha256'],'kind':'film'}]
        for group in ('subtitles','editing_tracks','burned_subtitles'):
            for k,v in r[group].items():
                files.append({'file':Path(v['path']).relative_to(Path(dest).parent).as_posix(),'sha256':v['sha256'],'kind':group+':'+k})
        project=self.store.project(self.pid);shots=[sh for sc in scenes for sh in self.store.shots(self.pid,sc['id'])];planned=sum(sh['duration_sec'] for sh in shots)
        from .hf12_director import planning_contract
        if planning_contract(self.store,self.pid) and abs(r['output_metadata']['duration_seconds']-project['target_sec'])>.12:
            warnings.append('HF12: đây là bản ghép nguồn, chưa đạt thời lượng đích. Dùng Cinema Editor để dựng bản nháp đã cắt.')
            r['approved']=False
        manifest={'project_id':self.pid,'episode':ep,'target_seconds_per_episode':project['target_sec'],'planned_shot_seconds':planned,'actual_film_seconds':r['output_metadata']['duration_seconds'],'shot_count':len(shots),'technical_qc_pass_count':sum(sh['status']=='QC_PASS' for sh in shots),'language':project['language'],'subtitles_setting':r['subtitles_setting'],'media':r['output_metadata'],'files':files,'warnings':warnings,'artistic_review':'HUMAN_REVIEW_REQUIRED','note':'Duration target comparison is informational; no claim of semantic, visual or voice identity QC.'}
        report=Path(dest).with_name(Path(dest).stem+'_PRODUCTION_REPORT.json');atomic_json(report,manifest);r['production_report']={'path':str(report),'sha256':file_sha256(report)}
        atomic_json(outputs(self.home,self.pid)/(ep+'.json'),r)
    def step(self):
        if self.serial_owner is None:return self._step()
        from .cp07_ufs_serial import record_delivery,next_episode,completed_prefix
        self.state['ufs_serial']={'active_episode':self.serial_ep,'completed':self.serial_completed,'episodes':self.serial_ids}
        if self.serial_ep is None:return 'COMPLETE',[]
        state,errors=self._step()
        if state!='COMPLETE' or self.shot_ids is not None or self.check_stop():return state,errors
        ep=self.serial_ep;result=self.state.get('fix01j_drafts',{}).get(ep)
        if not result:return 'BLOCKED',['UFS_SERIAL_DELIVERY_REQUIRED']
        try:self.serial_completed[ep]=record_delivery(self.store,self.home,self.pid,ep,self.serial_owner,result)
        except (OSError,ValueError,KeyError,TypeError) as ex:
            return 'REVIEW',['UFS · '+ep+' chưa đủ bộ đầu ra; giữ MP4, chưa chuyển tập: '+clean_progress_detail(ex)[:240]]
        self.serial_completed=completed_prefix(self.store,self.home,self.pid,self.serial_owner,self.serial_ids)
        self.serial_ep=next_episode(self.serial_ids,self.serial_completed)
        self.state['ufs_serial']={'active_episode':self.serial_ep,'completed':self.serial_completed,'episodes':self.serial_ids}
        self.say('UFS · Hoàn tất bản dựng tập '+ep+'; giữ nguyên thành phẩm và NOTE.')
        return ('COMPLETE' if self.ep or self.serial_ep is None else 'WORK'),errors

    def _step(self):
        self.resource_wait=False;self.recovery_waiting=False
        self.refresh_pool()
        p,scenes,shots,slots=self.scope()
        if not scenes or not shots or not slots:return 'BLOCKED',['Chưa có gói kịch bản native đã áp dụng']
        if any(not dialogue_r7.strict(sh) for sh in shots):return 'BLOCKED',['Cần kịch bản V7 có Dialogue Lock']
        authored=bool(self.professional and getattr(self.production_runtime,'studio_intelligence',False) and self.mode in ('master','film'))
        # Establish logical sheet IDs before planning. Keep legacy sync order.
        if authored and (self.mode=='master' or self.autonomous) and pro_master.ensure(self.store,self.pid,slots):return 'WORK',[]
        if authored:
            from .cp07_master_reference_plan import acquire,scope_sheets
            states=self.state.setdefault('master_reference_plans',{})
            for sc in scenes:
                if sc['id'] in states:continue
                if self.check_stop():return 'WAIT',[]
                try:
                    self.activity('MASTER_REFERENCE_PLAN',sc['id'])
                    states[sc['id']]={'state':acquire(self.store,self.pid,p,sc,self.production_runtime)}
                except Exception as ex:
                    states[sc['id']]={'state':'CONSERVATIVE_REQUIRED','reason':clean_progress_detail(ex)[:240]}
                return 'WORK',[]
            raw_sheets=[s for s in slots if pro_master.is_sheet(s)]
            required_ids={s['slot_id'] for s in scope_sheets(self.store,self.pid,p,scenes,raw_sheets)}
            slots=[s for s in slots if not pro_master.is_sheet(s) or s['slot_id'] in required_ids]
        original_slots=slots[:];direction_errors=[];eligible={s['id'] for s in shots}
        dispatch=None
        if self.strict_scene_pool and self.mode=='film':
            from .cp07_scene_pool import dispatch_view,ordered_scenes,ordered_slots
            dispatch=dispatch_view(scenes,shots,slots,(j for group in p.jobs.values() for j in group))
            self.state['scene_dispatch']={k:v for k,v in dispatch.items() if k!='slot_scene'}
            # Only scheduling order changes; scope/continuity/render order stays original.
        direction_deferred=False;direction_wait=False;direction_waits=[]
        if self.smart:
            from .hf16_shot_scope import shot_slots
            from .hf16_direction import context_for
            # One uncached direction attempt per scheduler pass, including
            # an explicit pre-send wait. Allow
            # existing verified directions, reconciliation and media work to
            # progress between new calls, rather than planning a whole series
            # synchronously before the first media submission.
            direction_shots=shots
            if dispatch is not None:
                direction_shots=self.direction_turns.begin(shots,dispatch)
            for sh in direction_shots:
                t=sh['id']
                if self.check_stop():return 'WAIT',[]
                # Already sent media is reconciled without any new direction submission.
                if self.pending(t) or sh['media_path']:continue
                try:
                    ctx=context_for(self.store,self.pid,sh);key=ctx['input_sha256']
                    if key in self.direction_errors:raise ValueError(self.direction_errors[key])
                    new_direction=key not in self.direction_cache
                    if dispatch is not None:
                        reason=self.direction_turns.turn(sh['scene_id'],not new_direction,time.monotonic())
                        if reason:
                            eligible.discard(t)
                            direction_waits.append({'shot_id':t,'scene_id':sh['scene_id'],'reason':reason})
                            if reason=='DIRECTION_PASS_LIMIT':direction_deferred=True
                            else:direction_wait=True
                            continue
                    try:self.direction(sh)
                    except autonomous_engine.Deferred:
                        if dispatch is not None:
                            if new_direction:self.direction_turns.defer(sh['scene_id'],time.monotonic())
                            direction_wait=True
                            direction_waits.append({'shot_id':t,'scene_id':sh['scene_id'],'reason':'DIRECTION_PRE_SEND_WAIT'})
                        raise
                    except Exception as ex:
                        self.direction_errors[key]=clean_progress_detail(ex)[:400]
                        raise
                except Exception as ex:
                    eligible.discard(t);direction_errors.append(t+' · '+clean_progress_detail(ex)[:400])
            # Only image dependencies of eligible Shots. Shared storyboard and masters remain allowed.
            needed={x['slot_id'] for sh in shots if sh['id'] in eligible for x in shot_slots(p,sh)}
            image_needed={x['slot_id'] for sh in shots if sh['id'] in eligible and not sh['media_path'] and not self.pending(sh['id']) for x in shot_slots(p,sh)}
            slots=[s for s in slots if s['slot_id'] in needed and (s['owner_type']!='keyframe' or s['owner_id'] in eligible)]
            self.state['direction_ready']=sorted(eligible.intersection(self.direction_contexts))
            self.state['direction_errors']=direction_errors
            if dispatch is not None:self.state['direction_waits']=direction_waits
            self.state['scope_total']=len(shots)
            self.state['scope_qc']=sum(sh['status']=='QC_PASS' for sh in shots)
            if not eligible:
                extra_targets={s['slot_id'] for s in p.slots if s['owner_type']=='prop'} if self.prop_master_enabled else set()
                moved,waiting,errors=self.collect({s['id'] for s in shots}|{s['slot_id'] for s in original_slots}|extra_targets)
                # PASS_LIMIT means another uncached direction was runnable at
                # observation time. Advance one bounded turn without sleeping;
                # actual pre-send waits alone still use the normal wait path.
                if moved or direction_deferred:return 'WORK',[]
                return ('WAIT' if waiting or direction_wait else 'BLOCKED'),direction_errors+errors

        # Restore prior approved Masters, with actual backup, on worker connection.
        if asset_reuse.sync(self.store,self.pid):return 'WORK',[]
        if not authored and self.professional and self.mode=='master' and pro_master.ensure(self.store,self.pid,slots):return 'WORK',[]
        sheets=pro_master.scoped_sheets(self.store,self.pid,slots) if self.professional else []
        if authored:sheets=scope_sheets(self.store,self.pid,p,scenes,sheets)
        if self.professional and self.mode=='film' and any(sh['status']!='QC_PASS' for sh in shots):
            owners={(s['owner_type'],s['owner_id']) for s in slots if asset_reuse.is_master(s)}
            present={(s['owner_type'],s['owner_id'],s['role']) for s in pro_master.scoped_sheets(self.store,self.pid,slots)}
            missing_sheets={(t,o) for t,o in owners if any((t,o,r) not in present for r in pro_master.ROLES[t])}
        else:missing_sheets=set()
        if sheets:slots=list({s['slot_id']:s for s in slots+sheets}.values())
        master_slots=[s for s in slots if asset_reuse.is_master(s)]
        # Shared group may have been produced in an earlier request outside this episode.
        allmasters=[s for s in p.slots if asset_reuse.is_master(s) and any(s['owner_type']==x['owner_type'] and s['owner_id']==x['owner_id'] for x in master_slots)]
        targets={s['slot_id'] for s in (allmasters+sheets if self.mode=='master' else slots+allmasters)}|{s['owner_id'] for s in allmasters}
        if self.mode=='film':targets|={s['id'] for s in shots}|{s['slot_id'] for s in original_slots}
        if self.prop_master_enabled:targets.update(s['slot_id'] for s in p.slots if s['owner_type']=='prop')
        moved,waiting,errors=self.collect(targets)
        waiting=waiting or direction_wait
        if moved:return 'WORK',[]
        if self.production_runtime is not None:
            from .hf16_legacy_recovery import refusal_recorded
            self.state['provider_refusals']=[{'target':j['shot_id'],'job_id':j['id'],'provider_jobid':j['provider_jobid'],
                'status':'REFUSAL_RECORDED','action':'NO_RESEND','kind':j['kind']} for j in self.store.jobs(self.pid)
                if j['shot_id'] in (targets|{s['slot_id'] for s in pro_master.scoped_sheets(self.store,self.pid,slots)}) and refusal_recorded(j)]
        errors+=direction_errors
        # A: import validation and structural check, never claim human approval.
        affected={sc['id']:sc for sc in scenes}
        for s in allmasters:
            for sc in p.affected(s):affected[sc['id']]=sc
        for sc in affected.values():
            if not self.store.gates(sc)['A']:
                if not sc['script'].strip() or not self.store.shots(self.pid,sc['id']):errors.append('Kịch bản cảnh chưa hoàn chỉnh: '+sc['title']);continue
                self.store.approve(self.pid,sc['id'],'A','R8 kiểm tra cấu trúc gói; chưa duyệt nghệ thuật');return 'WORK',[]
        # Run one action per pass; errors of one target do not block other independent targets.
        missing_master=[];need_review=[]
        groups={}
        for s in allmasters:groups.setdefault((s['owner_type'],s['owner_id']),[]).append(s)
        for (typ,oid),group in groups.items():
            o=p.owners[oid];slot=group[0];name=o['name']
            if o['status']=='APPROVED':
                try:
                    for x in group:native.resolve(self.store,self.pid,x['slot_id'])
                except Exception as ex:
                    missing_master.append(name+' — '+str(ex)[:120]);errors.append(missing_master[-1])
                continue
            missing_master.append(name)
            if self.pending(oid) or any(self.pending(x['slot_id']) for x in group):
                if not waiting:errors.append(name+' — còn job chưa giải quyết')
                continue
            cand=[a for x in group for a in self.candidates(x) if Path(a['local_path']).is_file()]
            if not cand:cand=[a for a in self.store.assets(self.pid,typ,oid) if a['role'] in ('master','muse_download','selected_master') and Path(a['local_path']).is_file()]
            regen=self.regen_owner==oid or (self.batch_regen and oid in self.regen_targets)
            if (cand or (o['master_path'] and Path(o['master_path']).is_file())) and not regen:
                if not self.ufs_auto:need_review.append(name);continue
                native_cand=self.candidates(slot)
                if not native_cand:need_review.append(name);continue
                verdict=self.review_ufs_master(slot,native_cand)
                if verdict=='USE':return 'WORK',[]
                if verdict=='WAITING':waiting=True;continue
                if verdict!='REPAIR':errors.append(name+' — Master QC chưa xác nhận');continue
            if (self.mode!='master' and not self.ufs_auto) or ((self.batch_regen or self.regen_owner) and not regen):continue
            if slot['slot_id'] in self.local_errors:errors.append(self.local_errors[slot['slot_id']]);continue
            ok,why=self.can_submit(slot['slot_id'])
            if not ok:errors.append(name+' — '+why);continue
            try:
                self._image(slot)
                if regen:self.regen_done(oid,name)
                return 'WORK',[]
            except autonomous_engine.Deferred as ex:errors.append(name+' — '+str(ex));continue
            except Exception as ex:self.local_errors[slot['slot_id']]=name+' — '+str(ex)[:200];errors.append(self.local_errors[slot['slot_id']])
        if self.professional:
            for s in sheets:
                sid=s['slot_id'];name=p.owners[s['owner_id']]['name']+' / '+pro_master.LABELS[s['role']]
                if s['selected_asset_id']:
                    try:native.resolve(self.store,self.pid,sid)
                    except Exception as ex:missing_master.append(name);errors.append(name+' — '+str(ex)[:120])
                    continue
                missing_master.append(name)
                # Film recovery may prepare a missing non-refused supplemental
                # candidate; it never approves the result or resends a refusal.
                if self.mode!='master' and not (authored and self.autonomous and p.owners[s['owner_id']]['status']=='APPROVED'):continue
                if self.pending(sid):
                    if not waiting:errors.append(name+' — còn job chưa giải quyết')
                    continue
                requested=self.regen_owner==sid or (self.batch_regen and sid in self.regen_targets)
                candidates=self.candidates(s)
                if candidates and not requested:
                    if not self.ufs_auto:need_review.append(name);continue
                    if p.owners[s['owner_id']]['status']!='APPROVED':continue
                    verdict=self.review_ufs_master(s,candidates)
                    if verdict=='USE':return 'WORK',[]
                    if verdict=='WAITING':waiting=True;continue
                    if verdict!='REPAIR':errors.append(name+' — Master QC chưa xác nhận');continue
                if p.owners[s['owner_id']]['status']!='APPROVED':
                    if not self.auto_draft:continue
                    try:pro_master.draft_anchor(self.store,self.pid,s)
                    except (ValueError,RuntimeError,OSError,KeyError):continue
                    if self.pending(s['owner_id']):continue
                    parent=json.loads(s['spec'])['depends_on_asset_keys'][0]
                    if self.pending(parent):continue
                if self.batch_regen and not requested:continue
                if not self.batch_regen and self.regen_owner and self.regen_owner not in (s['owner_id'],sid):continue
                if sid in self.local_errors:errors.append(self.local_errors[sid]);continue
                ok,why=self.can_submit(sid)
                if not ok:errors.append(name+' — '+why);continue
                try:
                    self._image(s)
                    if requested:self.regen_done(sid,name)
                    return 'WORK',[]
                except autonomous_engine.Deferred as ex:errors.append(name+' — '+str(ex));continue
                except Exception as ex:self.local_errors[sid]=name+' — '+str(ex)[:200];errors.append(self.local_errors[sid])
        if self.mode=='master':
            if waiting or any('chờ suất Muse' in e for e in errors):return 'WAIT',errors
            if errors:return 'BLOCKED',errors+need_review
            return 'COMPLETE',(['Chờ bạn duyệt: '+', '.join(need_review)] if need_review else [])
        if missing_master:errors.append('Cần Master đã duyệt: '+', '.join(missing_master))
        blocked_owners=set(missing_sheets)
        if self.professional:
            for sheet in sheets:
                try:native.resolve(self.store,self.pid,sheet['slot_id'])
                except Exception:blocked_owners.add((sheet['owner_type'],sheet['owner_id']))
        def scene_blocked(sc):
            _,_,ss=p.scope(sc['episode_id'],sc['id'])
            if not self.store.gates(sc)['A']:return True
            if authored:
                from .cp07_master_reference_plan import required_sheets
                owners={(s['owner_type'],s['owner_id']) for s in ss if asset_reuse.is_master(s)}
                if owners & missing_sheets:return True
                try:
                    for s in ss:
                        if asset_reuse.is_master(s):native.resolve(self.store,self.pid,s['slot_id'])
                    for s in required_sheets(self.store,self.pid,p,sc,ss):native.resolve(self.store,self.pid,s['slot_id'])
                    return False
                except (ValueError,RuntimeError,OSError,KeyError):return True
            return any((s['owner_type'],s['owner_id']) in blocked_owners for s in ss if asset_reuse.is_master(s))
        blocked_scenes={sc['id'] for sc in scenes if scene_blocked(sc)}
        if blocked_scenes:errors.append('Cần Master/bảng tham chiếu đã duyệt hoặc kịch bản hợp lệ cho: '+', '.join(sorted(blocked_scenes)))
        allowed_slots={s['slot_id'] for sc in scenes if sc['id'] not in blocked_scenes for s in p.scope(sc['episode_id'],sc['id'])[2]}
        independent_scenes=set()
        if authored and self.autonomous:
            from .cp07_master_reference_plan import decision,image_ready
            for sc in scenes:
                if sc['id'] not in blocked_scenes or not self.store.gates(sc)['A']:continue
                if decision(self.store,self.pid,p,sc) is None:continue
                independent_scenes.add(sc['id'])
                for slot in p.scope(sc['episode_id'],sc['id'])[2]:
                    if slot['owner_type'] in ('storyboard','keyframe') and not slot['selected_asset_id'] and image_ready(self.store,self.pid,p,sc,slot):
                        allowed_slots.add(slot['slot_id'])
        self.state['independent_scene_recovery']=sorted(independent_scenes)
        def process_images():
            for slot in (ordered_slots(slots,dispatch) if dispatch is not None else slots):
                sid=slot['slot_id']
                if sid not in allowed_slots or asset_reuse.is_master(slot) or pro_master.is_sheet(slot) or slot['selected_asset_id']:continue
                if self.smart and sid not in image_needed:continue
                if self.pending(sid):continue
                if sid in self.local_errors:errors.append(self.local_errors[sid]);continue
                candidates=self.candidates(slot)
                if candidates:
                    try:
                        from .cp07_ufs_frame_review import required,review_frame
                        if required(self.store,self.pid,slot):
                            for candidate in candidates:
                                verdict=review_frame(self,slot,candidate)
                                if verdict=='USE':native.select_candidate(self.store,self.pid,sid,candidate['asset_id']);return True
                                if verdict=='UNCERTAIN':raise ValueError('UFS_FRAME_REVIEW_REQUIRED · Giữ ảnh, chưa đủ bằng chứng')
                            # Every available candidate received a concrete REPAIR;
                            # existing per-slot limits and receipt rules govern retry.
                        else:native.select_candidate(self.store,self.pid,sid,candidates[0]['asset_id']);return True
                    except Exception as ex:self.local_errors[sid]=sid+' — '+str(ex)[:200];errors.append(self.local_errors[sid]);continue
                if any(not p.slot_by.get(x,{}).get('selected_asset_id') for x in json.loads(slot['spec']).get('depends_on_asset_keys',[])):continue
                ok,why=self.can_submit(sid)
                if not ok:errors.append(sid+' — '+why);continue
                try:self._image(slot);return True
                except autonomous_engine.Deferred as ex:errors.append(sid+' — '+str(ex));continue
                except Exception as ex:self.local_errors[sid]=sid+' — '+str(ex)[:200];errors.append(self.local_errors[sid])
            return False
        if dispatch is None and process_images():return 'WORK',[]
        for sc in (ordered_scenes(scenes,dispatch) if dispatch is not None else scenes):
            sid=sc['id'];ss=self.store.shots(self.pid,sid)
            if sid in blocked_scenes and sid not in independent_scenes and any(x['status']!='QC_PASS' for x in ss):continue
            if not self.store.gates(sc)['B']:
                if p.gate_b(sc)['code']=='gate_b' and self.shot_ids is None:
                    if sid in self.local_errors:errors.append(self.local_errors[sid]);continue
                    try:self.store.approve(self.pid,sid,'B','R8 kiểm tra ảnh/hash/reference kỹ thuật; chưa duyệt nghệ thuật');return 'WORK',[]
                    except Exception as ex:self.local_errors[sid]=sid+' — '+str(ex)[:200];errors.append(self.local_errors[sid]);continue
                if not self.smart:continue
            for index,sh in enumerate(ss):
                t=sh['id']
                if self.smart:
                    if t not in eligible:continue
                    from .hf16_shot_scope import continuity_ready,verify_shot_gate
                    from .hf16_direction import context_for
                    # Do not create media outside the requested scope or when prerequisites are missing.
                    if not sh['media_path']:
                        try:
                            ctx=context_for(self.store,self.pid,sh)
                            if not continuity_ready(self.store,self.pid,sh,ctx,self.local_errors,self.pending):
                                errors.append(t+' — chờ continuity/video QC Shot trước');continue
                            from .cp07_master_reference_plan import decision
                            targeted=bool(authored and self.autonomous and decision(self.store,self.pid,p,sc) is not None)
                            refs=verify_shot_gate(self.store,self.pid,p,sh,self.professional,targeted=targeted)
                        except Exception as ex:
                            errors.append(t+' — chờ Gate Shot: '+clean_progress_detail(ex)[:200]);continue
                elif any(prev['status']!='QC_PASS' or prev['id'] in self.local_errors or self.pending(prev['id']) for prev in ss[:index]):continue
                if self.pending(t):continue
                if t in self.local_errors:errors.append(self.local_errors[t]);continue
                try:
                    if sh['media_path'] and not Path(sh['media_path']).is_file():raise ValueError('Video gốc bị thiếu; không tạo lại tự động')
                    if self.smart and sh['media_path']:
                        from .hf16_shot_scope import verify_video_evidence
                        verify_video_evidence(self.store,self.pid,sh)
                    if sh['status']=='QC_PASS':
                        native.shot_assets(self.store,self.pid,sh)
                        if file_sha256(sh['media_path'])!=sh['media_hash']:raise ValueError('Video QC đã đổi hash')
                        # CP07: full-film unattended route, preserve explicit manual no-refresh.
                        from .hf16_fix01j import settings
                        cfg=settings(self.home,self.pid)
                        auto_post=((self.shot_ids is None or t in self.state.get('new_qc_ids',[])) and self.smart and cfg['enabled'] and cfg['auto_muse_qc'] and cfg['unattended'] and self.allow_refs)
                        if (t in self.refresh_ids or auto_post) and t not in self.refreshed_qc:
                            from .hf16_fix01j import settings
                            cfg=settings(self.home,self.pid)
                            self.refreshed_qc.add(t)
                            route=self.state.setdefault('scoped_post_route',{})
                            prior=(dialogue_r7.report_for(self.store,self.pid,sh) or {}).get('fix01k_p1',{})
                            route[t]={'shot_id':t,'prior_contract':prior.get('contract',''),'status':'REQUESTED','media_hash':sh['media_hash'],'prompt_hash':dialogue_r7.sha256(sh['prompt'].encode()),'contract':'FIX01L_SMART_POST_V1','policy':'SCRIPT_FIRST_FINAL_EDITOR_V1'}
                            if cfg['enabled'] and cfg['auto_muse_qc'] and cfg['unattended'] and self.allow_refs:
                                # CP03 completion is input to SMART POST, not proof it ran.
                                # Enter once per run; review owns receipt recovery and cache reuse.
                                self.activity('SMART_POST_ROUTE',t,detail='Kiểm tra QC lịch sử / hậu kỳ theo bằng chứng hiện có')
                                self._qc(sh,refresh=True)
                                result=dialogue_r7.report_for(self.store,self.pid,sh) or {}
                                qc=result.get('fix01k_p1',{})
                                route[t].update(status=('SMART_POST_EDL_READY' if qc.get('editor_report') else 'SMART_POST_NOTE') if qc.get('contract')=='FIX01L_SMART_POST_V1' and not result.get('scoped_qc_note') else 'QC_ONLY_OR_FALLBACK',result_contract=qc.get('contract',''),pitch_status=(qc.get('pitch') or {}).get('status','NOT_AVAILABLE'),editor_request_key=qc.get('editor_request_key',''),note=result.get('scoped_qc_note',''))
                                self.activity('SMART_POST_ROUTE',t,detail=route[t]['status'])
                                return 'WORK',[]
                            route[t].update(status='SKIPPED_SETTINGS_OR_PERMISSION',note='QC tự động hoặc quyền gửi media chưa bật; dùng bằng chứng đã lưu')
                            self.activity('SMART_POST_ROUTE',t,detail=route[t]['status'])
                        continue
                    if sh['media_path'] and sh['status']!='QC_FAIL':
                        self._qc(sh)
                        if self.store.shot(self.pid,t)['status']=='QC_PASS':self.state.setdefault('new_qc_ids',[]).append(t)
                        return 'WORK',[]
                    if sh['status']=='QC_FAIL' and sh['qc_note'].startswith('R8 kỹ thuật tự động'):
                        from .cinema_policy import qc_decision
                        previous=dialogue_r7.report_for(self.store,self.pid,sh)
                        if not previous or qc_decision(previous,previous.get('flags',[]))=='REVIEW':raise ValueError('QC cũ chưa chắc chắn; dùng Kiểm tra lại video hiện có, không tạo lại tự động')
                    if sh['status']=='QC_FAIL' and not sh['qc_note'].startswith('R8 kỹ thuật tự động'):
                        raise ValueError('Video bị người dùng đánh dấu lỗi; không thay bản gốc tự động')
                    ok,why=self.can_submit(t)
                    if not ok:errors.append(t+' — '+why);continue
                    self._video(sh);return 'WORK',[]
                except autonomous_engine.Deferred as ex:errors.append(t+' — '+str(ex));continue
                except Exception as ex:
                    from .hf16_cp07_recovery import transient_access
                    route=self.state.get('scoped_post_route',{}).get(t)
                    if route and route.get('status')=='REQUESTED' and transient_access(ex):
                        route.update(status='LOCAL_RETRY_REQUIRED',note='Local commit failed; retain media and receipts; resume only.')
                    self.local_errors[t]=t+' — '+str(ex)[:200];errors.append(self.local_errors[t])
            if self.shot_ids is None and self.store.gates(self.store.scene(self.pid,sid))['B'] and ss and all(x['status']=='QC_PASS' and x['id'] not in self.local_errors and not self.pending(x['id']) for x in ss) and not self.valid_scene(sc,ss):
                key='render:'+sid
                if key in self.local_errors:errors.append(self.local_errors[key]);continue
                try:self.render_scene(sc,ss);return 'WORK',[]
                except Exception as ex:self.local_errors[key]=sid+' — dựng cảnh: '+str(ex)[:200];errors.append(self.local_errors[key])
        # With scene scheduling, try ready video/QC first; if none can
        # progress, spend available capacity on missing scene-local images.
        if dispatch is not None and process_images():return 'WORK',[]
        if direction_deferred:return 'WORK',[]
        if self.shot_ids is not None:
            fresh=[self.store.shot(self.pid,x) for x in self.shot_ids]
            if not blocked_scenes and not waiting and all(x['status']=='QC_PASS' and x['id'] not in self.local_errors and not self.pending(x['id']) for x in fresh):
                from .hf16_fix01l_preview import preview
                groups={}
                for sh in fresh:groups.setdefault(self.store.scene(self.pid,sh['scene_id'])['episode_id'],[]).append(sh['id'])
                records={}
                for ep,ids in groups.items():
                    if self.check_stop():return 'WAIT',[]
                    self.activity('SHOT_PREVIEW_RENDER',ep)
                    try:
                        from .hf16_cp07 import review_shots
                        eligible_ids=[sid for sid in ids if self.allow_refs and (sid in self.refresh_ids or sid in self.state.get('new_qc_ids',[])) and self.state.get('scoped_post_route',{}).get(sid,{}).get('status')=='SMART_POST_EDL_READY']
                        reviews,individual=review_shots(self,ep,eligible_ids)
                        rec=individual.get(ids[0]) if len(ids)==1 else None
                        if rec is None:rec=preview(self.store,self.pid,ep,ids)
                        if reviews:rec=dict(rec,shot_editor_reviews=reviews)
                        self.state.setdefault('shot_editor_reviews',{}).update(reviews)
                        from .hf16_cp07 import voice_summary
                        self.state.setdefault('voice_evidence_by_episode',{})[ep]=voice_summary(self.store,self.pid,ids)
                    except Exception as ex:return 'BLOCKED',['QC complete; preview render/review failed: '+clean_progress_detail(ex)]
                    records[ep]={'path':rec['picture'],'sha256':rec['sha256'],'completion':'SHOT_PREVIEW_READY','warnings':rec['warnings'],'subtitles':rec['subtitles'],'editor_review':rec.get('editor_review',{}),'shot_editor_reviews':rec.get('shot_editor_reviews',{}),'burned_subtitles':rec.get('burned_subtitles',{})}
                self.state['shot_previews']=records
                return 'COMPLETE',[]
            if waiting or any('chờ suất Muse' in e for e in errors):return 'WAIT',errors
            if self.autonomous and not self.check_stop() and any('MUSE_REFUSED' in e or 'prior REFUSED' in e for e in direction_errors):
                from .hf16_cp07_recovery import ready_prefix
                from .hf16_fix01l_preview import preview
                from .hf16_cp07 import voice_summary
                groups={}
                for sh in fresh:groups.setdefault(self.store.scene(self.pid,sh['scene_id'])['episode_id'],[]).append(sh)
                partial={}
                for ep,group in groups.items():
                    ids=ready_prefix(group,self.local_errors,self.pending)
                    if not ids or len(ids)==len(group):continue
                    missing=[x['id'] for x in group if x['id'] not in ids]
                    try:
                        rec=preview(self.store,self.pid,ep,ids)
                        partial[ep]={'path':rec['picture'],'sha256':rec['sha256'],'selected_shots':ids,'missing_shots':missing,'completion':'PARTIAL_PREVIEW_NOT_FILM','warnings':list(rec['warnings'])+['Incomplete requested scope; refused/blocked shots excluded.'],'burned_subtitles':rec.get('burned_subtitles',{}),'subtitles':rec.get('subtitles',{})}
                        self.state.setdefault('voice_evidence_by_episode',{})[ep]=voice_summary(self.store,self.pid,ids)
                    except Exception as ex:errors.append(ep+' — partial preview: '+clean_progress_detail(ex)[:180])
                if partial:self.state['partial_previews']=partial
                self.state['refusal_recovery']={'status':'PROVIDER_REFUSAL_UNRESOLVED','policy':'No resend, no account rotation, no bypass. Independent work and verified prefix only.'}
            return 'BLOCKED',errors or ['Shot đã chọn chưa đủ điều kiện; không dựng phim thiếu cảnh']
        episodes=list(dict.fromkeys(s['episode_id'] for s in scenes));done=[]
        # Opt-in new range contract: do not publish an untrimmed standard assembly.
        # All sources must have passed QC. Standard scenes remain immutable intermediates.
        from .hf12_director import planning_contract
        pc=planning_contract(self.store,self.pid)
        from .hf16_fix01j import settings as p1_settings
        p1cfg=p1_settings(self.home,self.pid)
        from .hf16_dynamic import part_targets
        locked_parts=any(part_targets(self.pid,[s['id'] for s in scenes if s['episode_id']==ep],self.store.project(self.pid)['target_sec']*1000) for ep in episodes)
        if not locked_parts and self.mode=='film' and ((pc and pc.get('mode')=='FIX01J_RANGE') or (p1cfg['enabled'] and p1cfg['auto_muse_qc'] and p1cfg['unattended'])):
            if not all(sh['status']=='QC_PASS' and sh['id'] not in self.local_errors and not self.pending(sh['id']) for sh in shots):
                return ('WAIT' if waiting else 'BLOCKED'),errors or ['FIX01J: còn Shot chưa đạt QC']
            if not self.allow_refs and not p1cfg['unattended']:raise ValueError('Cần xác nhận quyền gửi video Muse cho hậu kỳ')
            from .hf16_fix01j import auto_edit
            from .hf15_auto import MuseTransport
            from .providers import ProviderError
            class LocalOnlyEdit:
                def check(self):raise ProviderError('Không có quyền gửi media cho Muse; hậu kỳ local bảo toàn nguồn')
            drafts={};problems=[]
            for ep in episodes:
                try:
                    if self.stop.is_set():raise ValueError('Dừng an toàn')
                    client=MuseTransport(self.client,scope=self.pid+'/'+ep+'/FIX01J_EDIT',stop=self.stop) if self.allow_refs else LocalOnlyEdit()
                    unified=bool(self.smart and p1cfg['enabled'] and p1cfg['auto_muse_qc'] and p1cfg['unattended'])
                    if unified:
                        from .hf16_cp07 import review_shots
                        ids=[sh['id'] for sh in shots if self.store.scene(self.pid,sh['scene_id'])['episode_id']==ep and self.allow_refs and self.state.get('scoped_post_route',{}).get(sh['id'],{}).get('status')=='SMART_POST_EDL_READY']
                        reviews,_=review_shots(self,ep,ids)
                        self.state.setdefault('shot_editor_reviews',{}).update(reviews)
                        from .hf16_cp07 import voice_summary
                        self.state.setdefault('voice_evidence_by_episode',{})[ep]=voice_summary(self.store,self.pid,[sh['id'] for sh in shots if self.store.scene(self.pid,sh['scene_id'])['episode_id']==ep])
                    if self.post_endpoint is not None and unified and self.allow_refs:
                        rec=auto_edit(self.store,self.pid,ep,client,lambda x:self.activity('MUSE_EDIT',ep,detail=x),unified=True,shot_reviews=reviews,post_endpoint=self.post_endpoint)
                    else:
                        rec=auto_edit(self.store,self.pid,ep,client,lambda x:self.activity('MUSE_EDIT',ep,detail=x),unified=True,shot_reviews=reviews) if unified else auto_edit(self.store,self.pid,ep,client,lambda x:self.activity('MUSE_EDIT',ep,detail=x))
                    if 'cp07_post_review' in rec:self.state.setdefault('cp07_post_reviews',{})[ep]=rec['cp07_post_review']
                    drafts[ep]={'path':rec['picture'],'sha256':rec['sha256'],'review':rec['muse_review']['status'],'completion':rec.get('completion'),'notes':len(rec.get('p1_notes',[])),'warnings':rec.get('warnings',[]),'burned_subtitles':rec.get('burned_subtitles',{})}
                    if self.production_runtime is not None and p1cfg.get('cp07_auto_music_preview'):
                        from .cp07_unattended_music import finish_music
                        music=finish_music(self,ep,rec)
                        drafts[ep]['music']=music
                        if music['state']=='INTERNAL_PREVIEW_READY':
                            from .cp07_final_preview import finalize_current
                            try:
                                final=finalize_current(self.store,self.pid,ep,self.production_runtime,rec,lambda x:self.activity('MUSE_EDIT',ep,detail=x),stop=self.stop)
                                drafts[ep]['final_internal_preview']=final
                                if final['state']!='INTERNAL_PREVIEW_READY':drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                            except Exception as ex:
                                if self.stop.is_set():raise
                                drafts[ep]['warnings']=list(drafts[ep]['warnings'])+['CP07 final mix QC chưa hoàn tất: '+type(ex).__name__]
                                drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                        if music['state']!='INTERNAL_PREVIEW_READY':
                            drafts[ep]['warnings']=list(drafts[ep]['warnings'])+['Nhạc chưa hoàn tất; giữ bản dựng hình. Xem CP07 music NOTE.']
                            drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                    if unified:
                        from .cp07_output_collector import film_delivery
                        try:
                            delivery=film_delivery(self.home,self.pid,ep,self.store.project(self.pid)['revision'],rec,
                                music_requested=bool(self.production_runtime is not None and p1cfg.get('cp07_auto_music_preview')),
                                burn=p1cfg['burn_subtitles'])
                            drafts[ep]['delivery']=delivery
                            if delivery['state']=='INTERNAL_PREVIEW_WITH_NOTES':drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                        except Exception as ex:
                            # Keep the original rendered draft; no automatic
                            # rerender or AI resend for a collection failure.
                            drafts[ep]['delivery']={'state':'OUTPUT_VERIFICATION_REQUIRED','error_type':type(ex).__name__,'approval':'NOT_GRANTED'}
                            drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                            problems.append(ep+' — kiểm tra đường dẫn/hash thành phẩm')
                    if unified and self.production_runtime is not None and drafts[ep].get('delivery',{}).get('schema')=='CP07_FILM_DELIVERY_V1':
                        from .cp07_ufs_publish import finish as finish_publication,verify_completion
                        try:
                            if self.stop.is_set():raise ValueError('Dừng an toàn')
                            from .hf15_auto import MuseTransport
                            visual_muse=MuseTransport(self.client,scope=self.pid+'/'+ep+'/UFS_PUBLICATION_VISUAL',
                                stop=self.stop,notify=lambda x:self.activity('MUSE_EDIT',ep,detail=x))
                            publication=finish_publication(self.store,self.home,self.pid,ep,delivery,self.production_runtime,
                                lambda x:self.activity('MUSE_EDIT',ep,detail=x),muse=visual_muse,stop=self.stop)
                            if publication is not None:
                                drafts[ep]['publication']=verify_completion(self.home,self.pid,ep,delivery['revision'],delivery,expected=publication)
                                if publication.get('visual_selection',{}).get('note'):drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                        except Exception as ex:
                            if self.stop.is_set():raise
                            drafts[ep]['publication']={'state':'PUBLICATION_REVIEW_REQUIRED','error_type':type(ex).__name__,'uploaded':False}
                            drafts[ep]['completion']='COMPLETE_WITH_NOTES'
                            problems.append(ep+' — bộ xuất bản chưa đủ hoặc chưa xác minh; giữ MP4, không tự tạo lại video: '+clean_progress_detail(ex)[:180])
                    if rec['muse_review']['status']!='PASS' and rec.get('completion')!='COMPLETE_WITH_NOTES':problems.append(ep+' — Muse yêu cầu sửa bản dựng')
                except Exception as ex:problems.append(ep+' — '+clean_progress_detail(ex)[:250])
            self.state['fix01j_drafts']=drafts
            return ('REVIEW' if problems else 'COMPLETE'),problems
        for ep in episodes:
            es=[s for s in self.store.scenes(self.pid) if s['episode_id']==ep]
            if not all(self.valid_scene(s,self.store.shots(self.pid,s['id'])) and all(x['id'] not in self.local_errors for x in self.store.shots(self.pid,s['id'])) for s in es):continue
            record=verify_film(self.store,self.home,self.pid,ep,allow_settings_change=True)
            if record:
                setting=self.store.project(self.pid)['subtitles']
                changed=setting!=record.get('subtitles_setting')
                if (changed or record.get('warnings') or control.output_options(self.store,self.pid)['burn']!=record.get('burn_setting',False)) and ep not in self.subtitle_retries:
                    self.subtitle_retries.add(ep)
                    if changed:record.update(subtitles_setting=setting,subtitles={},approved=False,burned_subtitles={})
                    try:self.repair_exports(ep,es,record)
                    except Exception as ex:record['warnings']=['Khôi phục thành phẩm: '+clean_progress_detail(ex)];atomic_json(outputs(self.home,self.pid)/(ep+'.json'),record)
                done.append(ep);continue
            key='episode:'+ep
            if key in self.local_errors:errors.append(self.local_errors[key]);continue
            try:self.render_episode(ep,es);return 'WORK',[]
            except Exception as ex:self.local_errors[key]=ep+' — dựng phim: '+str(ex)[:200];errors.append(self.local_errors[key])
        if len(done)==len(episodes):
            warns=[ep+' — '+w for ep in done for w in (verify_film(self.store,self.home,self.pid,ep) or {'warnings':['Phim cần kiểm định lại']}).get('warnings',[])]
            return ('REVIEW' if warns else 'COMPLETE'),warns
        if waiting or any('chờ suất Muse' in e for e in errors):return 'WAIT',errors
        return 'BLOCKED',errors or ['Chưa đủ ảnh hoặc video hợp lệ để hoàn thành phim']
    def run(self):
        try:return self._run()
        finally:
            if getattr(self,'master_qc_executor',None):self.master_qc_executor.shutdown(wait=True,cancel_futures=False)
            if self.recovery_executor:self.recovery_executor.shutdown(wait=True,cancel_futures=True)
            if self.asr_worker:self.asr_worker.close()
            if self.executor:
                self.executor.shutdown(wait=True);self.drain()
    def _run(self):
        self.say('Bắt đầu '+('tạo Master' if self.mode=='master' else 'sản xuất phim'))
        if self.parallel and not self.check_stop():
            _,scenes,shots,_=self.scope()
            seconds=sum(s['duration_sec'] for s in shots)
            # Conservative starting estimate (20 Mb/s x three media copies plus overhead).
            # Actual source sizes vary; this is not a guarantee and is checked again during production.
            needed=max(1024**3,int(seconds*2_500_000*3+256*1024**2)) if self.mode=='film' else 1024**3
            self.state['estimated_disk_bytes']=needed
            if shutil.disk_usage(self.home).free<needed:
                self.say('Ổ dữ liệu thiếu chỗ trống theo ước tính sản xuất: '+str(round(needed/1024**3,2))+' GiB','BLOCKED');return self.state
        if not self.autonomous and not self.check_stop() and hasattr(self.client,'health'):
            while not self.check_stop():
                try:self.client.health();break
                except Exception as ex:
                    if not self.parallel or time.monotonic()-self.idle_since>self.wait_limit:
                        self.say('Muse chưa sẵn sàng; chưa gửi lượt tạo nào','BLOCKED',[clean_progress_detail(ex)]);return self.state
                    self.say('Chờ kết nối Muse; chưa gửi lượt tạo nào','RUNNING',[clean_progress_detail(ex)]);self.stop.wait(15)
        while not self.check_stop():
            try:state,errors=self.step()
            except Exception as ex:self.say('Dừng an toàn: '+str(ex)[:220],'BLOCKED',[str(ex)[:350]]);return self.state
            if self.check_stop():break
            if state=='WORK':self.idle_since=time.monotonic();continue
            if state=='REVIEW':self.say('Đã có MP4, còn cảnh báo xuất phim/phụ đề; chưa đủ điều kiện duyệt phim','REVIEW_REQUIRED' if self.autonomous else 'BLOCKED',errors);return self.state
            if state=='COMPLETE' and self.state.get('fix01j_drafts'):
                self.say('Đã xuất bản dựng. Xem Cinema Editor → MỞ BẢN DỰNG FIX01J / P1 NOTE. Không đồng nghĩa đã duyệt phát hành.','COMPLETE',errors);return self.state
            if state=='COMPLETE' and self.state.get('shot_previews'):
                self.say('Đã dựng preview Shot đã chọn · Cinema Editor / Audio → MỞ BẢN DỰNG SHOT ĐÃ CHỌN. Không phải phim hoàn chỉnh.','COMPLETE',errors);return self.state
            if state=='COMPLETE':self.say('Đã tạo Master; duyệt ảnh cần thiết' if self.mode=='master' else ('Shot đã chọn đạt QC kỹ thuật; chưa dựng phim/chưa duyệt nghệ thuật' if self.shot_ids is not None else 'Đã dựng MP4; chờ bạn xem và duyệt phim'),'COMPLETE',errors);return self.state
            if self.autonomous:
                pending_recovery=getattr(self,'recovery_waiting',False) or bool(self.recovery_futures)
                wait_state=autonomous_engine.waiting_state(self.pool_view,state=='WAIT',pending_recovery,self.resource_wait)
                if wait_state:
                    self.say(autonomous_engine.MESSAGES[wait_state],wait_state,errors);self.stop.wait(.5 if self.inflight else 5);continue
                from .hf16_legacy_recovery import recovery_reason
                self.state['media_recovery_decisions']=[{'job_id':j['id'],'target':j['shot_id'],'provider_jobid':j['provider_jobid'],
                    'action':recovery_reason(self.home,self.pid,j)} for j in self.store.jobs(self.pid) if j['status'].lower() in FAILED]
                self.say('Cần xử lý điều kiện thực sự chưa đủ; dữ liệu được giữ, không gửi trùng','REVIEW_REQUIRED',errors);return self.state
            if state=='BLOCKED' or time.monotonic()-self.idle_since>self.wait_limit:self.say('Cần xử lý điều kiện còn thiếu; tiến độ được giữ','BLOCKED',errors);return self.state
            self.say('Đang chờ Muse hoặc tài nguyên; chưa có tiến triển trong thời gian dài, không gửi trùng' if time.monotonic()-self.idle_since>self.wait_limit else 'Đang chờ Muse hoặc tài nguyên','RUNNING',errors);self.stop.wait(.25 if self.inflight else 3)
        self.say('Đã tạm dừng; giữ nguyên job và tiến độ','PAUSED');return self.state
