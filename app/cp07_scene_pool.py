"""Conservative gateway observations for opt-in R8 scene admission.
No local lease, proxy mutation or account-specific send.
Gateway owns actual leases, shared concurrency and retry evidence.
"""
import re

ID=re.compile(r'[A-Za-z0-9_-]{1,120}')
KINDS=('image','video','text')
READY='SESSION_OK_RECORDED'
BUSY='BUSY'
STATES={READY,BUSY,'DISABLED','NO_SESSION','PROXY_COOLDOWN','RECHECK_ON_NEXT_LEASE',
        'SESSION_REVIEW','UNVERIFIED'}

def observe(accounts,health):
    if isinstance(accounts,dict):accounts=accounts.get('accounts')
    if not isinstance(accounts,list) or not isinstance(health,dict) or health.get('protocol')!='HF16_POOL_HEALTH_V1' or not isinstance(health.get('accounts'),list):
        return None
    if health.get('persistence_error') is True:return None
    by={}
    for h in health['accounts']:
        if not isinstance(h,dict):return None
        aid=h.get('account_id')
        if not isinstance(aid,str) or not ID.fullmatch(aid) or aid in by or h.get('state') not in STATES or type(h.get('busy')) is not bool:return None
        by[aid]=h
    # Busy is an observation of an existing lease, NOT of new eligibility.
    # A disabled, exhausted or cooling account may still be finishing work.
    rows=[];seen=set();free={k:0 for k in KINDS};busy=0;total=0
    for a in accounts:
        if not isinstance(a,dict):return None
        aid=a.get('id')
        if not isinstance(aid,str) or not ID.fullmatch(aid) or aid in seen:return None
        seen.add(aid)
        h=by.get(aid)
        busy_observed=h is not None and (h['busy'] or h['state']==BUSY)
        busy+=int(busy_observed)
        reason='UNVERIFIED';eligible=[]
        if a.get('enabled') is False:reason='DISABLED'
        elif a.get('ok') is False or a.get('cookie_count')==0 or a.get('status') in ('disabled','expired','invalid','error','exhausted','cooldown'):reason='ACCOUNT_UNAVAILABLE'
        elif a.get('quota_remaining')==0 or a.get('credits_remaining')==0:reason='QUOTA_EXHAUSTED'
        elif h is not None:
            reason=h['state']
            if reason in (READY,BUSY):
                if busy_observed:reason=BUSY
                media=h.get('media_health',{})
                if not isinstance(media,dict):return None
                for kind in KINDS:
                    k=media.get(kind,{})
                    if not isinstance(k,dict):return None
                    if k.get('state') not in ('COOLDOWN','RECHECK_ON_NEXT_TASK'):
                        eligible.append(kind)
                if eligible:
                    total+=1
                    if not busy_observed:
                        for kind in eligible:free[kind]+=1
        rows.append({'account_id':aid,'state':reason,'eligible_kinds':eligible,
                     'busy_observed':busy_observed,'free_observed':reason==READY and bool(eligible)})
    # Account and health endpoints are separate reads. If health refers to an
    # account no longer present, the combined observation is not coherent.
    if set(by)-seen:return None
    return {'schema':'CP07_SCENE_POOL_OBSERVATION_V1','accounts':rows,'free':free,
            'ready_or_busy_total':total,'busy':busy,'total':len(rows),
            'authority':'OBSERVATION_ONLY_GATEWAY_OWNS_LEASES'}

def admission(view,kind,admitted,scene_id,active_scenes):
    if view is None:return 'POOL_HEALTH_UNAVAILABLE'
    if kind not in KINDS or type(admitted) is not int or admitted<0:return 'POOL_INPUT_INVALID'
    if kind=='video' and scene_id in active_scenes:return 'SCENE_VIDEO_ALREADY_ACTIVE'
    if view['free'][kind]<=admitted:return 'NO_OBSERVED_FREE_ACCOUNT'
    return None


# Ordering only: the existing R8 gate, continuity and gateway lease remain
# authoritative. Never infer an account or create a second lease system.
ACTIVE_VIDEO=frozenset(('submitting','unknown','started','queued','pending','running','processing','in_progress','completed'))

