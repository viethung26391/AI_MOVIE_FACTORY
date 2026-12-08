"""Shared Muse queue diagnostics. No generation, no credential or prompt output."""
import argparse, json, re
from pathlib import Path

READY={"READY","IDLE","AVAILABLE","ACTIVE","SESSION_OK_RECORDED"}

def flag(v):
    if type(v) is bool:return v
    if isinstance(v,str) and v.strip().lower() in ("true","false"):return v.strip().lower()=="true"
    return None

def cooldown(v):
    if isinstance(v,str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",v.strip()):
        v=float(v)
    return v if type(v) in (int,float) and 0<=v<=864000 else None

def account_reason(a):
    if a.get("busy") is True:return "BUSY"
    if a.get("job_id"):return "JOB_PRESENT"
    if a.get("job_field_invalid"):return "JOB_ID_UNKNOWN"
    if a.get("busy") is not False:return "BUSY_UNKNOWN"
    if str(a.get("state","")).upper() not in READY:return "STATE_NOT_READY"
    cd=a.get("cooldown_remaining_sec")
    if cd is not None and cd>0:return "COOLDOWN"
    if a.get("eligible") is False:return "PROVIDER_INELIGIBLE"
    if cd==0 or a.get("eligible") is True:return "READY"
    return "COOLDOWN_UNKNOWN"

def load_summary(base):
    from . import muse_master_live as master, muse_shot_cards as shots, muse_studio_post as post, muse_master_queue as mq, muse_auto_production as auto
    from . import muse_project_lifecycle as lifecycle
    active=0;uncertain=0;collecting=0;queued=0;paused=0;errors=0;projects=[]
    for root in sorted(base.glob("muse-direct-*")):
        try:
            if not root.is_dir() or root.is_symlink() or root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:continue
            if lifecycle.pending(base,root.name) or lifecycle.deleted(root):continue
            a=u=c=0
            for j in master.jobs(root).values():
                if j.get("state") in master.TERMINAL:continue
                if j.get("provider_state")=="completed" or j.get("state")=="DOWNLOADING":c+=1;continue
                t=j.get("task")
                if isinstance(t,str) and re.fullmatch(r"master-[0-9a-f]{40}",t) and (root/(t+".direct.receipt.json")).is_file():a+=1
                else:u+=1
            progress=shots.read(root)
            completed={v.get("task") for v in post.state(root)["sources"].values()}
            for b in shots.bindings(root):
                t=b["task"];phase=progress.get(t,{}).get("state")
                if t in completed or phase in shots.TERMINAL:continue
                if phase=="DOWNLOADING":c+=1;continue
                if (root/(t+".direct.receipt.json")).is_file():a+=1
                elif (root/(t+".submit.json")).is_file():u+=1
            m=mq.read(root);v=auto.read(root)
            q=sum(i.get("state")=="QUEUED" for i in m["items"].values())
            vq=sum(i.get("state")=="QUEUED" for ep in v["episodes"].values() for i in ep["items"].values())
            running=(q if m.get("running") else 0)+sum(sum(i.get("state")=="QUEUED" for i in ep["items"].values()) for ep in v["episodes"].values() if ep.get("running"))
            queued+=running;paused+=q+vq-running;active+=a;uncertain+=u;collecting+=c
            if a+u+c+q+vq:projects.append({"project_id":root.name,"active":a,"uncertain":u,"collecting":c,"master_queued":q,"video_queued":vq,"running_queued":running})
        except Exception:errors+=1
    return {"local_active":active,"uncertain":uncertain,"collecting":collecting,"queued":queued,"paused":paused,"scan_errors":errors,"projects":projects}

def metrics(pool,summary):
    rows=pool.get("accounts") or []
    reasons={};details=[]
    for a in rows:
        why=account_reason(a);reasons[why]=reasons.get(why,0)+1
        details.append({"account_id":a.get("account_id"),"reason":why})
    observed=pool.get("state")=="OBSERVED" and bool(rows)
    free=reasons.get("READY",0) if observed else None
    busy=sum(a.get("busy") is True or bool(a.get("job_id")) for a in rows)
    active=summary["local_active"]
    # Missing-receipt attempts remain locked individually. A verified gateway pool
    # is the source of truth for occupied slots; old ambiguous local markers are
    # reported separately, not counted as confirmed running jobs.
    cap=min(free,max(0,15-max(active,busy))) if observed and not summary.get("scan_errors") else 0
    if summary.get("scan_errors"):reason="LOCAL_SCAN_ERROR"
    elif not observed:reason="WAITING_VERIFIED_POOL"
    elif cap:reason="READY"
    elif max(active,busy)>=15:reason="LOCAL_CHECKPOINT_LIMIT"
    elif reasons.get("BUSY_UNKNOWN",0) or reasons.get("COOLDOWN_UNKNOWN",0) or reasons.get("JOB_ID_UNKNOWN",0):reason="POOL_FIELDS_UNVERIFIED"
    else:reason="NO_ELIGIBLE_IDLE_ACCOUNT"
    return {"pool_state":pool.get("state"),"pool_reason":pool.get("reason"),"accounts":len(rows),"free":free,"busy":busy,"local_active":active,"uncertain":summary.get("uncertain",0),"collecting":summary.get("collecting",0),"queued":summary.get("queued",0),"paused":summary.get("paused",0),"scan_errors":summary.get("scan_errors",0),"capacity":cap,"reason":reason,"reasons":reasons,"account_reasons":details}

def main():
    from . import muse_direct_connection as direct
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True);args=ap.parse_args()
    base=Path(args.root).resolve()
    direct.init_store(base.parent/"CONFIG")
    pool=direct.pool_snapshot();summary=load_summary(base)
    print(json.dumps({"preflight":direct.preflight().get("state"),"capacity":metrics(pool,summary),"projects":summary["projects"]},ensure_ascii=True,indent=2))
if __name__=="__main__":main()
