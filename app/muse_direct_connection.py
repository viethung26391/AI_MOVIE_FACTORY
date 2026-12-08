"""Muse VM LAN route. Only the dedicated management address is authorized by default."""
import json, re, subprocess, uuid
from pathlib import Path
from . import media

VM_BASE="http://192.168.231.2:19610"
_config=None
_store=None
_restore_error=None

def init_store(folder):
    global _store,_restore_error
    from .muse_desktop_credentials import Store
    _store=Store(folder)
    try:
        saved=_store.read()
        if saved:
            configure(saved["base"],saved["token"],remember=None)
    except Exception:
        _restore_error="SAVED_TOKEN_OR_VM_UNAVAILABLE"

def checked_base(base):
    if not isinstance(base,str):raise ValueError("Muse VM address required")
    base=base.strip().rstrip("/")
    if base.endswith("/v1"):base=base[:-3]
    if base not in (VM_BASE,"http://127.0.0.1:19610"):
        raise ValueError("Only the dedicated Muse VM LAN address or explicit legacy recovery tunnel is allowed")
    return base

def probe(client):
    data=client.health()
    models=data.get("gateway_models",{}) if isinstance(data,dict) else {}
    entries=models.get("data",[]) if isinstance(models,dict) else []
    ids=[x.get("id","") for x in entries if isinstance(x,dict)] if isinstance(entries,list) else []
    if not any(isinstance(i,str) and "muse" in i.lower() for i in ids):
        raise ValueError("MUSE_MODEL_IDENTITY_NOT_VERIFIED")
    return ids

def error_code(exc):
    msg=str(exc)
    m=re.search(r"\bHTTP (401|403|404|429|5[0-9]{2})\b",msg)
    return ("HTTP_"+m.group(1)) if m else ("MUSE_MODEL_IDENTITY_NOT_VERIFIED" if msg=="MUSE_MODEL_IDENTITY_NOT_VERIFIED" else "VM_API_UNAVAILABLE")

def configure(base,token,remember=None):
    from .providers import MuseClient
    global _config,_restore_error
    base=checked_base(base)
    if not isinstance(token,str) or not 1<=len(token)<=512 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError("Enter the Muse2API client API key")
    client=MuseClient(token,base_url=base,timeout=12,allow_vm=True)
    try:probe(client)
    except Exception as exc:
        client.session.close()
        raise ValueError(error_code(exc)+" - check Muse VM and client API key") from None
    if _store is not None:
        if remember is True:_store.save(base,token)
        elif remember is False:_store.clear()
    if _config is not None:_config.session.close()
    _config=client
    _restore_error=None
    return {"route":"MUSE2API_DIRECT","configured":True,"state":"MODELS_REACHABLE","base":client.base,"production":None,"remembered":bool(_store and _store.path.exists())}

def preflight():
    if _config is None:return {"route":"MUSE2API_DIRECT","configured":False,"state":"TOKEN_REQUIRED","base":VM_BASE,"production":None,"restore_error":_restore_error}
    try:probe(_config)
    except Exception as exc:return {"route":"MUSE2API_DIRECT","configured":True,"state":"UNREACHABLE","reason":error_code(exc),"base":_config.base,"production":None}
    return {"route":"MUSE2API_DIRECT","configured":True,"state":"MODELS_REACHABLE","base":_config.base,"production":None,"remembered":bool(_store and _store.path.exists())}

def disconnect():
    global _config,_restore_error
    if _store is not None:_store.clear()
    if _config is not None:_config.session.close()
    _config=None
    _restore_error=None
    return preflight()

def observed_id(value):
    return value if isinstance(value,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,200}",value) else None

class DiagnosticError(ValueError):
    """Safe diagnostic code only; never expose provider payload, URLs or credentials."""
    def __init__(self,code):
        super().__init__(code)
        self.code=code

