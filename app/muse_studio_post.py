"""Local postproduction binding for Muse Studio. Uses existing Movie Factory engines."""
import json, math, os, re, subprocess, uuid
from pathlib import Path
from . import media
ASPECTS={"16:9":(1280,720),"9:16":(720,1280)}
RES={"720p":720,"1080p":1080,"2K":1440,"4K":2160}

def inside(root, rel, extensions):
    if not isinstance(rel,str) or not rel or Path(rel).is_absolute():
        raise ValueError("Use a path relative to the project directory")
    p=root/rel
    if not p.resolve(strict=True).is_relative_to(root):
        raise ValueError("Path outside project")
    for x in (p,*p.parents):
        if x==root: break
        if x.is_symlink() or (x.exists() and getattr(x.lstat(),"st_file_attributes",0)&1024):
            raise ValueError("Unsafe project path")
    if not p.is_file() or p.suffix.lower() not in extensions:
        raise ValueError("Unsupported file")
    return p

def state(root):
    p=root/"POST_REGISTRY.json"
    if p.exists():
        inside(root,p.name,{".json"})
        return json.loads(p.read_text(encoding="utf-8"))
    return {"sources":{},"exports":[]}

def replace_checkpoint(tmp,dest):
    """Retry only atomic filesystem replacement, never a provider request."""
    import time
    delays=(0.05,0.10,0.20,0.40,0.80,1.0,1.0,1.0)
    for attempt in range(len(delays)+1):
        try:
            os.replace(tmp,dest)
            return
        except PermissionError as exc:
            if getattr(exc,"winerror",None) not in (5,32,33) or attempt==len(delays):raise
            time.sleep(delays[attempt])

def save(root,d):
    p=root/"POST_REGISTRY.json"
    if p.exists():inside(root,p.name,{".json"})
    tmp=root/("post-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(d,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        replace_checkpoint(tmp,p)
    finally:tmp.unlink(missing_ok=True)

def verify(root,rel,aspect,sha=None,decode=False):
    p=inside(root,rel,{".mp4",".mov",".mkv"})
    h=media.file_sha256(p)
    if sha is not None and h!=sha:raise ValueError("Source changed; QC approval invalid")
    info=media.probe_media(p)
    if (info["width"],info["height"])!=ASPECTS[aspect] or not math.isfinite(info["duration_seconds"]) or info["duration_seconds"]<=0:
        raise ValueError("Expected native 720p at project aspect")
    if decode:
        media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(p),"-map","0:v:0","-map","0:a?","-f","null","-"],capture_output=True,check=True,timeout=360)
    if media.file_sha256(p)!=h:raise ValueError("Source changed during verification")
    return p,h,info

def register(root,rel,aspect,origin="LOCAL_IMPORT",expected_hash=None,task=None,shot=None):
    p,h,info=verify(root,rel,aspect,expected_hash,decode=True)
    d=state(root)
    old=d["sources"].get(h)
    if old and old["path"]!=p.relative_to(root).as_posix():
        raise ValueError("Identical bytes already registered")
    row={"id":h,"path":p.relative_to(root).as_posix(),"duration":info["duration_seconds"],"audio":info["has_audio"],"origin":old["origin"] if old and old["origin"]=="CENTER_MUSE_VERIFIED" else origin,"task":old["task"] if old and old["origin"]=="CENTER_MUSE_VERIFIED" else task,"approved":bool(old and old["approved"])}
    if old:
        for k in ("task","origin","shot"):
            if old.get(k) is not None:row[k]=old[k]
        if old.get("rejected"):row["rejected"]=True
    if shot is not None:row["shot"]=shot
    d["sources"][h]=row;save(root,d)
    return {"state":"TECHNICAL_PASS_REVIEW_REQUIRED" if not row["approved"] else "LOCAL_APPROVED","source":row}

def output_size(aspect,target):
    h=RES[target];w=int(h*16/9)
    return (h,w) if aspect=="9:16" else (w,h)

