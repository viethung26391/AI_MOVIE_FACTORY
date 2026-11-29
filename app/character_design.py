"""HF07: per-project design preferences, for new REQUESTs only; no media or approval."""
from __future__ import annotations
import json, os, re, tempfile, math
from pathlib import Path
POLICY = 'CHARACTER_DESIGN_PLAN_V1'

def profile_path(home, pid):
    if not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,120}',pid):
        raise ValueError('Project ID không hợp lệ')
    return Path(home)/'character_design'/f'{pid}.json'

def clean(rows):
    if not isinstance(rows,list) or len(rows)>30: raise ValueError('Tối đa 30 thiết kế nhân vật')
    result=[]; seen=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!={'name','wardrobe','f0_hz','accent','timbre'}: raise ValueError('Hồ sơ thiết kế không hợp lệ')
        row={}
        for k,limit in [('name',120),('wardrobe',1500),('accent',120),('timbre',240)]:
            v=r[k]
            if not isinstance(v,str) or len(v)>limit or '\x00' in v: raise ValueError('Trường thiết kế không hợp lệ: '+k)
            row[k]=v.strip()
        name=row['name'].casefold()
        if not name or name in seen: raise ValueError('Tên nhân vật trống hoặc trùng')
        seen.add(name); hz=r['f0_hz']
        if hz is not None and (type(hz) is not int or not 40<=hz<=600): raise ValueError('Hz phải là Tự động hoặc 40–600')
        row['f0_hz']=hz; result.append(row)
    return result

def load(home,pid):
    p=profile_path(home,pid)
    if not p.exists(): return []
    if p.stat().st_size>300_000: raise ValueError('Thiết kế nhân vật quá lớn')
    return clean(json.loads(p.read_text(encoding='utf-8')))

def save(home,pid,rows):
    rows=clean(rows); p=profile_path(home,pid);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.design-')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(rows,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def request_note(note,rows):
    rows=clean(rows)
    if not rows:return note
    return note+'\n\nCHARACTER DESIGN PREFERENCES (for this new REQUEST only; locked assets/voice take precedence):\n'+json.dumps(rows,ensure_ascii=False,indent=2)

def validate_voice_targets(plan,required=False,preferences=None):
    """Only numeric design metadata; does not measure or certify voice. Legacy allowed."""
    prefs={x['name'].casefold():x for x in clean(preferences or [])}
    speakers={d.get('speaker_key') for s in plan.get('scenes',[]) for d in s.get('dialogues',[])}
    for c in plan.get('characters',[]):
        # Existing voice dictionaries must remain byte-equivalent in semantic data; native lock enforces this.
        if c.get('existing_id'):continue
        v=c.get('voice_profile',{})
        if not isinstance(v,dict): raise ValueError('Voice profile phải là object')
        hz=v.get('f0_target_hz')
        if hz is None:
            if required and c.get('key') in speakers:raise ValueError('Thiếu F0 mục tiêu: '+c.get('key','?'))
            continue
        if type(hz) not in (int,float) or not math.isfinite(hz) or not 40<=hz<=600:
            raise ValueError('F0 mục tiêu ngoài giới hạn 40–600 Hz: '+c.get('key','?'))
        pref=prefs.get(str(c.get('name','')).strip().casefold(),{})
        if c.get('key') in speakers and pref.get('f0_hz') is not None and hz!=pref['f0_hz']:
            raise ValueError('F0 khác mục tiêu người dùng: '+c.get('key','?'))
        rng=v.get('f0_range_hz')
        if not isinstance(rng,list) or len(rng)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in rng) or not 40<=rng[0]<=hz<=rng[1]<=1000:
            raise ValueError('Khoảng F0 mục tiêu không hợp lệ: '+c.get('key','?'))
