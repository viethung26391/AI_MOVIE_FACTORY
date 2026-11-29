"""Strict allowlist for local authenticated health data; no raw response exported."""
import re
STATES={'DISABLED','NO_SESSION','PROXY_COOLDOWN','BUSY','RECHECK_ON_NEXT_LEASE','SESSION_REVIEW','SESSION_OK_RECORDED','UNVERIFIED'}
def pool_snapshot(client):
    d=client._request('GET','/v1/hf16/pool/health',timeout=5)
    if not isinstance(d,dict) or d.get('protocol')!='HF16_POOL_HEALTH_V1' or not isinstance(d.get('accounts'),list):raise ValueError('POOL_PROTOCOL')
    rows=[];seen=set()
    for r in d['accounts']:
        aid=r.get('account_id');state=r.get('state');sec=r.get('cooldown_remaining_sec');count=r.get('proxy_error_count');busy=r.get('busy')
        if not isinstance(aid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',aid) or aid in seen or state not in STATES or type(sec)!=int or sec<0 or type(count)!=int or count<0 or type(busy)!=bool:raise ValueError('POOL_ROW')
        media={}
        for kind in ('image','video'):
            health=r.get('media_health') or {};m=health.get(kind,{}) if isinstance(health,dict) else {}
            if not isinstance(m,dict):continue
            if m.get('state') in ('COOLDOWN','RECHECK_ON_NEXT_TASK') and type(m.get('cooldown_remaining_sec')) is int and m['cooldown_remaining_sec']>=0:media[kind]=m['state']+' '+str(m['cooldown_remaining_sec'])+'s'
        rows.append({'account_id':aid,'state':state,'cooldown_remaining_sec':sec,'proxy_error_count':count,'busy':busy,'image':media.get('image','Chưa xác minh'),'video':media.get('video','Chưa xác minh')});seen.add(aid)
    return {'protocol':'HF16_POOL_HEALTH_V1','accounts':rows,'persistence_error':d.get('persistence_error') is True,'media_protocol':d.get('media_protocol')=='HF16_MEDIA_RECOVERY_V1'}