def checked_export(root,aspect,row,decode=False):
    p=inside(root,row["path"],{".mp4"})
    if media.file_sha256(p)!=row["sha256"]:raise ValueError("Rendered file changed")
    info=media.probe_media(p)
    if (info["width"],info["height"])!=output_size(aspect,row["resolution"]):
        raise ValueError("Rendered resolution mismatch")
    if not math.isfinite(info["duration_seconds"]) or info["duration_seconds"]<=0:raise ValueError("Invalid render")
    if decode:
        from . import muse_post_progress as progress
        args=[media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(p),"-map","0:v:0","-map","0:a?","-f","null","-"]
        if progress.active():progress.ffmpeg(args,info["duration_seconds"],"Kiểm tra giải mã bản dựng · không mã hóa lại")
        else:media.quiet_run(args,capture_output=True,check=True,timeout=3600)
        progress.stage("Xác minh SHA-256 cuối")
    if media.file_sha256(p)!=row["sha256"]:raise ValueError("Rendered file changed")
    return p,info

def upscale_file(source,dest,aspect,target):
    from . import muse_post_progress as progress
    w,h=output_size(aspect,target)
    progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error","-i",str(source),"-vf",f"scale={w}:{h}:flags=lanczos,setsar=1","-map","0:v:0","-map","0:a?","-c:v","libx264","-preset","fast","-crf","18","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",str(dest)],media.probe_media(source)["duration_seconds"],"Upscale "+target)

def select_export(d,data):
    rows=[r for r in d["exports"] if r["path"]==data.get("path") and r["sha256"]==data.get("sha256")]
    if len(rows)!=1:raise ValueError("Select a registered render by path and SHA256")
    row=rows[0]
    if row.get("episode") is not None and row["episode"]!=data.get("episode"):
        raise ValueError("Render belongs to a different episode")
    return row

def verify_sources(root,aspect,d,row):
    from . import muse_auto_production as auto
    current_sources=auto.latest_sources(root)
    for h in row["sources"]:
        src=d["sources"].get(h)
        if not src or not src.get("approved"):raise ValueError("Source approval changed; render must be reviewed again")
        if src.get("shot") and not auto.current(root,src,current_sources):
            raise ValueError("Continuity changed; render must be reviewed again")
        verify(root,src["path"],aspect,h)

def episode_value(data):
    n=data.get("episode")
    if n is not None and (type(n) is not int or n<1):raise ValueError("Invalid episode")
    return n

def deliver(root,aspect,d,data):
    from . import muse_post_progress as progress
    action=data["action"];row=select_export(d,data)
    if action=="post_finalize" and data.get("review") is not True:raise ValueError("Explicit final review required")
    progress.stage("Xác minh video nguồn đã duyệt")
    verify_sources(root,aspect,d,row)
    progress.stage("Kiểm tra SHA-256 và thông số bản dựng")
    source,info=checked_export(root,aspect,row,decode=action=="post_finalize")
    if action=="post_finalize":
        progress.stage("Lưu xác nhận xuất bản · không mã hóa lại")
        if row.get("status")!="FINAL_APPROVED":
            row["status"]="FINAL_APPROVED";save(root,d)
        return {"state":"FINAL_APPROVED","root":str(root),"export":row}
    target=data.get("resolution")
    if row["resolution"]!="720p" or target not in ("1080p","2K","4K"):
        raise ValueError("Select a 720p draft and upscale resolution")
    for old in d["exports"]:
        if old.get("parent_path")==row["path"] and old.get("parent_sha256")==row["sha256"] and old["resolution"]==target:
            checked_export(root,aspect,old)
            return {"state":"UPSCALE_REUSED","root":str(root),"export":old}
    outdir=root/("EXPORT_"+uuid.uuid4().hex);outdir.mkdir()
    dest=outdir/("picture_"+target+".mp4")
    upscale_file(source,dest,aspect,target)
    if media.file_sha256(source)!=row["sha256"]:raise ValueError("720p draft changed")
    result={**row,"path":dest.relative_to(root).as_posix(),"sha256":media.file_sha256(dest),"resolution":target,"upscale":"LANCZOS_NOT_AI","status":"DRAFT_FINAL_REVIEW_REQUIRED","parent_path":row["path"],"parent_sha256":row["sha256"]}
    _,actual=checked_export(root,aspect,result,True)
    if abs(actual["duration_seconds"]-info["duration_seconds"])>.25:raise ValueError("Upscale duration mismatch")
    result["duration"]=actual["duration_seconds"]
    d["exports"].append(result);save(root,d)
    return {"state":"UPSCALE_RENDERED","root":str(root),"export":result}