def dispatch_view(scenes,shots,slots,jobs):
    """Build a project-scoped scene queue from durable local jobs.
    Unknown jobs hold their own scene, not every other scene. One shot may
    have multiple attempts, but each existing logical job is counted once.
    """
    rows={s['id']:{'scene_id':s['id'],'episode_id':s['episode_id'],'video_attempts':0,
                   'video_active':0,'unknown_video':0,'image_attempts':0,'image_active':0,
                   'shots':0,'qc_pass':0} for s in scenes}
    shot_scene={sh['id']:sh['scene_id'] for sh in shots if sh['scene_id'] in rows}
    slot_scene={}
    for slot in slots:
        typ=slot['owner_type'];oid=slot['owner_id']
        sid=oid if typ=='storyboard' else shot_scene.get(oid) if typ=='keyframe' else None
        if sid in rows:slot_scene[slot['slot_id']]=sid
    for sh in shots:
        if sh['id'] in shot_scene:
            row=rows[shot_scene[sh['id']]]
            row['shots']+=1;row['qc_pass']+=int(sh['status']=='QC_PASS')
    seen=set()
    for job in jobs:
        jid=job['id']
        if jid in seen:continue
        seen.add(jid)
        kind=job['kind'];target=job['shot_id'];state=job['status'].lower()
        sid=shot_scene.get(target) if kind=='video' else slot_scene.get(target) if kind=='image' else None
        if sid not in rows:continue
        row=rows[sid]
        row[kind+'_attempts']+=1
        if state in ACTIVE_VIDEO:row[kind+'_active']+=1
        if kind=='video' and state in ('submitting','unknown'):row['unknown_video']+=1
    ordered=sorted(rows.values(),key=lambda row:(bool(row['video_active']),row['video_attempts']))
    return {'schema':'CP07_SCENE_DISPATCH_V1','authority':'ORDER_ONLY_EXISTING_GATES_AND_GATEWAY_LEASE',
            'scenes':ordered,'slot_scene':slot_scene}

def ordered_scenes(scenes,view):
    rank={row['scene_id']:i for i,row in enumerate(view['scenes'])}
    return sorted(scenes,key=lambda scene:rank[scene['id']])

def ordered_slots(slots,view):
    # Spread scene-local image work across scenes. Shared masters and
    # unclassified slots retain their original order and priority.
    rows={r['scene_id']:r for r in view['scenes']}
    def rank(slot):
        row=rows.get(view['slot_scene'].get(slot['slot_id']))
        if row is None:return (0,0,0,0)
        return (1,bool(row['video_active']),row['image_active'],row['image_attempts'])
    return sorted(slots,key=rank)

def refresh_debit(inflight):
    """Conservative debit for submitted HTTP futures not yet reconciled.
    A new pool observation cannot establish that those sends were accepted
    or reflected in the gateway's busy count. The next refresh after drain
    releases this temporary debit; no account-specific claim is made.
    """
    return len(inflight)


class DirectionTurns:
    """Local ordering of existing direction calls, not provider admission.

    A pass may attempt at most one uncached direction, including a pre-send
    Deferred outcome. Cached directions may still be verified/reused. A scene
    deferred before send gets a short wait, and other scenes receive turns
    before it repeats. Never grant a retry, alter a claim or change a provider.
    """
    def __init__(self):
        self.sequence=0;self.last={};self.not_before={};self.taken=False

    def begin(self,shots,view):
        self.taken=False
        rank={s['scene_id']:i for i,s in enumerate(view['scenes'])}
        # Stable sorting retains within-scene shot order and original scope.
        return sorted(shots,key=lambda sh:(self.last.get(sh['scene_id'],0),rank[sh['scene_id']]))

    def turn(self,scene_id,cached,now):
        if cached:return None
        if now<self.not_before.get(scene_id,0):return 'DIRECTION_PRE_SEND_WAIT'
        if self.taken:return 'DIRECTION_PASS_LIMIT'
        self.taken=True;self.sequence+=1;self.last[scene_id]=self.sequence
        return None

    def defer(self,scene_id,now):
        # Called only for the existing explicit Deferred signal, not UNKNOWN,
        # a refusal, a transport error, or a failed/invalid creative response.
        self.not_before[scene_id]=now+5


CENTER_SCHEMA='CP07_CENTER_SHARED_OBSERVATION_V1'


def observe_center(cap):
    """Aggregate admission bound, never an account or per-operation inventory."""
    if not isinstance(cap,dict) or cap.get('scope')!='MUSE_ONLY':return None
    if (cap.get('paid_api_enabled') is not False or cap.get('status')!='OBSERVED'
        or cap.get('paused') is not False or cap.get('resource_guard') is not True):return None
    fields=('account_count','configured_concurrency','available','busy')
    if any(type(cap.get(k)) is not int or cap[k]<0 for k in fields):return None
    total,limit,available,busy=(cap[k] for k in fields)
    # Concurrency is an upper bound, not a number of independently eligible accounts.
    if busy+available>min(total,limit):return None
    return {'schema':CENTER_SCHEMA,'accounts':[],
            'free':{k:available for k in KINDS},
            'shared_available':available,'configured_concurrency':limit,
            'ready_or_busy_total':busy+available,'busy':busy,'total':total,
            'kind_capacity_verified':False,
            'authority':'CENTER_SHARED_BOUND_ONLY_CENTER_OWNS_LEASES'}
