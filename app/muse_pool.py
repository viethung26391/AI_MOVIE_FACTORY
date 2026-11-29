"""Gateway-level capacity planning. No direct account selection or cookie handling.
Account discovery is advisory; only gateway scheduler can assign a concrete account.
"""
import os
from pathlib import Path

def enabled_count(raw):
    if isinstance(raw,dict):raw=next((raw[k] for k in ('accounts','items','data') if isinstance(raw.get(k),list)),None)
    if not isinstance(raw,list):return None
    seen=set()
    for a in raw:
        if not isinstance(a,dict) or not a.get('id') or a.get('enabled') is False or a.get('ok') is False:continue
        if a.get('status') in ('disabled','expired','invalid','exhausted','cooldown','error'):continue
        if a.get('quota_remaining')==0 or a.get('credits_remaining')==0:continue
        seen.add(str(a['id']))
    return len(seen)

def gateway_limit(directory):
    try:
        for line in (Path(directory)/'.env').read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('MUSE2API_CONCURRENCY='):return max(1,min(20,int(line.split('=',1)[1].strip())))
    except (OSError,ValueError):pass
    return None

def free_memory_ok():
    if os.name!='nt':return True
    try:
        import ctypes
        class MEMORY(ctypes.Structure):
            _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
        m=MEMORY();m.length=ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):return m.available>=3*1024**3 and m.load<94
    except Exception:pass
    return True