def process(root,aspect,data):
    action=data["action"]
    if aspect not in ASPECTS:raise ValueError("Unsupported aspect")
    if action in ("post_gemini_request","post_gemini_validate"):
        from . import muse_gemini_edit
        return muse_gemini_edit.process(root,aspect,data)
    if action=="post_list":return {"state":"POST_REGISTRY","root":str(root),**state(root)}
    if action=="post_import":return register(root,data["path"],aspect)
    d=state(root)
    if action in ("post_upscale","post_finalize"):return deliver(root,aspect,d,data)
    if action in ("post_approve","post_reject"):
        row=d["sources"][data["id"]]
        verify(root,row["path"],aspect,row["id"],decode=action=="post_approve")
        if action=="post_approve" and data.get("review") is not True:
            raise ValueError("Explicit content review required")
        row["approved"]=action=="post_approve";row["rejected"]=action=="post_reject";save(root,d)
        return {"state":"LOCAL_APPROVED" if row["approved"] else "REVIEW_REQUIRED","source":row}
    if action!="post_render":raise ValueError("Unknown post action")
    from . import postproduction as pp
    if not isinstance(data.get("clips"),list) or not 1<=len(data["clips"])<=400 or not isinstance(data.get("tracks",[]),list) or len(data.get("tracks",[]))>12:
        raise ValueError("Invalid number of timeline clips or tracks")
    episode=episode_value(data)
    clips=[];hashes={};ids=set();ordered_ids=[]
    for item in data["clips"]:
        row=d["sources"][item["id"]]
        if episode is not None and row.get("shot",{}).get("episode") not in (None,episode):raise ValueError("Source belongs to another episode")
        if not row["approved"] or (row["id"] in ids and data.get("_smart_validated") is not True):raise ValueError("Every source must be approved and unique")
        if row["id"] not in ids:ordered_ids.append(row["id"])
        ids.add(row["id"])
        p,h,info=verify(root,row["path"],aspect,row["id"])
        a,b=float(item["in"]),float(item["out"])
        if not math.isfinite(a+b) or not 0<=a<b<=info["duration_seconds"]+.001:raise ValueError("Invalid trim interval")
        hashes[p]=h;clips.append({"path":str(p),"in":a,"out":b})
    if not clips:raise ValueError("No approved sources")
    tracks=[]
    for t in data.get("tracks",[]):
        p=inside(root,t["path"],{".wav",".mp3",".m4a",".aac",".flac"})
        hashes[p]=media.file_sha256(p)
        tracks.append({"path":str(p),"offset":float(t["offset"]),"volume":float(t["volume"])})
    srt=data.get("subtitle","")
    subpath=inside(root,srt,{".srt"}) if srt else None
    if subpath:hashes[subpath]=media.file_sha256(subpath)
    target=data.get("resolution","720p")
    if target not in RES:raise ValueError("Unsupported output resolution")
    outdir=root/("EXPORT_"+uuid.uuid4().hex);outdir.mkdir()
    draft=outdir/"picture_720p.mp4"
    pp.render_edit(clips,tracks,draft,aspect)
    path=draft
    if subpath:path=media.burn_subtitles(path,subpath,data.get("subtitleLanguage","en"))
    if target!="720p":
        dest=outdir/("picture_"+target+".mp4")
        upscale_file(path,dest,aspect,target)
        path=dest
    if any(media.file_sha256(p)!=h for p,h in hashes.items()):raise ValueError("Input changed during render; draft not registered")
    info=media.probe_media(path)
    h=RES[target];w=int(h*16/9)
    if aspect=="9:16":w,h=h,w
    if (info["width"],info["height"])!=(w,h):raise ValueError("Output resolution mismatch")
    media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(path),"-map","0:v:0","-map","0:a?","-f","null","-"],capture_output=True,check=True,timeout=3600)
    receipt={"path":path.relative_to(root).as_posix(),"sha256":media.file_sha256(path),"resolution":target,"duration":info["duration_seconds"],"sources":ordered_ids,"episode":episode,"upscale":"LANCZOS_NOT_AI" if target!="720p" else "NONE","status":"DRAFT_FINAL_REVIEW_REQUIRED"}
    d["exports"].append(receipt);save(root,d)
    return {"state":"DRAFT_RENDERED","root":str(root),"export":receipt}
