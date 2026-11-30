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
    rows=[];seen=set();free={k:0 for k in KINDS};busy=0;total=0
    for a in accounts:
        if not isinstance(a,dict):return None
        aid=a.get('id')
        if not isinstance(aid,str) or not ID.fullmatch(aid) or aid in seen:return None
        seen.add(aid)
        h=by.get(aid)
        reason='UNVERIFIED';eligible=[]
        if a.get('enabled') is False:reason='DISABLED'
        elif a.get('ok') is False or a.get('cookie_count')==0 or a.get('status') in ('disabled','expired','invalid','error','exhausted','cooldown'):reason='ACCOUNT_UNAVAILABLE'
        elif a.get('quota_remaining')==0 or a.get('credits_remaining')==0:reason='QUOTA_EXHAUSTED'
        elif h is not None:
            reason=h['state']
            if reason in (READY,BUSY):
                media=h.get('media_health',{})
                if not isinstance(media,dict):return None
                for kind in KINDS:
                    k=media.get(kind,{})
                    if not isinstance(k,dict):return None
                    if k.get('state') not in ('COOLDOWN','RECHECK_ON_NEXT_TASK'):
                        eligible.append(kind)
                if eligible:
                    total+=1
                    if h['busy'] or reason==BUSY:
                        reason=BUSY;busy+=1
                    else:
                        for kind in eligible:free[kind]+=1
        rows.append({'account_id':aid,'state':reason,'eligible_kinds':eligible,
                     'free_observed':reason==READY and bool(eligible)})
    return {'schema':'CP07_SCENE_POOL_OBSERVATION_V1','accounts':rows,'free':free,
            'ready_or_busy_total':total,'busy':busy,'total':len(rows),
            'authority':'OBSERVATION_ONLY_GATEWAY_OWNS_LEASES'}

def admission(view,kind,admitted,scene_id,active_scenes):
    if view is None:return 'POOL_HEALTH_UNAVAILABLE'
    if kind not in KINDS or type(admitted) is not int or admitted<0:return 'POOL_INPUT_INVALID'
    if kind=='video' and scene_id in active_scenes:return 'SCENE_VIDEO_ALREADY_ACTIVE'
    if view['free'][kind]<=admitted:return 'NO_OBSERVED_FREE_ACCOUNT'
    return None
