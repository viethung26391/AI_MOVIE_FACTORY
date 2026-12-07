"""Master image lifecycle via the installed Muse Center SDK, no direct API."""
import json, os, subprocess, uuid
from . import media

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
        os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)

def checked_image(root,row,decode=False):
    from .muse_studio_post import inside
    p=inside(root,row["path"],IMAGE_EXT)
    if media.file_sha256(p)!=row["sha256"]:raise ValueError("Master image changed")
    if decode:
        subprocess.run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(p),"-map","0:v:0","-frames:v","1","-f","null","-"],capture_output=True,check=True,timeout=90)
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

def process(data,root,project,pilot):
    action=data["action"];rows=read(root)
    if action=="master_list":return {"state":"MASTER_REGISTRY","masters":rows}
    name=data.get("asset")
    matches=[a for a in data["project"].get("masterAssets",[]) if a.get("name")==name]
    if len(matches)!=1:raise ValueError("Master name missing or ambiguous")
    a=matches[0]
    if a.get("category") not in IMAGE_CATEGORIES:raise ValueError("Voice/audio are not image Masters")
    prompt=a.get("prompt")
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>200000:raise ValueError("Invalid Master prompt")
    task="master-"+pilot.digest({"project":project,"asset":name,"prompt":prompt})[:40]
    row=rows.get(name)
    if action=="master_approve":
        if not row or row.get("task")!=task or data.get("review") is not True:raise ValueError("Collect and review image first")
        checked_image(root,row,True);row["approved"]=True;write(root,rows)
        return {"state":"MASTER_APPROVED","master":row}
    if action not in ("master_prepare","master_submit","master_status","master_collect"):raise ValueError("Unknown Master action")
    if action=="master_submit" and row and row.get("approved"):raise ValueError("Approved Master is locked")
    Center,make_manifest,execute=pilot.load_sdk()
    manifest=make_manifest(pilot.TOOL,project,root,task,"image",prompt,[])
    if action=="master_prepare":return {"state":"MANIFEST_READY","task":task}
    center=Center.from_saved(pilot.TOOL)
    if action=="master_submit":
        if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
        cap=center.discover()["providers"]["muse"]
        if cap.get("route")=="MUSE2API_DIRECT":
            if cap.get("state")!="MODELS_REACHABLE":raise ValueError("Configure Muse2API token and local URL in Settings")
        elif cap.get("production") is not True or cap.get("state")!="OBSERVED" or not isinstance(cap.get("available"),int) or cap["available"]<1:
            raise ValueError("Muse production is not OBSERVED or no free slot")
        marker=root/(task+".submit.json")
        pilot.save_new(marker,{"task":task,"state":"SUBMIT_ATTEMPTED"})
        result=execute(center,root,manifest,task,action="submit",allow_generation=True)
    elif action=="master_status":
        result=execute(center,root,manifest,task,action="status")
    else:
        result=execute(center,root,manifest,task,action="collect")
        if result.get("kind")!="image" or result.get("decoded") is not True:raise ValueError("Verified decoded image required")
        new={"name":name,"task":task,"path":result["relative_path"],"sha256":result["sha256"],"approved":False}
        checked_image(root,new,True)
        if row and row.get("approved"):
            if row["sha256"]!=new["sha256"]:raise ValueError("Approved Master cannot be replaced")
            new=row
        rows[name]=new;write(root,rows)
        return {"state":"MASTER_APPROVED" if new["approved"] else "MASTER_REVIEW_REQUIRED","master":new}
    return {"state":str(result.get("state","SDK_RETURNED")),"task":task}