def diagnostic_code(value, fallback="PROVIDER_REASON_UNKNOWN"):
    if isinstance(value,DiagnosticError):return value.code
    if isinstance(value,dict):
        value=" ".join(str(value.get(k,""))[:500] for k in ("code","type","message","detail","error","error_code","error_message"))
    s=str(value or "")[:2500].lower()
    m=re.search(r"\bhttp[ _-]?(400|401|403|404|408|409|413|422|429|5[0-9]{2})\b",s)
    if m:return "HTTP_"+m.group(1)
    for code,pattern in (
        ("ASPECT_CONFLICT",r"aspect.ratio.*(?:conflict|mismatch|contradict)|(?:9:16|16:9).*冲突|比例.*冲突"),
        ("CONTENT_POLICY",r"content.policy|safety|moderation|policy.violation|blocked.prompt|nsfw|违反.*政策|内容审核"),
        ("PROVIDER_DECLINED",r"做不出来|无法生成|不能生成|换个.*方向|unable to generate this|cannot create this video"),
        ("QUOTA_OR_CREDIT",r"quota|credit|insufficient.balance|out.of.balance|resource.exhausted"),
        ("NO_AVAILABLE_ACCOUNT",r"no.available.account|no.eligible|no.idle.account|all.accounts.busy|pool.exhausted"),
        ("RATE_LIMIT",r"rate.limit|too.many.requests|throttl"),
        ("ACCOUNT_AUTH",r"unauthoriz|authentication|invalid.token|expired.token|session.expired|login.required"),
        ("INVALID_INPUT",r"invalid.prompt|invalid.input|invalid.request|validation.error"),
        ("TIMEOUT",r"timeout|timed.out|deadline.exceeded"),
        ("CONNECTION",r"connection|network|unreachable|không kết nối"),
        ("CANCELLED",r"cancelled|canceled"),
        ("PROVIDER_INTERNAL",r"internal.server.error|service.unavailable|generation.failed"),
    ):
        if re.search(pattern,s):return code
    return fallback

def provider_diagnostic(response):
    raw=response.get("gateway_raw",{})
    raw=raw if isinstance(raw,dict) else {}
    for item in (response.get("error"),raw.get("error"),raw.get("error_code"),raw.get("error_message"),raw.get("failure_reason"),raw.get("reason")):
        code=diagnostic_code(item)
        if code!="PROVIDER_REASON_UNKNOWN":return code
    if str(raw.get("status","")).lower() in ("cancelled","canceled"):return "CANCELLED"
    return "PROVIDER_REASON_UNKNOWN"

def observed_account(response):
    raw=response.get("gateway_raw",{})
    return observed_id(raw.get("account_id")) if isinstance(raw,dict) else None

