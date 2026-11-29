"""Observable, persistent production progress; no invented provider percentages.

Percentages are emitted only for work with a known, measurable denominator.
Remote Muse generation may provide no percentage: display 'Đang xử lý (chưa có %)'.
"""
from __future__ import annotations
from datetime import datetime, timezone
import math
import re

TERMINAL = {'DONE', 'FAILED', 'CANCELLED', 'INTERRUPTED'}
VALID_STATES = {'QUEUED','RUNNING','WAITING_REMOTE','WAITING_APPROVAL',*TERMINAL}
STATE_LABELS = {'QUEUED':'Chờ đến lượt','RUNNING':'Đang xử lý',
                'WAITING_REMOTE':'Muse đang xử lý','WAITING_APPROVAL':'Chờ Workflow / người duyệt',
                'DONE':'Hoàn thành','FAILED':'Lỗi','INTERRUPTED':'Cần kiểm tra lại',
                'CANCELLED':'Đã hủy'}


def clean_progress_detail(message):
    """Prevent common key and proxy credential patterns from entering progress history."""
    msg=str(message or '')[:1800]
    msg=re.sub(r'(?i)(bearer\s+)[A-Za-z0-9._~+/-]{6,}',r'\1[REDACTED]',msg)
    msg=re.sub(r'(?i)([?&]?(?:password|passwd|pwd|token|api[_-]?key|cookie|secret)\s*[=:]\s*)[^\s&;,]+',
               r'\1[REDACTED]',msg)
    msg=re.sub(r'(?i)(https?://)[^/@\s]+:[^/@\s]+@',r'\1[REDACTED]@',msg)
    return msg[:500]


def units_percent(done, total):
    if not isinstance(done,(int,float)) or isinstance(done,bool):
        return None
    if not isinstance(total,(int,float)) or isinstance(total,bool) or total<=0:
        return None
    if not (math.isfinite(done) and math.isfinite(total)) or done<0 or done>total:
        return None
    return min(100,max(0,round(done*100/total)))


def remote_percent(payload):
    """Only explicit percentage fields from a provider, not guessed stage weights."""
    if not isinstance(payload,dict):return None
    raw=payload.get('gateway_raw')
    candidates=[payload]
    if isinstance(raw,dict): candidates.append(raw)
    for part in candidates:
        for name in ('progress_percent','percent_complete','percentage'):
            value=part.get(name)
            if isinstance(value,str) and value.endswith('%'):
                value=value[:-1].strip()
            if isinstance(value,(int,float,str)) and not isinstance(value,bool):
                try:
                    num=float(value)
                    if math.isfinite(num) and 0<=num<=100:return round(num)
                except ValueError:pass
    return None


def project_milestones(store,pid):
    """Counter of verifiable completed approval/QC milestones, not time estimate."""
    if not pid:return {'done':0,'total':0,'percent':None,'detail':'Chưa chọn dự án'}
    chars=store.characters(pid)
    envs=store.environments(pid)
    scenes=store.scenes(pid)
    shots=store.shots(pid)
    done=sum(x['status']=='APPROVED' for x in chars)
    done+=sum(x['status']=='APPROVED' for x in envs)
    for scene in scenes:
        gates=store.gates(scene)
        done+=sum(bool(gates[x]) for x in ('A','B','C'))
    done+=sum(x['status']=='QC_PASS' for x in shots)
    total=len(chars)+len(envs)+3*len(scenes)+len(shots)
    return {'done':done,'total':total,'percent':units_percent(done,total),
            'detail':f'{done}/{total} mốc đã duyệt/QC (không phải % thời gian thực)' if total else 'Chưa có mốc để đo'}
