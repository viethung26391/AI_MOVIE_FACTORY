"""Local postproduction progress: measured per-stage, never simulated."""
import contextlib, math, re, threading, time
_LOCAL=threading.local()
_LOCK=threading.Lock()
_ROWS={}

def read(key):
    with _LOCK:
        row=_ROWS.get(key)
        if row is None:return None
        return {**row,"elapsed_seconds":round(time.monotonic()-row["started"],1) if row["state"]=="RUNNING" else row["elapsed_seconds"]}

def update(**fields):
    key=getattr(_LOCAL,"key",None)
    if key is not None:
        with _LOCK:_ROWS[key].update(fields)

def active():return getattr(_LOCAL,"key",None) is not None

@contextlib.contextmanager
def operation(key,action):
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{32}",key):raise ValueError("Invalid progress ID")
    with _LOCK:
        if key in _ROWS:raise ValueError("Duplicate progress ID")
        while len(_ROWS)>=128:
            old=next((k for k,v in _ROWS.items() if v["state"]!="RUNNING"),None)
            if old is None:raise ValueError("Progress registry full")
            del _ROWS[old]
        _ROWS[key]={"state":"RUNNING","action":action,"stage":"Kiểm tra dữ liệu nguồn","done":None,"total":None,"unit":"","percent":None,"started":time.monotonic(),"elapsed_seconds":0}
    previous=getattr(_LOCAL,"key",None);_LOCAL.key=key
    try:yield
    except BaseException:
        update(state="FAILED",stage="Không hoàn tất; xem lỗi tác vụ",percent=None,elapsed_seconds=read(key)["elapsed_seconds"])
        raise
    else:update(state="DONE",stage="Hoàn tất và xác minh",percent=100,elapsed_seconds=read(key)["elapsed_seconds"])
    finally:_LOCAL.key=previous

def stage(label,total=None,unit=""):
    if not active():return
    if total is not None and (not math.isfinite(total) or total<=0):total=None
    update(stage=label,done=0 if total else None,total=total,unit=unit,percent=0 if total else None)

def advance(done):
    if not active():return
    row=read(_LOCAL.key);total=row["total"]
    if total is None or not math.isfinite(done):return
    done=max(row["done"],min(total,max(0,done)))
    update(done=round(done,3),percent=min(99,math.floor(done*100/total)))

def ffmpeg(args,seconds,label):
    from . import media
    args=list(map(str,args))
    if not active():
        p=media.quiet_run(args,capture_output=True,timeout=3600)
        if p.returncode:raise media.MediaError(p.stderr.decode("utf-8","replace")[-1000:])
        return
    stage(label,seconds,"s")
    media._run_render(args,seconds,advance)
    advance(seconds)