def pool_snapshot(isolated=False):
    from datetime import datetime, timezone
    stamp=datetime.now(timezone.utc).isoformat()
    configured=_config
    if configured is None:return {"state":"TOKEN_REQUIRED","accounts":[],"observed_at":stamp}
    client=None
    try:
        client=configured.fork() if isolated else configured
        raw=client.pool_health()
        if not isinstance(raw,dict) or not isinstance(raw.get("accounts"),list):raise ValueError("Pool schema invalid")
        from .muse_pool_diagnostics import flag, cooldown
        accounts=[];seen=set()
        for a in raw["accounts"]:
            if not isinstance(a,dict):continue
            aid=observed_id(a.get("account_id"))
            if not aid:continue
            if aid in seen:return {"state":"UNAVAILABLE","reason":"DUPLICATE_ACCOUNT_ID","accounts":[],"observed_at":stamp}
            seen.add(aid)
            status=observed_id(a.get("state")) or "UNKNOWN"
            busy=flag(a.get("busy"))
            cd=cooldown(a.get("cooldown_remaining_sec"))
            # An explicit current_job_id is authoritative; job_id may be historical.
            job=a["current_job_id"] if "current_job_id" in a else a.get("job_id")
            jid=observed_id(job)
            invalid=job is not None and job!="" and jid is None
            eligibility=flag(a.get("eligible"))
            accounts.append({"account_id":aid,"state":status,"busy":busy,"cooldown_remaining_sec":cd,
                             "job_id":jid,"job_field_invalid":invalid,"eligible":eligibility})
        return {"state":"OBSERVED","accounts":accounts,"observed_at":stamp}
    except Exception as exc:return {"state":"UNAVAILABLE","reason":error_code(exc),"accounts":[],"observed_at":stamp}
    finally:
        if isolated and client is not None:
            try:client.session.close()
            except Exception:pass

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
    from .providers import single_video_prompt
    def outgoing(spec):
        if spec["operation"]!="video":return spec
        return {**spec,"prompt":single_video_prompt(spec["prompt"],spec.get("duration"))}
    if action=="submit":
        if allow_generation is not True:raise ValueError("Explicit submit required")
        manifest=outgoing(manifest)
        if path.exists():raise ValueError("Task already has a provider receipt")
        refs=[]
        for ref in manifest["refs"]:
            p=inside(root,ref["path"],{".png",".jpg",".jpeg",".webp"})
            if media.file_sha256(p)!=ref["sha256"]:raise ValueError("Reference changed")
            refs.append(p)
        # Parent pilot writes its immutable attempt marker BEFORE this request.
        try:
            if kind=="image":
                size=manifest.get("size")
                if size not in ("9:16","16:9"):raise DiagnosticError("INVALID_IMAGE_ASPECT")
                r=client.image(manifest["prompt"],references=refs,size=size,idempotency_key=task)
            else:
                r=client.video(manifest["prompt"],references=refs,duration=manifest["duration"],size=manifest["size"],allow_unverified_references=bool(refs),idempotency_key=task)
        except Exception as exc:raise DiagnosticError(diagnostic_code(exc,"SUBMIT_RESPONSE_UNVERIFIED")) from None
        job=r.get("jobid")
        if not isinstance(job,str) or not job or len(job)>200:raise DiagnosticError("MISSING_PROVIDER_JOB_ID")
        save_new(path,{"task":task,"kind":kind,"job":job,"base":client.base,"manifest":manifest})
        return {"state":str(r.get("status","UNKNOWN")),"job":job,"account_id":observed_account(r),"diagnostic_code":provider_diagnostic(r) if r.get("status")=="failed" else None}
    if action not in ("status","collect"):raise ValueError("Unknown action")
    if not path.exists():raise ValueError("No direct provider receipt. Do not resend an ambiguous submission.")
    receipt=json.loads(inside(root,path.name,{".json"}).read_text(encoding="utf-8"))
    # Accept the exact historical manifest or the deterministic contract added at submit.
    # Never rewrite a prior receipt or send again during status/collect.
    if (receipt["manifest"]!=manifest and receipt["manifest"]!=outgoing(manifest)) or receipt["base"]!=client.base or receipt["kind"]!=kind:raise ValueError("Original task binding changed")
    try:r=client.job(receipt["job"],kind)
    except Exception as exc:raise DiagnosticError(diagnostic_code(exc,"STATUS_UNAVAILABLE")) from None
    if r.get("jobid")!=receipt["job"]:raise DiagnosticError("PROVIDER_JOB_MISMATCH")
    if action=="status":return {"state":str(r.get("status","UNKNOWN")),"job":receipt["job"],"account_id":observed_account(r),"diagnostic_code":provider_diagnostic(r) if r.get("status")=="failed" else None}
    if r.get("status")!="completed":raise ValueError("Task not completed")
    assets=r.get("result",{}).get("assets",[])
    if len(assets)!=1:
        if kind=="video" and len(assets)>1:
            from . import muse_multi_video
            return muse_multi_video.recover(root,receipt["manifest"],task,receipt["job"],assets,client)
        raise ValueError("Expected one media result")
    asset=assets[0];mime=asset.get("mime")
    ext={"image/png":".png","image/jpeg":".jpg","image/webp":".webp","video/mp4":".mp4"}.get(mime)
    if not ext or asset.get("type")!=kind:raise ValueError("Unexpected media type")
    dest=root/(task+ext)
    evidence=root/(task+".direct.media.json")
    if evidence.exists():
        row=json.loads(inside(root,evidence.name,{".json"}).read_text(encoding="utf-8"))
        if row["relative_path"]!=dest.name or media.file_sha256(inside(root,dest.name,{ext}))!=row["sha256"]:raise ValueError("Collected file changed")
        return row
    if kind=="video":
        # Stage downloads under a unique name. A failed decode cannot leave a
        # new unverified final file that permanently blocks collection.
        from .muse_studio_post import replace_checkpoint
        tmp=root/(task+".recover-"+uuid.uuid4().hex+".mp4")
        try:
            try:
                client.download(asset["assetId"],tmp,expected_kind=kind)
            except Exception as exc:raise DiagnosticError(diagnostic_code(exc,"MEDIA_DOWNLOAD_UNVERIFIED")) from None
            try:
                media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(tmp),"-map","0:v:0","-map","0:a?","-f","null","-"],capture_output=True,check=True,timeout=360)
                sha=media.file_sha256(tmp)
            except Exception as exc:raise DiagnosticError(diagnostic_code(exc,"MEDIA_DECODE_UNVERIFIED")) from None
            if dest.exists():
                if media.file_sha256(inside(root,dest.name,{ext}))!=sha:
                    raise DiagnosticError("EXISTING_MEDIA_HASH_CONFLICT")
            else:replace_checkpoint(tmp,dest)
            row={"kind":kind,"decoded":True,"relative_path":dest.name,"sha256":sha}
            save_new(evidence,row)
            return row
        finally:tmp.unlink(missing_ok=True)
    if dest.exists():raise ValueError("Unverified existing media; do not overwrite")
    try:
        client.download(asset["assetId"],dest,expected_kind=kind)
        media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(dest),"-map","0:v:0","-f","null","-"],capture_output=True,check=True,timeout=360)
    except Exception as exc:raise DiagnosticError(diagnostic_code(exc,"MEDIA_DOWNLOAD_OR_DECODE_UNVERIFIED")) from None
    row={"kind":kind,"decoded":True,"relative_path":dest.name,"sha256":media.file_sha256(dest)}
    save_new(evidence,row)
    return row
