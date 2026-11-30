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


def imported_policy(store,pid):
    """Use the verified imported CP07 REQUEST, not mutable settings."""
    import io,json,zipfile
    from pathlib import Path
    from . import cp07_studio_candidate as candidate, gpt_gateway_link as link
    home=store.path.parent
    if not candidate.owner_path(home,pid).exists():return None
    _,checkpoint=candidate.verified_checkpoint(home,pid)
    if checkpoint.get('state')!='IMPORTED':return None
    _,rec=candidate.verified_draft(home,pid)
    raw=Path(rec['request_path']).read_bytes()
    if link.sha(raw)!=rec['request_sha256']:raise ValueError('SMART_DURATION_REQUEST_HASH')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        task=json.loads(z.read('task.json'))
    contract=task.get('smart_duration_policy')
    return validate(contract) if contract is not None else None


def edit_report(inv,duration_ms,basis):
    """Objective duration evidence; never a semantic QC verdict."""
    if 'smart_duration_policy' not in inv:return None
    v=validate(inv['smart_duration_policy'])
    if inv['target_ms']!=v['target_ms']:raise ValueError('SMART_DURATION_EDIT_TARGET')
    if type(duration_ms) is not int or duration_ms<=0:raise ValueError('SMART_DURATION_EDIT_LENGTH')
    lo,hi=v['min_final_ms'],v['max_final_ms']
    state='ADVISORY' if lo is None else ('IN_RANGE' if lo<=duration_ms<=hi else 'OUTSIDE_RANGE')
    return {'policy':v,'basis':basis,'duration_ms':duration_ms,'delta_ms':duration_ms-v['target_ms'],'status':state}


def enforce_edit(inv,total):
    report=edit_report(inv,total,'EDL_PLANNED')
    if report and report['status']=='OUTSIDE_RANGE' and not inv.get('p1_best_effort'):
        raise ValueError('SMART_DURATION_FINAL_RANGE: '+str(total)+'ms')
    return report


def record_measured(inv,record):
    report=edit_report(inv,record['duration_ms'],'FFPROBE_RENDERED_DRAFT')
    if report is not None:
        record['smart_duration_report']=report
        if report['status']=='OUTSIDE_RANGE':
            note='SMART DURATION: rendered draft outside explicit final range; review required. No automatic stretching or filler.'
            warnings=record.setdefault('warnings',[])
            if note not in warnings:warnings.append(note)
    return report
