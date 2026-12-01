"""Small local lifecycle journal; no prompts, tokens, proxy data or raw gateway logs."""
import faulthandler,json,sys,threading,time,traceback
from pathlib import Path
_home=None
_handle=None
_lock=threading.Lock()

def start(home):
    global _home,_handle
    _home=Path(home)/'diagnostics';_home.mkdir(parents=True,exist_ok=True)
    p=_home/'canvas_crash.log'
    if p.exists() and p.stat().st_size>512_000:p.replace(_home/'canvas_crash.previous.log')
    _handle=p.open('a',encoding='utf-8',buffering=1)
    _handle.write('\n=== Studio startup ===\n');faulthandler.enable(file=_handle,all_threads=True)
    old=sys.excepthook
    def hook(t,v,b):
        record('python_exception',error_type=t.__name__)
        try:
            from .ai_review_sync import record_exception
            record_exception(v,b,'PYTHON_EXCEPTION')
        except Exception:pass
        # Traceback may include paths; retained locally, not exported automatically.
        traceback.print_exception(t,v,b,file=_handle);_handle.flush();old(t,v,b)
    sys.excepthook=hook
    record('startup')

def record(stage,**data):
    if _home is None:return
    try:
        with _lock:
            p=_home/'canvas_events.jsonl'
            if p.exists() and p.stat().st_size>512_000:p.replace(_home/'canvas_events.previous.jsonl')
            with p.open('a',encoding='utf-8') as f:f.write(json.dumps({'ts':time.strftime('%Y-%m-%dT%H:%M:%S%z'),'stage':stage,**data},ensure_ascii=False)+'\n')
    except OSError:pass


def heartbeat():
    if _handle is not None:faulthandler.dump_traceback_later(30,repeat=False,file=_handle)

def stop():
    faulthandler.cancel_dump_traceback_later()
