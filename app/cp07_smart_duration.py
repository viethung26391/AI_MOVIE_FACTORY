"""Request-scoped timing policy. Existing exported contracts remain immutable."""
import math
VERSION='CP07_SMART_DURATION_V1'
MODES=('AUTO SMART','FLEXIBLE','FIXED')
SOURCE_LENGTHS=(5,6,8,10)

def policy(target,mode='AUTO SMART',*,min_seconds=None,max_seconds=None,tolerance_seconds=None):
    if type(target) is not int or not 10<=target<=20000 or mode not in MODES:
        raise ValueError('SMART_DURATION_TARGET_OR_MODE')
    def number(x):return type(x) in (int,float) and math.isfinite(x) and 0<=x<=20000
    if mode=='AUTO SMART':
        if any(x is not None for x in (min_seconds,max_seconds,tolerance_seconds)):raise ValueError('SMART_DURATION_AUTO_NO_FIXED_RANGE')
        lower=upper=None
    elif mode=='FLEXIBLE':
        if tolerance_seconds is not None or not number(min_seconds) or not number(max_seconds) or not 0<min_seconds<=target<=max_seconds:raise ValueError('SMART_DURATION_RANGE')
        lower=round(min_seconds*1000);upper=round(max_seconds*1000)
    else:
        if min_seconds is not None or max_seconds is not None or not number(tolerance_seconds) or tolerance_seconds>=target:raise ValueError('SMART_DURATION_TOLERANCE')
        lower=round((target-tolerance_seconds)*1000);upper=round((target+tolerance_seconds)*1000)
    return {'schema':VERSION,'mode':mode,'target_ms':target*1000,'min_final_ms':lower,'max_final_ms':upper,
            'source_shot_lengths':list(SOURCE_LENGTHS),'planned_markers_required':True,
            'source_budget':'AI_CHOOSES_NECESSARY_COVERAGE','per_scene_quota':False,
            'instruction':'Target is a pacing preference in AUTO SMART; FLEXIBLE and FIXED use only the explicit final range. '
            'Do not force exact scene/shot lengths or shot count. Source duration is distinct from retained duration; choose only necessary coverage, '
            'using supported source lengths. Mark planned retained intervals and protect dialogue. No filler, invented measured timing, stretching, '
            'or mandatory source buffer. Editorial decisions use actual footage; preserve essential story and approved dialogue.'}

def validate(v):
    if not isinstance(v,dict) or v.get('schema')!=VERSION:raise ValueError('SMART_DURATION_SCHEMA')
    t=v.get('target_ms')
    if type(t) is not int or t%1000:raise ValueError('SMART_DURATION_TARGET')
    mode=v.get('mode')
    if mode=='AUTO SMART':expected=policy(t//1000,mode)
    elif mode=='FLEXIBLE':expected=policy(t//1000,mode,min_seconds=v['min_final_ms']/1000,max_seconds=v['max_final_ms']/1000)
    elif mode=='FIXED':
        if t-v['min_final_ms']!=v['max_final_ms']-t:raise ValueError('SMART_DURATION_TOLERANCE')
        expected=policy(t//1000,mode,tolerance_seconds=(t-v['min_final_ms'])/1000)
    else:raise ValueError('SMART_DURATION_MODE')
    if v!=expected:raise ValueError('SMART_DURATION_CONTRACT_CHANGED')
    return v

def for_project(store,pid):
    from .hf12_director import settings_path
    from .r8_engine import read_json
    d=read_json(settings_path(store,pid)) or {}
    cfg=d.get('smart_duration');t=store.project(pid)['target_sec']
    if cfg is None:return policy(t)
    if not isinstance(cfg,dict) or set(cfg)-{'mode','min_seconds','max_seconds','tolerance_seconds'}:raise ValueError('SMART_DURATION_CONFIG')
    return policy(t,**cfg)

def check_plan(plan,contract):
    from .hf16_dynamic import budget
    v=validate(contract)
    if not plan.get('shots') or any(type(s.get('estimated_seconds')) is not int or s['estimated_seconds'] not in SOURCE_LENGTHS for s in plan['shots']):raise ValueError('SMART_DURATION_SOURCE_LENGTH')
    # Keep technical and dialogue checks, remove exact target equality.
    report=budget(plan,None,strict=True)
    for ep,g in report['groups'].items():
        g['target_ms']=v['target_ms'];g['delta_ms']=g['keep_ms']-v['target_ms']
        lo,hi=v['min_final_ms'],v['max_final_ms']
        if lo is not None and not lo<=g['keep_ms']<=hi:raise ValueError('SMART_DURATION_FINAL_RANGE: '+ep)
    return report
