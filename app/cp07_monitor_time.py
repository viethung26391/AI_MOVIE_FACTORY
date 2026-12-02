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
