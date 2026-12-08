"""Project reset/trash. Local only: no provider calls, no permanent purge.

Every reset archives the entire previous workspace, then installs a staged
workspace with only the requested data removed. Other episodes are preserved.
"""
import json, os, re, shutil, uuid
from pathlib import Path
from datetime import datetime, timezone
from . import muse_studio_post as post, muse_master_live as master, muse_master_queue as mq, muse_auto_production as auto, muse_shot_cards as shots, muse_frame_editor as frame

GEN="PROJECT_GENERATIONS.json"
DELETED="PROJECT_DELETED.json"
TRASH="PROJECT_TRASH"
PROJECT=re.compile(r"muse-direct-[0-9a-f]{24}")
SNAP=re.compile(r"[0-9a-f]{32}")
MODES={"post","episode","video","all","delete"}
def now():return datetime.now(timezone.utc).isoformat()
def safe(p):
    if p.is_symlink() or (p.exists() and getattr(p.lstat(),"st_file_attributes",0)&1024):raise ValueError("Đường dẫn dự án không an toàn")
    return p
def read_json(p,default=None):
    safe(p)
    if not p.exists():return default
    if not p.is_file():raise ValueError("Checkpoint không phải file")
    return json.loads(p.read_text(encoding="utf-8"))
def write_json(p,v):
    safe(p)
    tmp=p.parent/("reset-"+uuid.uuid4().hex+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(v,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)
def generations(root):
    return read_json(root/GEN,{})
def generation(root,kind,ep=None):
    d=generations(root)
    return d.get("master","") if kind=="master" else d.get("shots",{}).get(str(ep),"") if kind=="shot" else d.get("post",{}).get(str(ep),"")
def master_identity(root,project):
    key=generation(root,"master")
    return project+":"+key if key else project
def home(base,project):
    if not PROJECT.fullmatch(project):raise ValueError("Mã dự án không hợp lệ")
    return safe(safe(base/TRASH)/project)
def pending(base,project):
    return (home(base,project)/"PENDING.json").exists()
def deleted(root):
    return safe(root/DELETED).exists()
def archived_attempt(root,task):
    if not PROJECT.fullmatch(root.name):return False
    if not re.fullmatch(r"(?:master|shot)-[0-9a-f]{40}",task):raise ValueError("Mã nhiệm vụ không hợp lệ")
    h=home(root.parent,root.name)
    if not h.exists():return False
    for d in h.iterdir():
        if not SNAP.fullmatch(d.name):continue
        workspace=safe(safe(d)/"WORKSPACE")
        for suffix in (".submit.json",".direct.receipt.json"):
            if safe(workspace/(task+suffix)).exists():return True
    return False
def tree_safe(root):
    safe(root)
    if not root.is_dir():raise ValueError("Không tìm thấy thư mục dự án")
    for here,dirs,files in os.walk(root,followlinks=False):
        for name in dirs+files:
            p=safe(Path(here)/name)
            if not (p.is_file() or p.is_dir()):raise ValueError("Dữ liệu dự án không hợp lệ")
def pause(root):
    if (root/mq.QUEUE).exists():
        d=mq.read(root);d["running"]=False;mq.write(root,d)
    if (root/auto.QUEUE).exists():
        d=auto.read(root)
        for q in d["episodes"].values():q["running"]=False
        auto.write(root,d)
def blockers(root):
    # Do not classify missing receipt or uncertain submission as a failed job.
    if not root.exists() or deleted(root):return []
    result=[];known=set()
    for n,j in master.jobs(root).items():
        t=j.get("task")
        if t:known.add(t)
        for old in j.get("history",[]):
            if old.get("task"):known.add(old["task"])
        if j.get("state") not in master.TERMINAL:result.append("Master "+str(n)+" · "+str(j.get("state")))
    progress=shots.read(root)
    sources={v.get("task") for v in post.state(root)["sources"].values()}
    terminal_bindings=set()
    for b in shots.bindings(root):
        t=b["task"];known.add(t)
        if t in sources or progress.get(t,{}).get("state") in shots.TERMINAL:terminal_bindings.add((str(b["episode"]),str(b["scene"]),b["version"]))
        if t not in sources and progress.get(t,{}).get("state") not in shots.TERMINAL and ((root/(t+".submit.json")).exists() or (root/(t+".direct.receipt.json")).exists()):
            result.append("EP "+str(b["episode"])+" · S"+str(b["scene"])+" · chưa kết thúc")
    for p in root.glob("*.submit.json"):
        t=p.name.removesuffix(".submit.json")
        if t not in known and t not in sources:result.append("Checkpoint chưa xác minh: "+t)
    for p in root.glob("*.direct.receipt.json"):
        t=p.name.removesuffix(".direct.receipt.json")
        if t not in known and t not in sources:result.append("Biên nhận chưa xác minh: "+t)
    for q in mq.read(root)["items"].values():
        if q.get("state") in ("DISPATCHING","UNVERIFIED"):result.append("Hàng đợi Master chưa xác minh")
    for ep,q in auto.read(root)["episodes"].items():
        for sc,i in q["items"].items():
            if i.get("state") in ("DISPATCHING","UNVERIFIED") and (ep,sc,i.get("version")) not in terminal_bindings:result.append("Hàng đợi video chưa xác minh")
    return list(dict.fromkeys(result))
def episodes(p):
    e=[v["episodeNumber"] for v in p["episodes"]]
    if not e or any(type(n) is not int or n<1 for n in e) or len(e)!=len(set(e)):raise ValueError("Tập phim không hợp lệ")
    return e
def snapshot_list(base,project=None):
    top=safe(base/TRASH)
    out=[]
    if not top.exists():return out
    homes=[home(base,project)] if project else [safe(p) for p in top.iterdir() if PROJECT.fullmatch(p.name)]
    for h in homes:
        if not h.is_dir():continue
        for d in h.iterdir():
            if not SNAP.fullmatch(d.name):continue
            safe(d)
            meta=read_json(d/"MANIFEST.json")
            if not isinstance(meta,dict) or meta.get("project_id")!=h.name or meta.get("snapshot_id")!=d.name or not safe(d/"WORKSPACE").is_dir():continue
            if deleted(d/"WORKSPACE"):continue
            out.append({k:meta.get(k) for k in ("project_id","snapshot_id","title","aspect","mode","episode","created_at")})
    return sorted(out,key=lambda x:x["created_at"],reverse=True)
def inspect(base,root,p,aspect):
    return {"state":"PROJECT_MANAGEMENT","root":str(root),"deleted":deleted(root),"pending":pending(base,root.name),"blockers":blockers(root),"snapshots":snapshot_list(base,root.name),"episodes":episodes(p)}
def remove(p):
    safe(p)
    if p.is_dir():shutil.rmtree(p)
    elif p.exists():p.unlink()
def remove_rel(root,rel):
    if not isinstance(rel,str) or Path(rel).is_absolute():raise ValueError("Đường dẫn media không hợp lệ")
    p=root/rel
    if not p.resolve().is_relative_to(root):raise ValueError("Media ngoài dự án")
    for x in (p,*p.parents):
        if x==root:break
        safe(x)
    if p.is_file():p.unlink()
def analysis_meta(folder):
    for n in ("GLOBAL_ANALYSIS.json","GEMINI_ANALYSIS_REQUEST.json","SCENE_MAP.json"):
        x=read_json(folder/n)
        if isinstance(x,dict):return x
    return {}
def prune(stage,p,mode,ep):
    all_eps=episodes(p)
    selected=set(all_eps if mode=="video" else [ep])
    clear_video=mode in ("video","episode")
    gen=generations(stage)
    nonce=uuid.uuid4().hex
    gen.setdefault("post",{}).update({str(n):nonce for n in selected})
    if clear_video:gen.setdefault("shots",{}).update({str(n):nonce for n in selected})
    write_json(stage/GEN,gen)
    d=post.state(stage)
    removed={k:v for k,v in d["sources"].items() if clear_video and (mode=="video" or (v.get("shot") or {}).get("episode") in selected)}
    keep_sources={k:v for k,v in d["sources"].items() if k not in removed}
    selected_sources={k for k,v in d["sources"].items() if (v.get("shot") or {}).get("episode") in selected}
    exports=[v for v in d["exports"] if mode=="video" or v.get("episode") in selected or bool(set(v.get("sources",[]))&set(removed)) or (v.get("episode") is None and bool(v.get("sources")) and set(v["sources"])<=selected_sources)]
    keep_exports=[v for v in d["exports"] if v not in exports]
    retained_paths={v["path"] for v in [*keep_sources.values(),*keep_exports]}
    for v in [*removed.values(),*exports]:
        if v["path"] not in retained_paths:remove_rel(stage,v["path"])
    post.save(stage,{**d,"sources":keep_sources,"exports":keep_exports})
    # Identify post artifacts by their authoritative episode and analysis IDs.
    aids=set()
    for folder in stage.glob("GEMINI_ANALYSIS_*"):
        if not folder.is_dir():continue
        meta=analysis_meta(folder)
        if mode=="video" or meta.get("episode") in selected:
            if isinstance(meta.get("analysis_id"),str):aids.add(meta["analysis_id"])
            remove(folder)
    for folder in stage.iterdir():
        if not folder.is_dir():continue
        if folder.name.startswith(("FRAME_PREVIEW_","FRAME_STILLS_","EXPORT_")):
            meta=read_json(folder/"FRAME_EDIT_PLAN.json",{}) or read_json(folder/"PROJECT_ARTIFACT.json",{}) or {}
            aid=(meta.get("plan") or {}).get("analysis_id",meta.get("analysis_id"))
            keep_here=any(Path(path).parts and Path(path).parts[0]==folder.name for path in retained_paths)
            matched=meta.get("episode") in selected or aid in aids or any(Path(v["path"]).parts[0]==folder.name for v in exports)
            if not keep_here and (mode=="video" or matched):remove(folder)
    qa=frame.load_qa(stage)
    for n in selected:qa.pop(str(n),None)
    if (stage/"FRAME_QA.json").exists():write_json(stage/"FRAME_QA.json",qa)
    if clear_video:
        tasks=set()
        for b in list(shots.bindings(stage)):
            if b["episode"] not in selected:continue
            tasks.add(b["task"])
            stem=f"ep-{b['episode']}-sc-{b['scene']}"+("" if b["version"]==1 else f"-v{b['version']}")
            remove(stage/(stem+".binding.json"))
        if mode=="video":
            for path in stage.glob("shot-*"):
                if path.is_file():remove(path)
        else:
            for t in tasks:
                for path in stage.glob(t+".*"):
                    if path.is_file():remove(path)
        for h in removed:
            for path in stage.glob("frame-"+h+"-*"):
                if path.is_file():remove(path)
        index=shots.read(stage)
        for t in tasks:index.pop(t,None)
        if (stage/shots.INDEX).exists():shots.save(stage,index if mode!="video" else {})
        if (stage/auto.QUEUE).exists():
            q=auto.read(stage)
            for n in selected:q["episodes"].pop(str(n),None)
            auto.write(stage,q)
    pause(stage)
    return sorted(selected)

def create_stage(base,root,p,aspect,mode,ep,snapshot_id):
    h=home(base,root.name);h.mkdir(parents=True,exist_ok=True)
    pack=safe(h/snapshot_id);pack.mkdir()
    stage=pack/"STAGE"
    if mode in ("all","delete"):
        stage.mkdir()
        nonce=uuid.uuid4().hex
        write_json(stage/GEN,{"master":nonce,"shots":{str(n):nonce for n in episodes(p)},"post":{str(n):nonce for n in episodes(p)}})
        if mode=="delete":write_json(stage/DELETED,{"deleted_at":now(),"snapshot_id":snapshot_id})
        selected=episodes(p)
    else:
        # Full old workspace will be renamed into trash. Copy retained files;
        # no hardlinks (immutable archive must not share mutable file contents).
        tree_safe(root)
        try:
            shutil.copytree(root,stage,symlinks=False)
            selected=prune(stage,p,mode,ep)
        except BaseException:
            if stage.exists():shutil.rmtree(stage)
            raise
    return h,pack,stage,selected
def rename_workspace(source,target):
    """Retry transient Windows sharing violations; never overwrite a destination."""
    import time
    for attempt in range(9):
        safe(source);safe(target)
        if not source.is_dir():raise FileNotFoundError(str(source))
        if target.exists():raise FileExistsError(str(target))
        try:
            source.rename(target)
            return
        except OSError as exc:
            if getattr(exc,"winerror",None) not in (5,32,33) or attempt==8:raise
            time.sleep(min(0.15*(2**attempt),1.5))

def swap(h,pack,stage,root,meta):
    write_json(pack/"MANIFEST.json",meta)
    write_json(h/"PENDING.json",{"snapshot_id":pack.name,"project_id":root.name})
    moved=False
    try:
        rename_workspace(root,pack/"WORKSPACE");moved=True
        rename_workspace(stage,root)
    except BaseException:
        if moved and not root.exists() and (pack/"WORKSPACE").exists():rename_workspace(pack/"WORKSPACE",root)
        # Leave journal on disk if rollback itself failed.
        if root.exists() and not (pack/"WORKSPACE").exists():(h/"PENDING.json").unlink(missing_ok=True)
        raise
    (h/"PENDING.json").unlink()
def reset(base,root,p,aspect,data,pilot):
    mode=data.get("mode");ep=data.get("episode")
    if mode not in MODES or data.get("confirm") is not True:raise ValueError("Xác nhận phạm vi làm lại")
    if mode in ("post","episode") and ep not in episodes(p):raise ValueError("Chọn đúng tập phim")
    if pending(base,root.name):raise ValueError("Có thao tác dở dang. Khôi phục checkpoint trước.")
    if deleted(root) and mode!="all":raise ValueError("Dự án trong thùng rác. Khôi phục hoặc làm lại toàn bộ.")
    tree_safe(root)
    pause(root)
    master.recover_legacy(root,root.name,p.get("masterAssets",[]),pilot)
    busy=blockers(root)
    if busy:raise ValueError("Đã tạm dừng hàng đợi. Chờ xác minh nhiệm vụ: "+"; ".join(busy[:4]))
    sid=uuid.uuid4().hex
    h,pack,stage,selected=create_stage(base,root,p,aspect,mode,ep,sid)
    meta={"project_id":root.name,"snapshot_id":sid,"title":str(p.get("title",""))[:300],"aspect":aspect,"mode":mode,"episode":ep if mode in ("post","episode") else None,"created_at":now(),"project":p}
    swap(h,pack,stage,root,meta)
    return {"state":"PROJECT_RESET","root":str(root),"snapshot_id":sid,"episodes":selected,"mode":mode,"deleted":mode=="delete"}
def restore(base,data,pilot):
    project=data.get("project_id");sid=data.get("snapshot_id")
    if data.get("confirm") is not True or not isinstance(project,str) or not PROJECT.fullmatch(project) or not isinstance(sid,str) or not SNAP.fullmatch(sid):raise ValueError("Xác nhận bản sao cần khôi phục")
    h=home(base,project);pack=safe(h/sid);meta=read_json(pack/"MANIFEST.json")
    if not isinstance(meta,dict) or meta.get("snapshot_id")!=sid or meta.get("project_id")!=project:raise ValueError("Không tìm thấy bản sao")
    p,aspect=meta["project"],meta["aspect"]
    if project!="muse-direct-"+pilot.digest({"project":p,"aspect":aspect})[:24]:raise ValueError("Bản sao không đúng dự án")
    root=safe(base/project)
    if pending(base,project):raise ValueError("Khôi phục checkpoint dở dang trước")
    if not root.is_dir():raise ValueError("Không tìm thấy workspace hiện tại")
    tree_safe(root);pause(root)
    busy=blockers(root)
    if busy:raise ValueError("Đã dừng hàng đợi. Còn nhiệm vụ chưa kết thúc: "+"; ".join(busy[:4]))
    source=safe(pack/"WORKSPACE");tree_safe(source)
    new=uuid.uuid4().hex;backup=safe(h/new);backup.mkdir()
    stage=backup/"STAGE"
    if deleted(source):raise ValueError("Bản sao này là trạng thái đã xóa; chọn bản có dữ liệu")
    try:
        shutil.copytree(source,stage,symlinks=False);pause(stage)
        gen=generations(stage);nonce=uuid.uuid4().hex
        gen.setdefault("post",{}).update({str(n):nonce for n in episodes(p)})
        write_json(stage/GEN,gen)
    except BaseException:
        if stage.exists():shutil.rmtree(stage)
        raise
    old={"project_id":project,"snapshot_id":new,"title":str(p.get("title",""))[:300],"aspect":aspect,"mode":"before_restore","episode":None,"created_at":now(),"project":p}
    swap(h,backup,stage,root,old)
    return {"state":"PROJECT_RESTORED","root":str(root),"project":p,"aspect":aspect,"episodes":episodes(p),"snapshot_id":sid,"backup_id":new}
def repair(base,root):
    h=home(base,root.name);j=read_json(h/"PENDING.json")
    if not j:return {"state":"PROJECT_REPAIRED","root":str(root)}
    sid=j.get("snapshot_id")
    if not isinstance(sid,str) or not SNAP.fullmatch(sid) or j.get("project_id")!=root.name:raise ValueError("Journal không hợp lệ")
    pack=safe(h/sid);archive=safe(pack/"WORKSPACE")
    if not root.exists():
        tree_safe(archive);rename_workspace(archive,root)
    tree_safe(root);pause(root)
    (h/"PENDING.json").unlink()
    return {"state":"PROJECT_REPAIRED","root":str(root),"deleted":deleted(root)}
