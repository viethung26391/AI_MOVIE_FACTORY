"""Responsiveness helpers. Never cache generation authorization or export QC."""
import threading, time

class EngineGate:
    """Serialize mutations, with foreground priority over background polling."""
    def __init__(self):
        self._condition=threading.Condition()
        self._held=False
        self._waiting=0
    def acquire(self,blocking=True,timeout=None):
        with self._condition:
            if not blocking:
                if self._held or self._waiting:return False
                self._held=True;return True
            self._waiting+=1
            try:
                ready=self._condition.wait_for(lambda:not self._held,timeout=timeout)
                if ready:self._held=True
                return ready
            finally:self._waiting-=1
    def release(self):
        with self._condition:
            if not self._held:raise RuntimeError("Engine gate not held")
            self._held=False
            self._condition.notify_all()

def needs_dispatch(master_queue,video_queue,now=None):
    now=time.time() if now is None else now
    # Interrupted reservations must still be reconciled by their existing dispatch paths.
    if any(i.get("state")=="DISPATCHING" for i in master_queue["items"].values()):return True
    def waiting(q):
        return q.get("running") and any(i.get("state")=="DISPATCHING" or (i.get("state")=="QUEUED" and i.get("retry_at",0)<=now) for i in q["items"].values())
    return bool(waiting(master_queue) or any(waiting(q) for q in video_queue["episodes"].values()))

def fingerprint(st):
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
