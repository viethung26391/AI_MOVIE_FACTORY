"""Versioned direct Muse Master lifecycle. Background recovery never submits."""
import json, os, subprocess, uuid
from datetime import datetime, timezone

def now():return datetime.now(timezone.utc).isoformat()
from . import media
from .muse_studio_post import replace_checkpoint

IMAGE_CATEGORIES={"character","expression","outfit","location","prop","vehicle","creature","vfx","style"}
IMAGE_EXT={".png",".jpg",".jpeg",".webp"}

def record_path(root):
    return root/"MASTER_REGISTRY.json"

def read(root):
    p=record_path(root)
    if not p.exists():return {}
    if p.is_symlink() or getattr(p.lstat(),"st_file_attributes",0)&1024:raise ValueError("Unsafe Master registry")
    return json.loads(p.read_text(encoding="utf-8"))

def write(root,rows):
    p=record_path(root);read(root)
    tmp=root/("master-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(rows,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        replace_checkpoint(tmp,p)
    finally:tmp.unlink(missing_ok=True)

def checked_image(root,row,decode=False):
    from .muse_studio_post import inside
    p=inside(root,row["path"],IMAGE_EXT)
    if media.file_sha256(p)!=row["sha256"]:raise ValueError("Master image changed")
    if decode:
        media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(p),"-map","0:v:0","-frames:v","1","-f","null","-"],capture_output=True,check=True,timeout=90)
        if media.file_sha256(p)!=row["sha256"]:raise ValueError("Master changed during verification")
    return p

def approved_refs(root,names):
    rows=read(root);out={}
    for n in names:
        row=rows.get(n)
        if row and row.get("approved") is True:
            checked_image(root,row)
            out[n]=row["path"]
    return out

JOBS="MASTER_JOBS.json"
TERMINAL={"MEDIA_VERIFIED","FAILED"}

def jobs(root):
    p=root/JOBS
    if not p.exists():return {}
    from .muse_studio_post import inside
    return json.loads(inside(root,JOBS,{".json"}).read_text(encoding="utf-8"))

