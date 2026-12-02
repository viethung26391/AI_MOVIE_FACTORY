"""Actual timestamps only; no inferred provider heartbeat or elapsed duration."""
from datetime import datetime,timezone,timedelta
import math
ICT=timezone(timedelta(hours=7))

def instant(value):
    try:
        if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value):
            return datetime.fromtimestamp(value,timezone.utc)
        if isinstance(value,str):
            dt=datetime.fromisoformat(value.replace('Z','+00:00'))
            return dt if dt.tzinfo is not None else None
    except (ValueError,OverflowError,OSError):pass
    return None

def label(value):
    dt=instant(value)
    return dt.astimezone(ICT).strftime('%d/%m %H:%M:%S') if dt else '—'

def timing(row):
    start=row.get('started_at') or row.get('created_at')
    # created_at is creation/submission, not necessarily provider compute start.
    end=row.get('finished_at') or row.get('completed_at')
    return (label(start),label(end),label(row.get('updated_at')))


def duration(row):
    start=instant(row.get('started_at') or row.get('created_at'))
    end=instant(row.get('finished_at') or row.get('completed_at') or row.get('updated_at'))
    if start is None or end is None or end<start:return '—'
    n=int((end-start).total_seconds());h,r=divmod(n,3600);m,s=divmod(r,60)
    return f'{h:02d}:{m:02d}:{s:02d}'

def media_evidence(row):
    import json
    out={k:row.get(k) for k in ('created_at','updated_at')}
    try:
        raw=json.loads(row.get('response_json') or '{}')
        raw=raw.get('gateway_raw',raw)
        if raw.get('id')!=row.get('provider_jobid'):return out
        rec=raw.get('media_recovery',{})
        if rec.get('protocol')!='HF16_MEDIA_RECOVERY_V1':return out
        history=rec.get('history',[])
        started=[x for x in history if x.get('stage')=='SESSION_RENEW' and instant(x.get('at')) is not None]
        finished=[x for x in history if x.get('stage')=='MEDIA_RECEIVED' and instant(x.get('at')) is not None]
        if started:out['started_at']=started[0]['at']
        if finished:out['finished_at']=finished[-1]['at']
        if history:out['account_id']=history[-1].get('account_id')
    except (ValueError,TypeError,AttributeError,KeyError):pass
    return out
