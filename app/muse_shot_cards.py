"""Shared scene-card view and read-only recovery of direct Muse video receipts."""
import json, re, os, uuid, time
from . import muse_studio_post as post, muse_master_live as master, muse_direct_connection as direct

INDEX="SHOT_PROGRESS.json"
BINDING=re.compile(r"ep-(\d+)-sc-(\d+)(?:-v(\d+))?\.binding\.json")
TASK=re.compile(r"shot-[0-9a-f]{40}")
TERMINAL={"FAILED","MEDIA_VERIFIED","MULTI_VIDEO_REVIEW"}

def read(root):
    if not (root/INDEX).exists():return {}
    return json.loads(post.inside(root,INDEX,{".json"}).read_text(encoding="utf-8"))

def save(root,index):
    read(root)
    tmp=root/("shot-progress-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(index,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        post.replace_checkpoint(tmp,root/INDEX)
    finally:tmp.unlink(missing_ok=True)

def bindings(root):
    for p in root.glob("ep-*-sc-*.binding.json"):
        m=BINDING.fullmatch(p.name)
        if not m:continue
        try:
            row=json.loads(post.inside(root,p.name,{".json"}).read_text(encoding="utf-8"))
            task=row.get("task")
            if not isinstance(task,str) or not TASK.fullmatch(task):continue
            yield {"episode":int(m[1]),"scene":int(m[2]),"version":int(m[3] or 1),"task":task,"references":row["references"],"whole_episode":row.get("whole_episode") is True}
        except (ValueError,KeyError,OSError,TypeError):continue

def snapshot(root,project,aspect,pilot,*,mode_episode=None,connect=None,whole_episode=False):
    from . import muse_auto_production as auto
    progress=read(root)
    modes=auto.read(root)["episodes"]
    graphs={False:auto.graph(project,connect=False)}
    latest_sources=auto.latest_sources(root)
    by_scene={}
    for b in bindings(root):
        key=(b["episode"],b["scene"])
        by_scene.setdefault(key,[]).append(b)
    sources=post.state(root)["sources"]
    by_task={}
    for source in sources.values():by_task.setdefault(source.get("task"),source)
    # Reuse a Master verification only inside this single snapshot.
    # Every actual submit still re-verifies the selected refs.
    verified={}
    result=[]
    from . import muse_episode_planner as planner
    for e in project["episodes"]:
        ep=e["episodeNumber"]
        full=bool(modes.get(str(ep),{}).get("whole_episode")) if whole_episode is None else whole_episode
        units=e["scenes"]
        if full:
            units=[{"sceneNumber":planner.episode_number(project,ep),"title":e.get("title","Episode"),"durationSeconds":sum(s.get("durationSeconds",10) for s in e["scenes"])}]
        for s in units:
            sc=s["sceneNumber"]
            entries=sorted(by_scene.get((ep,sc),[]),key=lambda b:b["version"])
            required=[];missing=[];blocked=None
            try:
                _,_,_,required=pilot.prepare_spec({"project":project,"aspect":aspect,"episode":ep,"scene":sc,"whole_episode":full})
                for name in required:
                    if name not in verified:
                        try:verified[name]=(name in master.approved_refs(root,[name]),None)
                        except (ValueError,KeyError,OSError) as exc:verified[name]=(False,str(exc)[:180])
                    if verified[name][1] is not None:raise ValueError(verified[name][1])
                missing=[n for n in required if not verified[n][0]]
            except (ValueError,KeyError,OSError) as exc:
                blocked=str(exc)[:180]
            if full:
                readiness={"error":None,"wait":[],"frames":[]}
            else:
                linked=(connect is True) if ep==mode_episode and connect is not None else modes.get(str(ep),{}).get("strict") is True
                if linked not in graphs:graphs[linked]=auto.graph(project,connect=linked)
                readiness=auto.readiness(root,project,ep,sc,linked,g=graphs[linked],sources=latest_sources)
            blocked=blocked or readiness["error"]
            if len(required)+len(readiness["frames"])>10:blocked="More than 10 image references"
            versions=[]
            for b in entries:
                task=b["task"]
                rec=progress.get(task,{})
                source=by_task.get(task)
                receipt=(root/(task+".direct.receipt.json")).exists()
                attempted=(root/(task+".submit.json")).exists()
                phase=("APPROVED" if source.get("approved") else "REJECTED" if source.get("rejected") else "REVIEW_REQUIRED") if source else rec.get("state") or ("PROCESSING" if receipt else "SUBMISSION_UNVERIFIED" if attempted else "PREPARED")
                if source and not source.get("rejected") and not auto.current(root,source,latest_sources):phase="STALE"
                versions.append({"version":b["version"],"task":task,"state":phase,"job":rec.get("job"),"account_id":rec.get("account_id"),"diagnostic_code":rec.get("diagnostic_code"),"failed_at":rec.get("failed_at"),"part_count":rec.get("part_count"),"source":source})
            latest=versions[-1] if versions else None
            acceptance=full and planner.acceptance_exists(root,ep) and (not latest or (latest["state"] in ("PREPARED","SUBMISSION_UNVERIFIED") and latest["version"]==1))
            if acceptance:blocked=blocked or "Có biên nhận nghiệm thu: nhận lại video trước khi tạo mới"
            can_create=not project.get("postOnly") and not blocked and not missing and not readiness["wait"] and (not latest or latest["state"] in ("PREPARED","REJECTED","FAILED"))
            result.append({"episode":ep,"scene":sc,"whole_episode":full,"acceptance_available":bool(acceptance),"title":s["title"],"duration":s.get("durationSeconds",10),"required":required,"missing":missing,"blocked":blocked,"waiting":readiness["wait"],"versions":versions,"can_create":can_create,"next_version":(latest["version"]+1 if latest and latest["state"] in ("REJECTED","FAILED") else latest["version"] if latest else 1)})
    return {"state":"SHOT_REGISTRY","scenes":result}

def pending(root):
    progress=read(root)
    sources={v.get("task") for v in post.state(root)["sources"].values()}
    return [b for b in bindings(root) if b["task"] not in sources and progress.get(b["task"],{}).get("state") not in TERMINAL and (root/(b["task"]+".direct.receipt.json")).is_file()]

def observe(root,b):
    task=b["task"];index=read(root);row=index.setdefault(task,{})
    stage="RECEIPT"
    try:
        rec=json.loads(post.inside(root,task+".direct.receipt.json",{".json"}).read_text(encoding="utf-8"))
        if rec.get("task")!=task or rec.get("kind")!="video":raise ValueError("Receipt mismatch")
        manifest=rec["manifest"]
        if manifest.get("task")!=task or manifest.get("operation")!="video" or manifest.get("size") not in post.ASPECTS:raise ValueError("Manifest mismatch")
        stage="STATUS"
        center=direct.Direct.from_saved("movie")
        status=direct.execute(center,root,manifest,task,"status")
        row["job"]=status.get("job") or rec["job"]
        row["account_id"]=status.get("account_id") or row.get("account_id")
        phase=status["state"]
        row["provider_state"]=phase
        if phase=="failed":
            row["state"]="FAILED";row["diagnostic_code"]=status.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN";row["failed_at"]=time.time()
        elif phase=="completed":
            stage="COLLECT"
            row["state"]="DOWNLOADING";row.pop("diagnostic_code",None);save(root,index)
            result=direct.execute(center,root,manifest,task,"collect")
            if result.get("kind")!="video" or not result.get("decoded"):raise ValueError("Verified video required")
            if type(manifest.get("duration")) is int and (b.get("whole_episode") or manifest["duration"]>10):
                _,_,info=post.verify(root,result["relative_path"],manifest["size"],result["sha256"])
                row["requested_seconds"]=manifest["duration"];row["actual_seconds"]=info["duration_seconds"]
                if abs(info["duration_seconds"]-manifest["duration"])>1:
                    row.update(state="FAILED",diagnostic_code="DURATION_MISMATCH",failed_at=time.time())
                    save(root,index);return
            stage="REGISTER"
            post.register(root,result["relative_path"],manifest["size"],"DIRECT_MUSE_VERIFIED",result["sha256"],task,shot={k:b[k] for k in ("episode","scene","version")})
            row["state"]="MEDIA_VERIFIED"
            if result.get("recovery")=="ORDERED_SEGMENTS":row["part_count"]=len(result["parts"])
        elif phase=="started":row["state"]="PROCESSING"
        else:row["state"]="STATUS_UNKNOWN"
        row.pop("error",None)
        if phase!="failed":row.pop("diagnostic_code",None)
    except Exception as exc:
        from .muse_multi_video import ReviewRequired
        if isinstance(exc,ReviewRequired):
            row.update(state="MULTI_VIDEO_REVIEW",diagnostic_code=exc.code,part_count=exc.count)
            save(root,index);return
        fallback={"RECEIPT":"RECEIPT_UNVERIFIED","STATUS":"STATUS_UNAVAILABLE","COLLECT":"MEDIA_COLLECT_UNVERIFIED","REGISTER":"MEDIA_REGISTER_UNVERIFIED"}[stage]
        row["diagnostic_code"]=direct.diagnostic_code(exc,fallback)
        row["error"]="STATUS_OR_MEDIA_UNVERIFIED"
        row["state"]="RECOVERY_REQUIRED"
    save(root,index)

def finish_submission(root,task,result,error):
    index=read(root);row=index.setdefault(task,{})
    if row.get("state") in TERMINAL:return
    if error is not None:
        row.update(state="SUBMISSION_UNVERIFIED",diagnostic_code=direct.diagnostic_code(error,"SUBMIT_RESPONSE_UNVERIFIED"))
    else:
        phase=result.get("state")
        row.update(job=result.get("job"),account_id=result.get("account_id"),provider_state=phase)
        row["state"]="FAILED" if phase=="failed" else "PROCESSING" if phase in ("started","completed") else "STATUS_UNKNOWN"
        if phase=="failed":
            row.update(diagnostic_code=result.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN",failed_at=time.time())
    save(root,index)
