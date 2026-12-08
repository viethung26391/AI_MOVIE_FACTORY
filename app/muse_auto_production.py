"""Persistent production queue and continuity resolution. Never guess an unresolved scene ID."""
import json, os, re, uuid
from . import muse_studio_post as post, media
QUEUE="PRODUCTION_QUEUE.json"
def read(root):
    if not (root/QUEUE).exists():return {"episodes":{}}
    return json.loads(post.inside(root,QUEUE,{".json"}).read_text(encoding="utf-8"))
def write(root,d):
    read(root)
    tmp=root/("queue-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(d,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        post.replace_checkpoint(tmp,root/QUEUE)
    finally:tmp.unlink(missing_ok=True)
def key(ep,sc):return (ep,sc)
def scene_map(p):
    return {(e["episodeNumber"],s["sceneNumber"]):s for e in p["episodes"] for s in e["scenes"]}
def resolve(p,ep,ref):
    if not isinstance(ref,str):raise ValueError("Invalid scene reference")
    m=scene_map(p);ref=ref.strip().upper()
    found=[]
    for (e,n),s in m.items():
        ids={str(s.get("sceneId","")).upper(),f"EP{e:04d}_SC{n:03d}",f"EP{e}_S{n}",f"EP{e:02d}_SC{n:02d}",f"EP{e:03d}_SC{n:03d}"}
        if e==ep:ids.update({f"S{n:02d}",f"S{n:03d}",f"SC{n:03d}",f"SC{n:02d}",f"S{n}",f"SCENE_{n:03d}",f"SCENE_{n:02d}",f"SHOT_{n:03d}",f"SHOT_{n:02d}"})
        if ref and ref in ids:found.append((e,n))
    if len(found)!=1:raise ValueError("Unresolved scene reference: "+ref[:100])
    return found[0]
def frame_ref(p,ep,ref):
    if not isinstance(ref,str):raise ValueError("Invalid frame reference")
    m=re.fullmatch(r"(.+?)[._:\-](LAST_FRAME|END_FRAME|FIRST_FRAME|START_FRAME|END|START|LAST|FIRST)",ref.strip(),re.I)
    if not m:raise ValueError("Unresolved frame reference: "+ref[:100])
    return resolve(p,ep,m[1]),("last" if m[2].upper() in ("LAST_FRAME","END_FRAME","END","LAST") else "first")
def graph(p, *, connect=True):
    # Independent production uses the JSON creative prompt, not its scheduling hints.
    # Never mutate the project: its digest and existing receipts remain authoritative.
    if not connect:
        return {k:{"deps":[],"frames":[],"error":None} for k in scene_map(p)}
    result={}
    for k,s in scene_map(p).items():
        try:
            ep,sc=k
            mode=str(s.get("continuityMode","INDEPENDENT")).upper()
            generation=str(s.get("generationMode","")).upper()
            if mode=="EXTEND" or generation in ("EXTEND","VIDEO_EXTEND"):raise ValueError("Native EXTEND not verified")
            deps=s.get("dependencies") or []
            if not isinstance(deps,list):raise ValueError("Invalid dependencies")
            links=list(dict.fromkeys(resolve(p,ep,v) for v in deps))
            frames=[]
            for field in ("startFrameReference","endFrameReference"):
                ref=s.get(field)
                if not ref or str(ref).upper() in ("NONE","NULL"):continue
                # A self LAST_FRAME label declares an output checkpoint, not a target image.
                if field=="endFrameReference":
                    dep,which=frame_ref(p,ep,ref)
                    if dep==k and which=="last":continue
                    raise ValueError("Explicit end-frame target not supported by Muse client")
                if str(ref).upper() in ("PREVIOUS_SCENE_LAST_FRAME","PREVIOUS_SCENE_END_FRAME","PREVIOUS_LAST_FRAME","PREVIOUS_END_FRAME"):
                    earlier=[x for x in scene_map(p) if x[0]==ep and x[1]<sc]
                    if not earlier:raise ValueError("Previous frame has no predecessor")
                    dep,which=max(earlier),"last"
                else:dep,which=frame_ref(p,ep,ref)
                frames.append((dep,which))
                if dep not in links:links.append(dep)
            if mode=="CONTINUOUS" and not frames:
                if len(links)==1:dep=links[0]
                elif not links:
                    earlier=[x for x in scene_map(p) if x[0]==ep and x[1]<sc]
                    if not earlier:raise ValueError("Continuous shot has no predecessor")
                    dep=max(earlier);links.append(dep)
                else:raise ValueError("Continuous shot has ambiguous predecessor")
                frames.append((dep,"last"))
            if k in links:raise ValueError("Self dependency")
            result[k]={"deps":links,"frames":frames,"error":None}
        except (ValueError,KeyError,TypeError) as exc:result[k]={"deps":[],"frames":[],"error":str(exc)}
    def visit(k,stack,done):
        if k in stack:raise ValueError("Circular scene dependency")
        if k in done:return
        stack.add(k)
        for d in result[k]["deps"]:visit(d,stack,done)
        stack.remove(k);done.add(k)
    for k in result:
        try:visit(k,set(),set())
        except ValueError as exc:result[k]["error"]=str(exc)
    return result
def latest_sources(root):
    sources={}
    for v in post.state(root)["sources"].values():
        s=v.get("shot")
        if not s:continue
        k=(s["episode"],s["scene"])
        if k not in sources or s["version"]>sources[k]["shot"]["version"]:sources[k]=v
    return sources
def lineage(root,task):
    p=root/(task+".lineage.json")
    if not p.exists():return []
    return json.loads(post.inside(root,p.name,{".json"}).read_text(encoding="utf-8"))
def current(root,row,sources,seen=None):
    if not row or row.get("rejected"):return False
    seen=set() if seen is None else set(seen)
    task=row.get("task")
    if not task:return False
    if task in seen:return False
    seen.add(task)
    for d in lineage(root,task):
        src=sources.get((d["episode"],d["scene"]))
        if not src or src["id"]!=d["id"] or src.get("task")!=d["task"] or not current(root,src,sources,seen):return False
    return True
def readiness(root,p,ep,sc,strict=False,*,g=None,sources=None,connect=True):
    g=graph(p,connect=connect) if g is None else g
    spec=g[(ep,sc)]
    if spec["error"]:return {"error":spec["error"],"wait":[],"lineage":[],"frames":[]}
    sources=latest_sources(root) if sources is None else sources
    wait=[];proof=[]
    for dep in spec["deps"]:
        src=sources.get(dep)
        if not current(root,src,sources) or (strict and not src.get("approved")):
            wait.append(f"EP{dep[0]} S{dep[1]:02d}")
        else:proof.append({"episode":dep[0],"scene":dep[1],"id":src["id"],"task":src["task"]})
    return {"error":None,"wait":wait,"lineage":proof,"frames":spec["frames"]}
def frame(root,aspect,src,which):
    p,h,_=post.verify(root,src["path"],aspect,src["id"])
    name=f"frame-{h}-{which}.png";dest=root/name
    evidence=root/(name+".json")
    if evidence.exists():
        r=json.loads(post.inside(root,evidence.name,{".json"}).read_text(encoding="utf-8"))
        if r.get("source")!=h or r.get("sha256")!=media.file_sha256(post.inside(root,name,{".png"})):raise ValueError("Frame checkpoint changed")
        return name
    if dest.exists():raise ValueError("Unverified existing frame")
    temp=root/("frame-"+uuid.uuid4().hex+".png")
    try:
        cmd=[media._tool("ffmpeg"),"-nostdin","-v","error","-i",str(p)]
        if which=="last":cmd+=["-vf","reverse"]
        cmd+=["-frames:v","1",str(temp)]
        media.quiet_run(cmd,capture_output=True,check=True,timeout=120)
        if media.file_sha256(p)!=h:raise ValueError("Source changed during frame extraction")
        digest=media.file_sha256(temp)
        os.replace(temp,dest)
        with evidence.open("x",encoding="utf-8") as f:json.dump({"source":h,"sha256":digest},f);f.flush();os.fsync(f.fileno())
        return name
    finally:temp.unlink(missing_ok=True)
def references(root,p,aspect,ep,sc,strict=False,*,connect=True):
    if not connect:return {},[]
    sources=latest_sources(root)
    r=readiness(root,p,ep,sc,strict,sources=sources,connect=connect)
    if r["error"] or r["wait"]:raise ValueError(r["error"] or "Waiting for "+", ".join(r["wait"]))
    for proof in r["lineage"]:
        src=sources[(proof["episode"],proof["scene"])]
        post.verify(root,src["path"],aspect,proof["id"])
    refs={}
    for dep,which in r["frames"]:
        refs[f"CONTINUITY_EP{dep[0]}_S{dep[1]}_{which.upper()}_FRAME"]=frame(root,aspect,sources[dep],which)
    return refs,r["lineage"]
def dispatch_capacity(pool,active):
    """Count only gateway-observed idle eligible accounts. Recorded session is not a live generation guarantee."""
    ready={"READY","IDLE","AVAILABLE","ACTIVE","SESSION_OK_RECORDED"}
    active=max(0,active)
    accounts=pool.get("accounts") or []
    if pool.get("state")=="OBSERVED" and accounts:
        free=sum(a.get("busy") is False and str(a.get("state","")).upper() in ready
                 and a.get("cooldown_remaining_sec")==0 and not a.get("job_id") for a in accounts)
        capacity=min(free,max(0,15-active))
        reason="READY" if capacity else ("NO_ELIGIBLE_IDLE_ACCOUNT" if not free else "LOCAL_CHECKPOINT_LIMIT")
        return {"pool_state":"OBSERVED","accounts":len(accounts),"free":free,"local_active":active,"capacity":capacity,"reason":reason}
    capacity=max(0,1-active)
    return {"pool_state":pool.get("state","UNKNOWN"),"accounts":len(accounts),"free":None,"local_active":active,"capacity":capacity,"reason":"CONSERVATIVE_SINGLE_SLOT" if capacity else "LOCAL_CHECKPOINT_LIMIT"}

def queue_view(root,ep,whole_episode=False,*,modes=None):
    q=(read(root)["episodes"] if modes is None else modes).get(str(ep),{})
    if whole_episode and not q.get("whole_episode"):q={}
    items=q.get("items",{})
    if whole_episode:items={k:v for k,v in items.items() if k==str(q.get("unit"))}
    return {"running":bool(q.get("running")),"strict":False if whole_episode else bool(q.get("strict")),"items":items,"whole_episode":bool(q.get("whole_episode"))}

def pause_legacy(root):
    # Preserve all receipts and media; never resume obsolete 10s submissions on upgrade.
    d=read(root);changed=False
    for q in d["episodes"].values():
        if q.get("whole_episode"):continue
        if q.get("running"):q["running"]=False;changed=True
    if changed:write(root,d)

def queue_episodes(root,p,aspect,data,rows):
    if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
    selected=data.get("episodes")
    known={r["episode"]:r for r in rows}
    if not isinstance(selected,list) or not selected or len(selected)>10000 or any(type(n) is not int or n not in known for n in selected):raise ValueError("Select valid episodes")
    d=read(root);d["project"]=p;d["aspect"]=aspect
    added=[];skipped=[]
    for ep in dict.fromkeys(selected):
        r=known[ep];q=d["episodes"].setdefault(str(ep),{"items":{}})
        if not q.get("whole_episode"):
            # Retain legacy checkpoint items for audit but do not submit them.
            for item in q["items"].values():
                if item.get("state")=="QUEUED":item["state"]="SKIPPED_LEGACY"
            q.update(whole_episode=True,strict=False,running=False)
        q["unit"]=r["scene"]
        v=r["versions"][-1] if r["versions"] else None
        phase=v["state"] if v else "NEW"
        old=q["items"].get(str(r["scene"]),{})
        if phase=="FAILED" and v.get("diagnostic_code")=="CONTENT_POLICY":
            skipped.append(ep);continue
        if r.get("blocked") or phase not in ("NEW","PREPARED","REJECTED","FAILED") or (phase in ("REJECTED","FAILED") and data.get("retry") is not True) or (old.get("version")==r["next_version"] and old.get("state") in ("QUEUED","DISPATCHING","SENT","UNVERIFIED")):
            skipped.append(ep);continue
        q["items"][str(r["scene"])]={"version":r["next_version"],"state":"QUEUED"}
        q["running"]=True;added.append(ep)
    write(root,d)
    return {"state":"QUEUE_UPDATED","added":added,"skipped":skipped,"queue":queue_view(root,data["episode"],True)}
def queue_action(root,p,aspect,data,pilot,rows):
    ep=data["episode"];action=data["action"]
    d=read(root);episodes=d["episodes"]
    q=episodes.setdefault(str(ep),{"running":False,"strict":False,"items":{}})
    if data.get("whole_episode") is True and action=="queue_add":
        return queue_episodes(root,p,aspect,{**data,"episodes":[ep]},rows)
    if data.get("whole_episode") is True and not q.get("whole_episode"):
        raise ValueError("No whole episode queue")
    if action=="queue_pause":q["running"]=False
    elif action=="queue_resume":
        active_items=[v for k,v in q["items"].items() if not q.get("whole_episode") or k==str(q.get("unit"))]
        if not any(x["state"] in ("QUEUED","SENT","DISPATCHING") for x in active_items):raise ValueError("No queued episode")
        q["running"]=True
    elif action=="queue_add":
        if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
        selected=data.get("scenes")
        if not isinstance(selected,list) or not selected or len(selected)>1000 or any(type(v) is not int for v in selected):raise ValueError("Select scenes")
        known={r["scene"]:r for r in rows if r["episode"]==ep}
        if any(s not in known for s in selected):raise ValueError("Unknown scene")
        q["strict"]=data.get("strict") is True
        q["running"]=True
        for s in selected:
            r=known[s];v=r["versions"][-1] if r["versions"] else None
            phase=v["state"] if v else "NEW"
            if phase not in ("NEW","PREPARED","REJECTED","FAILED"):continue
            if phase in ("FAILED","REJECTED") and data.get("retry") is not True:continue
            old=q["items"].get(str(s))
            if old and old.get("version")==r["next_version"] and old["state"] in ("QUEUED","DISPATCHING","SENT","UNVERIFIED"):continue
            q["items"][str(s)]={"version":r["next_version"],"state":"QUEUED"}
        d["project"]=p;d["aspect"]=aspect
    else:raise ValueError("Unknown queue action")
    write(root,d)
    return {"state":"QUEUE_UPDATED","queue":queue_view(root,ep)}
# Automatic retry applies only to explicit terminal failures with transient evidence.
# Never retry a policy, authentication, quota, aspect or ambiguous submission.
RETRY_LIMIT=2
RETRY_CODES={"PROVIDER_INTERNAL","TIMEOUT","CONNECTION","HTTP_408","HTTP_500","HTTP_502","HTTP_503","HTTP_504"}
def retryable(v):
    return bool(v and v.get("state")=="FAILED" and v.get("diagnostic_code") in RETRY_CODES)

def reconcile(root,pilot):
    import time
    from . import muse_shot_cards as cards
    d=read(root);p=d.get("project");aspect=d.get("aspect")
    if not p or aspect not in post.ASPECTS:return
    if root.name!="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]:return
    if not any(q.get("running") and any(i.get("state") in ("SENT","DISPATCHING") for i in q["items"].values()) for q in d["episodes"].values()):return
    rows={(r["episode"],r["scene"]):r for r in cards.snapshot(root,p,aspect,pilot,whole_episode=None)["scenes"]}
    changed=False
    for ep,q in d["episodes"].items():
        if not q.get("running"):continue
        for sc,item in q["items"].items():
            if item["state"] not in ("SENT","DISPATCHING"):continue
            r=rows.get((int(ep),int(sc)))
            v=r["versions"][-1] if r and r["versions"] else None
            if not v or v["version"]!=item["version"]:continue
            phase=v["state"]
            if phase in ("APPROVED","REVIEW_REQUIRED","MEDIA_VERIFIED","REJECTED","STALE"):
                item["state"]="DONE";changed=True
            elif phase=="FAILED":
                n=item.get("retry_count",0)
                if (retryable(v) or (q.get("whole_episode") and v.get("diagnostic_code")=="DURATION_MISMATCH")) and n<RETRY_LIMIT and r["can_create"]:
                    # Old failed receipt and task remain intact; new version is unique.
                    item.update(version=r["next_version"],state="QUEUED",retry_count=n+1,retry_at=time.time()+15,last_failure=v.get("diagnostic_code"))
                else:item.update(state="FAILED",last_failure=v.get("diagnostic_code") or "PROVIDER_REASON_UNKNOWN")
                changed=True
            elif phase in ("SUBMISSION_UNVERIFIED","MULTI_VIDEO_REVIEW"):
                item["state"]="UNVERIFIED";changed=True
        if not any(i["state"] in ("QUEUED","DISPATCHING","SENT") for k,i in q["items"].items() if not q.get("whole_episode") or k==str(q.get("unit"))):
            q["running"]=False;changed=True
    if changed:write(root,d)

def dispatch(root,base,pilot,capacity,batch=None):
    """Reserve one eligible scene; batch caller fills all observed slots."""
    import time
    from . import muse_shot_cards as cards
    if capacity<1:return False
    d=read(root);p=d.get("project");aspect=d.get("aspect")
    if not p or aspect not in post.ASPECTS:return False
    expected="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]
    if root.name!=expected:return False
    if not any(q.get("running") and any(i["state"] in ("QUEUED","DISPATCHING") for i in q["items"].values()) for q in d["episodes"].values()):return False
    rows=cards.snapshot(root,p,aspect,pilot,whole_episode=None)["scenes"]
    for ep,q in d["episodes"].items():
        if not q.get("running"):continue
        for sc,item in q["items"].items():
            r=next((r for r in rows if r["episode"]==int(ep) and r["scene"]==int(sc)),None)
            if not r:continue
            v=r["versions"][-1] if r["versions"] else None
            if item["state"]=="DISPATCHING":
                item["state"]="SENT" if v and v["version"]==item["version"] and v["state"] not in ("PREPARED","SUBMISSION_UNVERIFIED") else "UNVERIFIED"
                write(root,d);continue
            if item["state"]!="QUEUED" or item.get("retry_at",0)>time.time():continue
            if r["next_version"]!=item["version"] or (v and v["state"] not in ("PREPARED","FAILED","REJECTED")):
                item["state"]="SKIPPED";write(root,d);continue
            if not r["can_create"]:continue
            if not q.get("whole_episode") and readiness(root,p,int(ep),int(sc),q.get("strict",False),connect=q.get("strict") is True)["wait"]:continue
            item["state"]="DISPATCHING";write(root,d)
            try:
                data={"action":"shot_create","project":p,"aspect":aspect,"episode":int(ep),"scene":int(sc),"approve":True,"strict":False if q.get("whole_episode") else q.get("strict",False),"whole_episode":bool(q.get("whole_episode"))}
                result=pilot.run_action(data,base,batch=batch) if batch is not None else pilot.run_action(data,base)
                item["state"]="SENT"
                if isinstance(result,dict) and isinstance(result.get("job"),str):item["job"]=result["job"]
            except Exception as exc:
                item["state"]="UNVERIFIED";item["error_type"]=type(exc).__name__
            write(root,d);return True
    return False