def save_jobs(root,rows):
    jobs(root)
    tmp=root/("master-jobs-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(rows,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        replace_checkpoint(tmp,root/JOBS)
    finally:tmp.unlink(missing_ok=True)

def task_for(project,name,prompt,pilot,version=1,root=None):
    if root is not None:
        from .muse_project_lifecycle import master_identity
        project=master_identity(root,project)
    spec={"project":project,"asset":name,"prompt":prompt}
    if version>1:spec["version"]=version
    return "master-"+pilot.digest(spec)[:40]

def recover_legacy(root,project,assets,pilot):
    current=read(root);index=jobs(root);changed=False
    for a in assets:
        name=a.get("name");prompt=a.get("prompt")
        if not name or not isinstance(prompt,str) or a.get("category") not in IMAGE_CATEGORIES or name in index:continue
        task=task_for(project,name,prompt,pilot,root=root)
        old=current.get(name)
        if old and old.get("task")==task:
            index[name]={"name":name,"task":task,"version":1,"state":"MEDIA_VERIFIED","history":[]}
        elif (root/(task+".submit.json")).exists() or (root/(task+".direct.receipt.json")).exists():
            index[name]={"name":name,"task":task,"version":1,"state":"SUBMIT_ATTEMPTED","history":[]}
        else:continue
        changed=True
    if changed:save_jobs(root,index)
    return index

def observe(root,index,name,pilot,diagnose=False):
    from . import muse_direct_connection as direct
    from .muse_studio_post import inside
    j=index[name];task=j["task"]
    if j["state"] in TERMINAL and not (diagnose and j["state"]=="FAILED"):return
    terminal=j["state"]=="FAILED"
    if terminal and j.get("submission_state")=="NOT_SENT":return
    j["checked_at"]=now()
    if terminal:
        # Historical failure: query only; do not change terminal status or submit.
        try:
            rec=json.loads(inside(root,task+".direct.receipt.json",{".json"}).read_text(encoding="utf-8"))
            if rec.get("task")!=task or rec.get("kind")!="image":raise ValueError("Receipt mismatch")
            status=direct.execute(direct.Direct.from_saved(pilot.TOOL),root,rec["manifest"],task,"status")
            j["last_observed_state"]=status.get("state")
            j["job"]=status.get("job") or rec["job"]
            j["account_id"]=status.get("account_id") or j.get("account_id")
            if status.get("state")=="failed":j["diagnostic_code"]=status.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN"
            else:
                # Contrary newer evidence invalidates permission to regenerate.
                j["state"]="RECOVERY_REQUIRED";j["diagnostic_code"]="STATUS_UNAVAILABLE";j.pop("finished_at",None)
            j.pop("check_error",None)
        except Exception as exc:j["check_error"]=direct.diagnostic_code(exc,"STATUS_UNAVAILABLE")
        save_jobs(root,index);return
    existing=read(root).get(name)
    if existing and existing.get("task")==task:
        try:
            checked_image(root,existing)
            j["state"]="MEDIA_VERIFIED";j.pop("error",None);save_jobs(root,index);return
        except (OSError,ValueError):pass
    receipt_path=task+".direct.receipt.json"
    if not (root/receipt_path).exists():
        j["state"]="SUBMISSION_UNVERIFIED";j["diagnostic_code"]=j.get("diagnostic_code") or "MISSING_PROVIDER_RECEIPT";save_jobs(root,index);return
    try:
        rec=json.loads(inside(root,receipt_path,{".json"}).read_text(encoding="utf-8"))
        if rec.get("task")!=task or rec.get("kind")!="image":raise ValueError("Receipt mismatch")
        center=direct.Direct.from_saved(pilot.TOOL)
        manifest=rec["manifest"]
        status=direct.execute(center,root,manifest,task,"status")
        j["job"]=status.get("job") or rec["job"]
        j["account_id"]=status.get("account_id") or j.get("account_id")
        phase=status["state"]
        j["provider_state"]=phase
        if phase=="failed":
            j["state"]="FAILED";j["diagnostic_code"]=status.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN";j["finished_at"]=now()
        elif phase=="completed":
            j["state"]="DOWNLOADING";save_jobs(root,index)
            result=direct.execute(center,root,manifest,task,"collect")
            if result.get("kind")!="image" or result.get("decoded") is not True:raise ValueError("Verified image required")
            new={"name":name,"task":task,"path":result["relative_path"],"sha256":result["sha256"],"approved":False,"version":j["version"]}
            checked_image(root,new,True)
            rows=read(root);old=rows.get(name)
            if old and old.get("approved") and old["task"]!=task:raise ValueError("Approved Master locked")
            if old and old["task"]==task:
                if old["sha256"]!=new["sha256"]:raise ValueError("Master changed")
                new=old
            elif old:
                # Keep original media files and archived registry metadata.
                history=j.setdefault("history",[])
                if not any(h.get("task")==old["task"] for h in history):history.append(dict(old))
            rows[name]=new;write(root,rows)
            j["state"]="MEDIA_VERIFIED";j["finished_at"]=now();j.pop("diagnostic_code",None)
        elif phase=="started":j["state"]="PROCESSING"
        else:j["state"]="STATUS_UNKNOWN"
        j.pop("error",None)
    except Exception as exc:
        j["diagnostic_code"]=direct.diagnostic_code(exc,"MEDIA_DOWNLOAD_OR_DECODE_UNVERIFIED" if j["state"]=="DOWNLOADING" else "STATUS_UNAVAILABLE")
        # Preserve original attempt. A status/download failure is NOT a failed generation.
        j["error"]="STATUS_OR_MEDIA_UNVERIFIED"
        if j["state"]!="DOWNLOADING":j["state"]="RECOVERY_REQUIRED"
    save_jobs(root,index)

def process(data,root,project,pilot,batch=None):
    action=data["action"];rows=read(root)
    assets=data["project"].get("masterAssets",[])
    index=recover_legacy(root,project,assets,pilot)
    if action=="master_list":return {"state":"MASTER_REGISTRY","masters":rows,"jobs":index}
    name=data.get("asset")
    matches=[a for a in assets if a.get("name")==name]
    if len(matches)!=1:raise ValueError("Master name missing or ambiguous")
    a=matches[0]
    if a.get("category") not in IMAGE_CATEGORIES:raise ValueError("Voice/audio are not image Masters")
    prompt=a.get("prompt")
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>200000:raise ValueError("Invalid Master prompt")
    row=rows.get(name);j=index.get(name)
    if action in ("master_approve","master_regenerate") and "expected_task" in data:
        if not j or j["task"]!=data["expected_task"]:
            raise ValueError("Master version changed; review current image again")
    if action=="master_approve" and "expected_sha256" in data:
        if not row or row["sha256"]!=data["expected_sha256"]:
            raise ValueError("Master image changed; review current image again")
    if action=="master_approve":
        if not row or not j or j["state"]!="MEDIA_VERIFIED" or row.get("task")!=j["task"] or data.get("review") is not True:
            raise ValueError("Collect and review latest image first")
        checked_image(root,row,True);row["approved"]=True;write(root,rows)
        return {"state":"MASTER_APPROVED","master":row,"job":j}
    if action in ("master_status","master_collect"):
        if not j:raise ValueError("No submitted Master")
        observe(root,index,name,pilot,diagnose=True)
        row=read(root).get(name)
        if row and row["task"]==j["task"] and j["state"]=="MEDIA_VERIFIED":
            return {"state":"MASTER_APPROVED" if row["approved"] else "MASTER_REVIEW_REQUIRED","master":row,"job":j}
        return {"state":j["state"],"job":j}
    if action=="master_prepare":
        return {"state":"MANIFEST_READY","task":j["task"] if j else task_for(project,name,prompt,pilot,root=root)}
    if action not in ("master_submit","master_regenerate"):raise ValueError("Unknown Master action")
    if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
    if row and row.get("approved"):raise ValueError("Approved Master is locked; do not replace references already used")
    if action=="master_submit":
        if j or row:raise ValueError("Master already has a task; recover or explicitly regenerate")
        version=1;history=[]
    else:
        if not j or j["state"] not in TERMINAL:raise ValueError("Only a verified image or provider-confirmed failure can be regenerated")
        version=j["version"]+1
        if version>99:raise ValueError("Master version limit")
        history=list(j.get("history",[]))
        if row and not any(h.get("task")==row["task"] for h in history):history.append(dict(row))
        if j["state"]=="FAILED":history.append({k:j[k] for k in ("task","version","state","diagnostic_code","submission_state","job","account_id","finished_at") if k in j})
    task=task_for(project,name,prompt,pilot,version,root=root)
    Direct,make_manifest,execute=pilot.load_sdk()
    aspect=data.get("aspect","16:9")
    if aspect not in ("9:16","16:9"):raise ValueError("Tỷ lệ ảnh Master không hợp lệ")
    manifest=make_manifest(pilot.TOOL,project,root,task,"image",prompt,[],size=aspect)
    center=Direct.from_saved(pilot.TOOL)
    capability=center.discover()["providers"]["muse"]
    if capability.get("state")!="MODELS_REACHABLE":
        from . import muse_direct_connection as direct
        reason=capability.get("reason")
        code=reason if reason in ("HTTP_401","HTTP_403","HTTP_404","HTTP_429","HTTP_500","HTTP_502","HTTP_503","HTTP_504","MUSE_MODEL_IDENTITY_NOT_VERIFIED") else ("PREFLIGHT_UNREACHABLE" if capability.get("state")=="UNREACHABLE" else "PREFLIGHT_NOT_READY")
        raise direct.DiagnosticError(code)
    from .muse_project_lifecycle import archived_attempt
    if archived_attempt(root,task):raise ValueError("Nhiệm vụ đã gửi ở bản lưu cũ. Làm lại toàn bộ phim để cấp mã mới.")
    if (root/(task+".submit.json")).exists() or (root/(task+".direct.receipt.json")).exists():
        raise ValueError("Task already attempted; no duplicate submission")
    j={"name":name,"task":task,"version":version,"state":"SUBMIT_ATTEMPTED","history":history,"started_at":now(),"aspect":aspect}
    index[name]=j;save_jobs(root,index)
    pilot.save_new(root/(task+".submit.json"),{"task":task,"state":"SUBMIT_ATTEMPTED"})
    if batch is not None:
        try:
            batch.reserve(center,root,manifest,task,execute,lambda result,error:finish_submission(root,name,task,result,error))
            return {"state":"SUBMIT_ATTEMPTED","job":j}
        except Exception:
            # Batch.reserve has not executed any HTTP request. Keep the immutable
            # attempt marker, record positive no-send evidence, allocate a fresh version on retry.
            index=jobs(root);j=index[name]
            j.update(state="FAILED",submission_state="NOT_SENT",diagnostic_code="LOCAL_RESERVATION_FAILED",finished_at=now())
            save_jobs(root,index)
            return {"state":j["state"],"job":j}
    try:result=execute(center,root,manifest,task,action="submit",allow_generation=True)
    except Exception as exc:return finish_submission(root,name,task,None,exc)
    return finish_submission(root,name,task,result,None)

def finish_submission(root,name,task,result,error):
    from . import muse_direct_connection as direct
    index=jobs(root);j=index.get(name)
    if not j or j.get("task")!=task:raise ValueError("Submission checkpoint changed")
    if j["state"] in TERMINAL or j["state"]=="DOWNLOADING":
        return {"state":j["state"],"job":j}
    if error is not None:
        # Do not overwrite newer read-only status evidence, if any.
        if j.get("provider_state") not in ("started","completed","failed"):
            j["diagnostic_code"]=direct.diagnostic_code(error,"SUBMIT_RESPONSE_UNVERIFIED")
            j["state"]="SUBMISSION_UNVERIFIED"
            j["error"]="SUBMISSION_NOT_VERIFIED_NO_RESEND"
    else:
        j["job"]=result.get("job") or j.get("job")
        j["account_id"]=result.get("account_id") or j.get("account_id")
        j["provider_state"]=result.get("state")
        j["state"]="FAILED" if result.get("state")=="failed" else "PROCESSING"
        j.pop("error",None);j.pop("diagnostic_code",None)
        if j["state"]=="FAILED":
            j["diagnostic_code"]=result.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN"
            j["finished_at"]=now()
    save_jobs(root,index)
    return {"state":j["state"],"job":j}
