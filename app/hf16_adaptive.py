"""P3.2: planning estimates are not observed speech. Only bounded overrun is softened."""
from decimal import Decimal
import math
DEFAULT=(10,20,30)

def thresholds(value=None):
    v=DEFAULT if value is None else value
    if not isinstance(v,(list,tuple)) or len(v)!=3 or any(type(x) is not int for x in v) or not 0<=v[0]<=v[1]<=v[2]<=50:raise ValueError('Invalid estimate tolerance (0–50%, ordered)')
    return tuple(v)

def timing(text_units,rate,pause,available,limits=None):
    a,b,c=thresholds(limits)
    if type(text_units) is not int or text_units<0 or not math.isfinite(rate) or rate<=0 or available<=0:raise ValueError('Invalid estimate input')
    required=Decimal(text_units)*1000/Decimal(str(rate))+Decimal(pause)
    over=max(Decimal(0),required-Decimal(available));pct=over*100/Decimal(available)
    status='PASS' if pct<=a else 'WARNING' if pct<=b else 'REVIEW_REQUIRED' if pct<=c else 'FAIL'
    return {'status':status,'units':text_units,'available_ms':available,'required_ms':round(float(required),3),'overflow_ms':round(float(over),3),'overflow_percent':round(float(pct),4),'units_per_second':rate,'pause_ms':pause,'limits':[a,b,c],'basis':'PLANNING_ESTIMATE_NOT_ACTUAL_AUDIO'}

def issues(plan,pol):
    from .dialogue_r7 import tokens
    lines={d['dialogue_id']:d for s in plan['scenes'] for d in s.get('dialogues',[])};out=[]
    for sh in plan['shots']:
        for i in sh['audio'].get('dialogue_ids',[]):
            d=lines[i];r=timing(len(tokens(d['text'])),d['units_per_second'],d.get('pause_ms',0),d['shot_end_ms']-d['shot_start_ms'],pol.get('estimate_tolerance_percent'))
            out.append(dict(r,shot=sh['key'],dialogue_id=i))
    return out
