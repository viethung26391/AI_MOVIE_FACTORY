"""Independent local postproduction imports. No Muse network calls."""
import json, math, os, shutil, tempfile, uuid
from pathlib import Path
from . import media, muse_studio_post as post

MAX_BYTES=2*1024**3
MAX_SECONDS=600
EXTS={".mp4",".mov",".mkv",".avi",".webm",".m4v"}
MARKER="POST_IMPORT_PROJECT.json"

def create(base,stream,length,name,pilot):
    if type(length) is not int or not 0<length<=MAX_BYTES:raise ValueError("Video must be 1 byte to 2 GiB")
    if not isinstance(name,str) or len(name)>240 or "/" in name or chr(92) in name or any(ord(c)<32 for c in name):raise ValueError("Invalid filename")
    ext=Path(name).suffix.lower()
    if ext not in EXTS:raise ValueError("Unsupported video format")
    if shutil.disk_usage(base).free<length*2+256*1024**2:raise ValueError("Not enough free workspace disk space")
    from . import muse_post_progress as progress
    progress.stage("Sao chép video nguồn",length,"byte")
    with tempfile.TemporaryDirectory(prefix="post-import-",dir=base) as td:
        stage=Path(td)/"WORKSPACE";stage.mkdir()
        original=stage/("ORIGINAL"+ext)
        with original.open("xb") as f:
            remaining=length
            while remaining:
                chunk=stream.read(min(1024*1024,remaining))
                if not chunk:raise ValueError("Incomplete video upload")
                f.write(chunk);remaining-=len(chunk);progress.advance(length-remaining)
            f.flush();os.fsync(f.fileno())
        progress.stage("Kiểm tra video nguồn và SHA-256")
        sha=media.file_sha256(original)
        # Accept only actual local video containers, not remote playlists.
        safe_args=["-protocol_whitelist","file,pipe","-format_whitelist","mov,matroska,avi"]
        raw=media.quiet_run([media._tool("ffprobe"),"-v","error",*safe_args,"-show_streams","-show_format","-of","json",str(original)],capture_output=True,check=True,timeout=60)
        info=json.loads(raw.stdout)
        v=next((s for s in info["streams"] if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic")),None)
        if not v:raise ValueError("No video stream")
        duration=float(info["format"].get("duration") or 0)
        if not math.isfinite(duration) or not .5<=duration<=MAX_SECONDS:raise ValueError("Video duration must be 0.5 to 600 seconds")
        w,h=int(v["width"]),int(v["height"])
        if min(w,h)<2 or max(w,h)>8192:raise ValueError("Unsupported source dimensions")
        rotation=next((x.get("rotation",0) for x in v.get("side_data_list",[]) if "rotation" in x),0)
        if abs(int(rotation))%180==90:w,h=h,w
        aspect="9:16" if h>w else "16:9"; tw,th=post.ASPECTS[aspect]
        working=stage/"WORKING_720P.mp4"
        progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror",*safe_args,"-i",str(original),"-map","0:"+str(v["index"]),"-map","0:a:0?","-vf",f"scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1","-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(working)],duration,"Chuẩn hóa bản làm việc 720p")
        progress.stage("Xác minh video nhập")
        _,work_hash,checked=post.verify(stage,working.name,aspect,decode=True)
        if abs(checked["duration_seconds"]-duration)>1 or media.file_sha256(original)!=sha:raise ValueError("Imported media duration or original hash mismatch")
        title=Path(name).stem[:150] or "Imported video"
        p={"title":title,"seriesId":"POST-"+uuid.uuid4().hex,"postOnly":True,"masterAssets":[],"episodes":[{"episodeNumber":1,"title":title,"scenes":[{"sceneNumber":1,"title":name,"durationSeconds":max(1,round(checked["duration_seconds"])),"videoPrompt":"Local imported footage; no generation.","dialogue":"","assetNames":[]}]}]}
        project_id="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]
        task="shot-"+pilot.digest({"project":project_id,"local_source":work_hash})[:40]
        pilot.save_new(stage/"ep-1-sc-1.binding.json",{"task":task,"references":{},"local_import":True})
        post.register(stage,working.name,aspect,"LOCAL_POST_IMPORT",work_hash,task,shot={"episode":1,"scene":1,"version":1})
        record={"project":p,"aspect":aspect,"source_name":name,"original_path":original.name,"original_sha256":sha,"working_sha256":work_hash,"duration":checked["duration_seconds"]}
        pilot.save_new(stage/MARKER,record)
        dest=base/project_id
        if dest.exists():raise ValueError("Project already exists")
        post.replace_checkpoint(stage,dest)
        return {"state":"POST_IMPORT_READY","root":str(dest),**record}

def verified(root,project,aspect):
    if not project.get("postOnly"):return False
    row=json.loads(post.inside(root,MARKER,{".json"}).read_text(encoding="utf-8"))
    if row.get("project")!=project or row.get("aspect")!=aspect:raise ValueError("Imported project identity mismatch")
    return True

def list_projects(base,pilot):
    from . import muse_project_lifecycle as lifecycle
    out=[]
    for root in base.glob("muse-direct-*"):
        try:
            if not root.is_dir() or root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:continue
            if lifecycle.deleted(root) or lifecycle.pending(base,root.name) or not (root/MARKER).is_file():continue
            r=json.loads(post.inside(root,MARKER,{".json"}).read_text(encoding="utf-8"))
            if not r["project"].get("postOnly") or r["aspect"] not in post.ASPECTS:continue
            if root.name!="muse-direct-"+pilot.digest({"project":r["project"],"aspect":r["aspect"]})[:24]:continue
            out.append({k:r[k] for k in ("project","aspect","source_name","duration")})
        except (OSError,ValueError,KeyError,TypeError):continue
    return sorted(out,key=lambda x:x["project"]["title"].casefold())
