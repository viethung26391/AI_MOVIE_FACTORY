"""Explicit Muse2API-only route. Credentials stay in server RAM, never in project files."""
import json, re, subprocess, uuid
from pathlib import Path
from . import media

_config=None

def configure(base,token):
    from .providers import MuseClient
    global _config
    if not isinstance(token,str) or not 1<=len(token)<=512 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError("Enter the Muse2API client API key")
    client=MuseClient(token,base_url=base)
    try:client.health()
    except Exception:raise ValueError("Muse2API models check failed; verify local URL and client key") from None
    _config=client
    return preflight()

def preflight():
    if _config is None:return {"route":"MUSE2API_DIRECT","configured":False,"state":"TOKEN_REQUIRED","production":None}
    try:_config.health()
    except Exception:return {"route":"MUSE2API_DIRECT","configured":True,"state":"UNREACHABLE","production":None}
    return {"route":"MUSE2API_DIRECT","configured":True,"state":"MODELS_REACHABLE","base":_config.base,"production":None}

def disconnect():
    global _config
    if _config is not None:_config.session.close()
    _config=None
    return preflight()

class Direct:
    def __init__(self,client):self.client=client
    @classmethod
    def from_saved(cls,tool):
        if tool!="movie" or _config is None:raise ValueError("Configure Muse2API in Settings first")
        return cls(_config)
    def discover(self):
        return {"providers":{"muse":preflight()}}

def make_manifest(tool,project,root,task,operation,prompt,refs=(),*,duration=None,size=None):
    from .muse_studio_post import inside
    if tool!="movie" or operation not in ("image","video") or not re.fullmatch(r"(?:shot|master)-[0-9a-f]{40}",task):
        raise ValueError("Invalid direct Muse task")
    paths=[]
    for rel in refs:
        p=inside(root,rel,{".png",".jpg",".jpeg",".webp"})
        paths.append({"path":rel,"sha256":media.file_sha256(p)})
    return {"task":task,"operation":operation,"prompt":prompt,"refs":paths,"duration":duration,"size":size}

def execute(center,root,manifest,task,action,allow_generation=False):
    from .muse_studio_post import inside
    from .muse_movie_pilot import save_new
    # Never reuse a Center receipt as a direct Muse job.
    if task!=manifest["task"]:raise ValueError("Task mismatch")
    path=root/(task+".direct.receipt.json")
    kind=manifest["operation"];client=center.client
    if action=="submit":
        if allow_generation is not True:raise ValueError("Explicit submit required")
        if path.exists():raise ValueError("Task already has a provider receipt")
        refs=[]
        for ref in manifest["refs"]:
            p=inside(root,ref["path"],{".png",".jpg",".jpeg",".webp"})
            if media.file_sha256(p)!=ref["sha256"]:raise ValueError("Reference changed")
            refs.append(p)
        # Parent pilot writes its immutable attempt marker BEFORE this request.
        try:
            if kind=="image":r=client.image(manifest["prompt"],references=refs,idempotency_key=task)
            else:
                if refs:raise ValueError("Direct video references require a separate verified capability; use image-free shot for this pilot")
                r=client.video(manifest["prompt"],references=refs,duration=manifest["duration"],size=manifest["size"],idempotency_key=task)
        except Exception:raise ValueError("Muse2API submission not verified. Do not resend; inspect gateway task history.") from None
        job=r.get("jobid")
        if not isinstance(job,str) or not job or len(job)>200:raise ValueError("Missing provider job ID; do not resend")
        save_new(path,{"task":task,"kind":kind,"job":job,"base":client.base,"manifest":manifest})
        return {"state":str(r.get("status","UNKNOWN")),"job":job}
    if action not in ("status","collect"):raise ValueError("Unknown action")
    if not path.exists():raise ValueError("No direct provider receipt. Do not resend an ambiguous submission.")
    receipt=json.loads(inside(root,path.name,{".json"}).read_text(encoding="utf-8"))
    if receipt["manifest"]!=manifest or receipt["base"]!=client.base or receipt["kind"]!=kind:raise ValueError("Original task binding changed")
    try:r=client.job(receipt["job"],kind)
    except Exception:raise ValueError("Muse2API status unavailable; preserve original task") from None
    if r.get("jobid")!=receipt["job"]:raise ValueError("Provider job mismatch")
    if action=="status":return {"state":str(r.get("status","UNKNOWN"))}
    if r.get("status")!="completed":raise ValueError("Task not completed")
    assets=r.get("result",{}).get("assets",[])
    if len(assets)!=1:raise ValueError("Expected one media result")
    asset=assets[0];mime=asset.get("mime")
    ext={"image/png":".png","image/jpeg":".jpg","image/webp":".webp","video/mp4":".mp4"}.get(mime)
    if not ext or asset.get("type")!=kind:raise ValueError("Unexpected media type")
    dest=root/(task+ext)
    evidence=root/(task+".direct.media.json")
    if evidence.exists():
        row=json.loads(inside(root,evidence.name,{".json"}).read_text(encoding="utf-8"))
        if row["relative_path"]!=dest.name or media.file_sha256(inside(root,dest.name,{ext}))!=row["sha256"]:raise ValueError("Collected file changed")
        return row
    if dest.exists():raise ValueError("Unverified existing media; do not overwrite")
    try:
        client.download(asset["assetId"],dest,expected_kind=kind)
        subprocess.run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(dest),"-map","0:v:0","-f","null","-"],capture_output=True,check=True,timeout=360)
    except Exception:raise ValueError("Muse media download/decode not verified") from None
    row={"kind":kind,"decoded":True,"relative_path":dest.name,"sha256":media.file_sha256(dest)}
    save_new(evidence,row)
    return row
