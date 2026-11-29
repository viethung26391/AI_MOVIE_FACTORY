"""Windows headless GPT2API; same data directory and lock as standalone UI."""
from __future__ import annotations
import os,sys,struct,time
from pathlib import Path
from managed_common import home,write_descriptor,PORT,PROTOCOL,port_busy,read_descriptor,persistent_api_key
from managed_control import Control
from gateway import Engine,Server

def main():
    if os.name!='nt' or sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:raise SystemExit('Windows Python 3.12 x64 required')
    import msvcrt
    root=home();root.mkdir(parents=True,exist_ok=True);desc=root/'managed_connection.dpapi'
    with (root/'instance.lock').open('a+b') as lock:
        if lock.tell()==0:lock.write(b'0');lock.flush()
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('GATEWAY_ALREADY_RUNNING')
        # Do not open database / mark RUNNING jobs UNKNOWN if another service owns port.
        if port_busy():raise SystemExit('PORT_8766_BUSY')
        api_key=persistent_api_key(root)
        engine=Engine(root);server=None;control=None
        try:
            names={}
            for filename,name in [('workflow_v74.zip','V7.4 Auto Cinema'),('workflow_v75.zip','V7.5 Character Planning'),('workflow_v80.zip','V8.0 Cinema Skill Fusion Preview'),('workflow_v81.zip','V8.1 Cinema Intelligence Pro Preview'),('workflow_v82.zip','V8.2 Research Intelligence Preview02'),('workflow_v83.zip','V8.3 Research & Adaptive UI Preview03'),('workflow_v84.zip','V8.4 Cinema Intelligence P3.2'),('workflow_v85.zip','V8.5 Authority & Fact Recovery P3.2.1')]:
                key=engine.install_workflow((Path(__file__).parent/filename).read_bytes());names[key]=name
            control=Control(engine,root,names);server=Server(engine,PORT,control=control,api_key=api_key)
            write_descriptor(desc,{'protocol':PROTOCOL,'port':PORT,'instance':control.instance,'gateway_id':engine.store.identity,'admin_key':control.admin_key,'api_key':server.key})
            print('HUNGPV GPT2API MANAGED READY',flush=True)
            while not control.shutdown.wait(.5):control.observe_halt()
        finally:
            engine.halt('SHUTDOWN');engine.stop.set();engine.cancel.set()
            if control:control.auth_cancel.set()
            if server:server.close()
            engine.thread.join(timeout=10)
            try:
                if control and read_descriptor(desc)['instance']==control.instance:desc.unlink(missing_ok=True)
            except Exception:pass
if __name__=='__main__':
    try:main()
    except Exception as e:print('MANAGED_SERVICE_ERROR: '+type(e).__name__,flush=True);sys.exit(1)
