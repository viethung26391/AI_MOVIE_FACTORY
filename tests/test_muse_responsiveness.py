import threading,time,unittest
from types import SimpleNamespace
from app import muse_responsiveness as r

class ResponsivenessTests(unittest.TestCase):
    def test_foreground_priority(self):
        gate=r.EngineGate();self.assertTrue(gate.acquire(False))
        result=[];entered=threading.Event();finish=threading.Event()
        def worker():
            entered.set();result.append(gate.acquire(timeout=2))
            if result[-1]:finish.wait(2);gate.release()
        th=threading.Thread(target=worker);th.start();entered.wait(1)
        end=time.monotonic()+1
        while gate._waiting==0 and time.monotonic()<end:time.sleep(.005)
        self.assertEqual(gate._waiting,1)
        gate.release()
        self.assertFalse(gate.acquire(False))
        finish.set();th.join(3);self.assertEqual(result,[True])
        self.assertTrue(gate.acquire(False));gate.release()
    def test_idle_and_retry_due(self):
        m={"running":True,"items":{"a":{"state":"DONE"}}}
        v={"episodes":{"1":{"running":False,"items":{"1":{"state":"QUEUED"}}}}}
        self.assertFalse(r.needs_dispatch(m,v,100))
        m["items"]["a"]={"state":"QUEUED","retry_at":101}
        self.assertFalse(r.needs_dispatch(m,v,100))
        self.assertTrue(r.needs_dispatch(m,v,101))
        m["running"]=False;m["items"]["a"]["state"]="DISPATCHING"
        self.assertTrue(r.needs_dispatch(m,v,100))
    def test_preview_fingerprint_changed(self):
        x=SimpleNamespace(st_dev=1,st_ino=2,st_size=3,st_mtime_ns=4,st_ctime_ns=5)
        a=r.fingerprint(x);x.st_ctime_ns=6;self.assertNotEqual(a,r.fingerprint(x))
if __name__=="__main__":unittest.main()
