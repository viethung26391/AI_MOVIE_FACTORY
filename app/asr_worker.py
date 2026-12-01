"""Isolate local Whisper in a reusable child process. No paid operations in child.
The parent bounds each request and terminates only its own child on failure.
"""
import multiprocessing as mp
import time


def _serve(conn):
    # The spawned process inherits the parent's selected home. Validate a
    # managed layout before importing the media/ASR implementation.
    from pathlib import Path
    from .workspace_paths import configure_launch
    configure_launch(Path(__file__).resolve().parents[1])
    from .dialogue_r7 import analyze_video
    try:
        while True:
            item=conn.recv()
            if item is None:return
            try:conn.send((True,analyze_video(*item)))
            except Exception as exc:conn.send((False,type(exc).__name__+': '+str(exc)[:300]))
    except (EOFError,BrokenPipeError):pass
    finally:conn.close()


class ASRWorker:
    def __init__(self,timeout=300):self.timeout=timeout;self.process=None;self.conn=None
    def start(self):
        ctx=mp.get_context('spawn')
        parent,child=ctx.Pipe()
        process=ctx.Process(target=_serve,args=(child,),daemon=True)
        try:
            process.start()
        except BaseException as exc:
            parent.close()
            # A failed CreateProcess has no joinable child. Do not mask the
            # original exception by joining an unstarted process.
            if process.pid is None:
                process.close()
            else:
                self.conn,self.process=parent,process
                self.close()
            if isinstance(exc,Exception):
                raise RuntimeError("ASR_WORKER_START_FAILED") from exc
            raise
        finally:
            child.close()
        self.conn,self.process=parent,process
    def close(self):
        if self.conn:
            self.conn.close();self.conn=None
        if self.process:
            process,self.process=self.process,None
            if process.pid is not None:
                process.join(.2)
                if process.is_alive():process.terminate();process.join(3)
                if process.is_alive():process.kill();process.join(3)
            process.close()
    def analyze(self,shot,model,stop=None):
        try:
            if not self.process or not self.process.is_alive():self.close();self.start()
            self.conn.send((dict(shot),model));deadline=time.monotonic()+self.timeout
            while time.monotonic()<deadline:
                if stop and stop.is_set():raise RuntimeError('Audio QC tạm dừng an toàn')
                if self.conn.poll(.25):
                    try:ok,data=self.conn.recv()
                    except (EOFError,BrokenPipeError) as exc:raise RuntimeError('Worker Audio QC đã thoát') from exc
                    if not ok:raise RuntimeError(data)
                    return data
                if not self.process.is_alive():raise RuntimeError('Worker Audio QC đã thoát')
            raise TimeoutError('Audio QC quá thời gian; đã cách ly worker')
        except BaseException:
            self.close();raise
