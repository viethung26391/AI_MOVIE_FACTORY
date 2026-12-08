"""Persistent Master queue. Shares the observed Muse capacity with video jobs.
Only explicit user-authorized items are dispatched; never resend ambiguous attempts.
"""
import json, os, uuid, time
from . import muse_master_live as m, muse_studio_post as post
QUEUE="MASTER_QUEUE.json"
def read(root):
    if not (root/QUEUE).exists():return {"running":False,"items":{}}
    return json.loads(post.inside(root,QUEUE,{".json"}).read_text(encoding="utf-8"))
def write(root,d):
    read(root)
    tmp=root/("master-queue-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(d,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        post.replace_checkpoint(tmp,root/QUEUE)
    finally:tmp.unlink(missing_ok=True)

def view(root):
    d=read(root);return {"running":bool(d.get("running")),"items":d["items"]}

def overlay(root,jobs):
    out=dict(jobs)
    for name,q in read(root)["items"].items():
        if name in out:out[name]={**out[name],"retry_count":q.get("retry_count",0),"retry_at":q.get("retry_at",0),"last_failure":q.get("last_failure")}
        if q["state"] in ("QUEUED","DISPATCHING","UNVERIFIED","BLOCKED"):
            old=out.get(name,{})
            out[name]={**old,"name":name,"state":{"QUEUED":"QUEUED","DISPATCHING":"QUEUED","UNVERIFIED":"SUBMISSION_UNVERIFIED","BLOCKED":"QUEUE_BLOCKED"}[q["state"]],
                       "queued_at":q["queued_at"],"retry_count":q.get("retry_count",0),"retry_at":q.get("retry_at",0),"last_failure":q.get("last_failure"),"queue_action":q["action"],"queue_error":q.get("error"),"task":q.get("expected_task")}
    return out

def enqueue(root,p,aspect,data,pilot):
    if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
    name=data.get("asset");action=data["action"]
    if action not in ("master_submit","master_regenerate"):raise ValueError("Invalid queue action")
    assets=[a for a in p.get("masterAssets",[]) if a.get("name")==name]
    if len(assets)!=1 or assets[0].get("category") not in m.IMAGE_CATEGORIES:raise ValueError("Master không hợp lệ")
    prompt=assets[0].get("prompt")
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>200000:raise ValueError("Prompt Master không hợp lệ")
    index=m.recover_legacy(root,root.name,p.get("masterAssets",[]),pilot)
    j=index.get(name);row=m.read(root).get(name)
    d=read(root);old=d["items"].get(name)
    if old and old["state"] in ("QUEUED","DISPATCHING","UNVERIFIED"):raise ValueError("Master đã có trong hàng đợi hoặc chưa xác minh gửi")
    if row and row.get("approved"):raise ValueError("Master đã khóa")
    if action=="master_submit" and (j or row):raise ValueError("Master đã có nhiệm vụ")
    if action=="master_regenerate" and (not j or j["state"] not in m.TERMINAL or data.get("expected_task")!=j["task"]):raise ValueError("Chỉ tạo lại nhiệm vụ đã xác minh")
    d.update(project=p,aspect=aspect,running=True)
    d["items"][name]={"action":action,"state":"QUEUED","expected_task":j["task"] if j else None,"queued_at":m.now()}
    write(root,d)
    return {"state":"QUEUED","job":overlay(root,index)[name]}

def control(root,action):
    d=read(root)
    if action=="master_queue_pause":d["running"]=False
    elif action=="master_queue_resume":d["running"]=True
    elif action=="master_queue_cancel_waiting":
        # Only cancel never-dispatched entries; don't touch attempts or media.
        d["running"]=False
        jobs=m.jobs(root)
        for name,q in list(d["items"].items()):
            if q.get("state")=="QUEUED" and (jobs.get(name) or {}).get("task")==q.get("expected_task"):
                del d["items"][name]
    else:raise ValueError("Unknown queue control")
    write(root,d);return {"state":"MASTER_QUEUE_UPDATED","queue":view(root)}

PRECHECK_RETRY_CODES={"CONNECTION","TIMEOUT","NO_AVAILABLE_ACCOUNT","RATE_LIMIT","HTTP_408","HTTP_429","HTTP_500","HTTP_502","HTTP_503","HTTP_504","PREFLIGHT_UNREACHABLE"}

def reconcile(root,pilot):
    from . import muse_auto_production as auto
    d=read(root);p=d.get("project");aspect=d.get("aspect")
    if not d.get("running") or not p or aspect not in post.ASPECTS or root.name!="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]:return
    index=m.jobs(root);rows=m.read(root);changed=False
    for name,q in d["items"].items():
        phase=q.get("state");j=index.get(name)
        if rows.get(name,{}).get("approved"):continue
        if phase=="BLOCKED":
            # The dispatch catch established no new attempt checkpoint. Retain the original intent.
            if (j or {}).get("task")==q.get("expected_task") and q.get("error") in PRECHECK_RETRY_CODES and q.get("retry_count",0)<auto.RETRY_LIMIT:
                q.update(state="QUEUED",retry_count=q.get("retry_count",0)+1,retry_at=time.time()+15,last_failure=q["error"]);q.pop("error",None);changed=True
            continue
        if phase not in ("SENT","UNVERIFIED","FAILED"):continue
        if not j or j.get("task")==q.get("expected_task"):continue
        if j.get("state")=="MEDIA_VERIFIED":q["state"]="DONE";changed=True
        elif j.get("state")=="SUBMISSION_UNVERIFIED" and phase!="UNVERIFIED":q["state"]="UNVERIFIED";changed=True
        elif j.get("state") in ("PROCESSING","DOWNLOADING","RECOVERY_REQUIRED","STATUS_UNKNOWN") and phase=="UNVERIFIED":q["state"]="SENT";changed=True
        elif j.get("state")=="FAILED":
            n=q.get("retry_count",0)
            # A known local no-send failure is safe to regenerate. Unknown submission is not.
            local_no_send=j.get("submission_state")=="NOT_SENT" and j.get("diagnostic_code")=="LOCAL_RESERVATION_FAILED"
            if (auto.retryable(j) or local_no_send) and n<auto.RETRY_LIMIT and not rows.get(name,{}).get("approved"):
                q.update(action="master_regenerate",state="QUEUED",expected_task=j["task"],retry_count=n+1,retry_at=time.time()+15,queued_at=m.now(),last_failure=j.get("diagnostic_code"))
            else:
                failure=j.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN"
                if phase=="FAILED" and q.get("last_failure")==failure:continue
                q.update(state="FAILED",last_failure=failure)
            changed=True
    if changed:write(root,d)

def dispatch(root,pilot,capacity,batch=None):
    """One submit per worker pass. Return True if a capacity slot was consumed."""
    from . import muse_direct_connection as direct
    d=read(root);p=d.get("project");aspect=d.get("aspect")
    if not p or aspect not in post.ASPECTS or root.name!="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]:return False
    for name,q in d["items"].items():
        if q["state"]!="DISPATCHING":continue
        # Crash recovery: only a newly recorded task counts as a dispatch.
        j=m.jobs(root).get(name)
        if j and j.get("task")!=q.get("expected_task"):q["state"]="SENT"
        else:q["state"]="UNVERIFIED";q["error"]="DISPATCH_CHECKPOINT_UNVERIFIED"
        write(root,d)
    if capacity<1 or not d.get("running"):return False
    for name,q in d["items"].items():
        if q["state"]!="QUEUED" or q.get("retry_at",0)>time.time():continue
        q["state"]="DISPATCHING";write(root,d)
        try:
            data={"action":q["action"],"project":p,"aspect":aspect,"asset":name,"approve":True}
            if q["action"]=="master_regenerate":data["expected_task"]=q["expected_task"]
            m.process(data,root,root.name,pilot,batch=batch)
            q["state"]="SENT"
        except Exception as exc:
            j=m.jobs(root).get(name)
            if j and j.get("task")!=q.get("expected_task"):q["state"]="SENT"
            else:
                # No new task checkpoint: this is a local/preflight refusal, not a retry.
                q["state"]="BLOCKED";q["error"]=direct.diagnostic_code(exc,"QUEUE_PRECHECK_FAILED")
        write(root,d);return True
    return False

def audit(base):
    """Read-only queue evidence, no prompts, tokens or provider requests."""
    from . import muse_project_lifecycle as lifecycle
    out=[]
    for root in sorted(base.glob("muse-direct-*")):
        if not root.is_dir() or root.is_symlink() or root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:continue
        if lifecycle.pending(base,root.name) or lifecycle.deleted(root):continue
        try:
            d=read(root);index=m.jobs(root);rows=m.read(root);items=[]
            for name in sorted(set(index)|set(d["items"])):
                j=index.get(name,{});q=d["items"].get(name,{})
                task=j.get("task")
                import re
                valid=isinstance(task,str) and bool(re.fullmatch(r"master-[0-9a-f]{40}",task))
                marker=bool(valid and (root/(task+".submit.json")).is_file())
                receipt=bool(valid and (root/(task+".direct.receipt.json")).is_file())
                state=j.get("state")
                if state=="MEDIA_VERIFIED" and q.get("state") not in ("QUEUED","DISPATCHING","BLOCKED"):continue
                items.append({"master":name,"queue_state":q.get("state"),"job_state":state,"task":task if valid else None,
                    "attempt_marker":marker,"provider_receipt":receipt,"provider_job":bool(j.get("job")),
                    "submission_state":j.get("submission_state"),"diagnostic":q.get("error") or j.get("diagnostic_code") or q.get("last_failure"),
                    "retry_count":q.get("retry_count",0),"retry_wait_seconds":max(0,round(q.get("retry_at",0)-time.time())),
                    "approved":bool(rows.get(name,{}).get("approved"))})
            if items:out.append({"project_id":root.name,"running":bool(d.get("running")),"items":items})
        except Exception as exc:out.append({"project_id":root.name,"audit_error":type(exc).__name__})
    return out

if __name__=="__main__":
    import argparse
    from pathlib import Path
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True);args=ap.parse_args()
    print(json.dumps({"generation_sent":False,"projects":audit(Path(args.root).resolve())},ensure_ascii=True,indent=2))
