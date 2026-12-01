"""Offline Windows workspace relocation. Local only; never uploads data.

Physical folders move to the numbered workspace. NTFS junctions retain exact
legacy absolute paths in DB/receipts. Cross-volume originals are retained
as rollback copies; no recursive removal of either source or destination.
"""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, socket, sqlite3, stat, subprocess, sys, uuid
from pathlib import Path
from contextlib import ExitStack
from filelock import FileLock

REPARSE=0x400
GROUPS=("02. DATA","03. MEDIA","04. OUTPUTS","05. GATEWAYS","06. RUNTIME","07. BACKUPS","08. LOGS","99. old")
def exists(p):return os.path.lexists(p)
def is_reparse(p):
    s=Path(p).lstat()
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s,"st_file_attributes",0)&REPARSE)
def hash_file(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def inventory(p):
    """No recursion through unreviewed junctions or symlinks."""
    p=Path(p)
    if not p.is_dir() or is_reparse(p):raise ValueError("UNSAFE_SOURCE_ROOT: "+str(p))
    h=hashlib.sha256();count=0;size=0
    def fail(e):raise e
    for root,dirs,files in os.walk(p,topdown=True,followlinks=False,onerror=fail):
        dirs.sort();files.sort();base=Path(root)
        for name in dirs+files:
            q=base/name
            if is_reparse(q):raise ValueError("UNREVIEWED_REPARSE_POINT: "+str(q))
            rel=q.relative_to(p).as_posix()
            if q.is_dir():row=["dir",rel]
            elif q.is_file():
                n=q.stat().st_size;row=["file",rel,n,hash_file(q)];count+=1;size+=n
            else:raise ValueError("UNSUPPORTED_FILE_TYPE")
            h.update(json.dumps(row,ensure_ascii=True,separators=(",",":")).encode()+b"\n")
    return {"sha256":h.hexdigest(),"files":count,"bytes":size}
def atomic(path,obj):
    path=Path(path);tmp=path.with_name(path.name+"."+uuid.uuid4().hex+".tmp")
    with tmp.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=True,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.STDOUT)
def offline():
    for port in (8766,18610):
        with socket.socket() as s:
            s.settimeout(.5)
            if s.connect_ex(("127.0.0.1",port))==0:raise RuntimeError("STOP_GATEWAY_FIRST_PORT_"+str(port))
def check_studio_locks(homes):
    # Existing Studio lock files are never removed. Release before directory
    # rename; operator must keep all Studio windows closed during migration.
    with ExitStack() as s:
        for p in homes:s.enter_context(FileLock(str(p/"studio_instance.lock"),timeout=0))
def junction(src,dst):
    src,dst=Path(src),Path(dst)
    if exists(src):raise RuntimeError("ALIAS_ALREADY_EXISTS")
    env=dict(os.environ,HP_LINK=str(src),HP_TARGET=str(dst))
    subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
        "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:HP_LINK -Target $env:HP_TARGET | Out-Null"],env=env,check=True)
    if not is_reparse(src) or not src.samefile(dst):raise RuntimeError("JUNCTION_VERIFY_FAILED")
def copy_tree(src,dst):
    # Copy attributes, timestamps and DACL; don't copy or follow junctions.
    # No /MIR, /PURGE, /MOVE, or credential output.
    r=subprocess.run(["robocopy",str(src),str(dst),"/E","/COPY:DATS","/DCOPY:DAT","/XJ","/R:0","/W:0","/NFL","/NDL","/NJH","/NJS","/NP"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if r.returncode>=8:raise RuntimeError("ROBOCOPY_FAILED_"+str(r.returncode))
def restore_record(row):
    src,dst,backup=(Path(row[k]) for k in ("source","target","backup"))
    # A partially copied destination is never treated as authoritative.
    if exists(src):
        if not is_reparse(src):
            if not exists(backup):
                # Source still intact; keep any failed copy for investigation.
                return
            raise RuntimeError("ROLLBACK_SOURCE_COLLISION")
        if not src.samefile(dst):raise RuntimeError("ROLLBACK_ALIAS_CHANGED")
        if inventory(dst)!=row["inventory"]:raise RuntimeError("ROLLBACK_DATA_CHANGED")
        os.rmdir(src)   # removes the junction itself, never its contents
    if exists(backup):
        if inventory(backup)!=row["inventory"]:raise RuntimeError("ROLLBACK_BACKUP_CHANGED")
        os.rename(backup,src)
    elif exists(dst):
        if inventory(dst)!=row["inventory"]:raise RuntimeError("ROLLBACK_TARGET_CHANGED")
        os.rename(dst,src)
    else:raise RuntimeError("ROLLBACK_DATA_NOT_FOUND")
    if inventory(src)!=row["inventory"]:raise RuntimeError("ROLLBACK_VERIFY_FAILED")
class Transaction:
    def __init__(self,report,link=junction,copy=copy_tree):
        self.path=Path(report);self.rows=[];self.link=link;self.copy=copy
    def save(self,state):
        atomic(self.path,{"schema":1,"state":state,"operations":self.rows})
    def relocate(self,src,dst):
        src,dst=Path(src),Path(dst)
        if not exists(src):return
        if is_reparse(src) or exists(dst):raise ValueError("SOURCE_ALIAS_OR_TARGET_COLLISION: "+str(src))
        before=inventory(src);dst.parent.mkdir(parents=True,exist_ok=True)
        if not src.stat().st_dev==dst.parent.stat().st_dev and shutil.disk_usage(dst.parent).free<before["bytes"]:
            raise RuntimeError("INSUFFICIENT_DESTINATION_SPACE")
        backup=src.with_name(src.name+".pre_migration_"+uuid.uuid4().hex[:12])
        row={"source":str(src),"target":str(dst),"backup":str(backup),"inventory":before,"state":"PREPARED"}
        self.rows.append(row);self.save("MOVING")
        if src.stat().st_dev==dst.parent.stat().st_dev:
            os.rename(src,dst)
        else:
            self.copy(src,dst)
            if inventory(dst)!=before or inventory(src)!=before:raise RuntimeError("COPY_HASH_MISMATCH")
            os.rename(src,backup)
        if inventory(dst)!=before:raise RuntimeError("MOVE_HASH_MISMATCH")
        self.link(src,dst)
        if not src.samefile(dst):raise RuntimeError("ALIAS_VERIFY_FAILED")
        row["state"]="LINKED";self.save("MOVING")
        print("VERIFIED:",src,"=>",dst,"FILES:",before["files"],flush=True)
    def rollback(self):
        for row in reversed(self.rows):
            if row["state"]=="ROLLED_BACK":continue
            restore_record(row);row["state"]="ROLLED_BACK";self.save("ROLLING_BACK")
        self.save("ROLLED_BACK")
def read_db(home):
    p=Path(home)/"studio.db"
    if not p.is_file():raise RuntimeError("EXISTING_DB_REQUIRED")
    # Windows read-only SQLite: no changes to rows, IDs or receipts.
    db=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=5)
    try:
        if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise RuntimeError("SQLITE_CHECK_FAILED")
        refs={}
        for table,columns in (("asset_library",("local_path",)),("shots",("media_path",)),("muse_jobs",("media_path",)),("scenes",("scene_video","storyboard_path"))):
            fields={x[1] for x in db.execute("PRAGMA table_info("+table+")")}
            for col in columns:
                if col not in fields:continue
                for (v,) in db.execute("SELECT "+col+" FROM "+table):
                    if not isinstance(v,str) or not v:continue
                    q=Path(v)
                    if not q.is_absolute():continue
                    refs[v]=q.is_file()
        return refs
    finally:db.close()
def inside(p,root):
    try:return Path(p).resolve().is_relative_to(Path(root).resolve())
    except (OSError,ValueError):return False
def has_test_reference(homes,refs,test):
    if any(inside(p,test) for r in refs.values() for p in r):return True
    needle=str(test).replace("\\","/").lower()
    # JSON, receipts, EDL, text paths. Conservative: unknown large records
    # defer archival rather than invalidate a persistent reference.
    for home in homes:
        for root,dirs,files in os.walk(home,followlinks=False):
            base=Path(root)
            dirs[:]=[d for d in dirs if d not in {"gateway","media","backups","__pycache__"} and not is_reparse(base/d)]
            for name in files:
                p=base/name
                if p.suffix.lower() not in {".json",".jsonl",".md",".txt",".edl",".xml",".yaml",".yml"}:continue
                if is_reparse(p) or p.stat().st_size>16*1024*1024:return True
                raw=p.read_text(encoding="utf-8",errors="replace").replace("\\\\","\\").replace("\\","/").lower()
                if needle in raw:return True
    return False
def plan(source,original,live,localapp):
    parent=source.parent
    data=parent/"02. DATA";media=parent/"03. MEDIA";out=parent/"04. OUTPUTS"
    gateways=parent/"05. GATEWAYS";runtime=parent/"06. RUNTIME";backups=parent/"07. BACKUPS";logs=parent/"08. LOGS"
    homes={"ORIGINAL":original,"LIVE_FILM":live}
    layout={"schema":1,"state":"VERIFIED","source":str(source),"workspaces":{}}
    moves=[]
    def add(src,dst):
        if exists(src):moves.append((src,dst))
    for key,home in homes.items():
        if not (home/"studio.db").is_file():raise RuntimeError("EXISTING_PROJECT_DB_REQUIRED: "+key)
        physical=data/key
        layout["workspaces"][key]={"logical":str(home),"physical":str(physical),"outputs":str(out/key)}
        add(home,physical)
        add(home/"media",media/key)
        add(home/"backups",backups/key)
        add(home/"diagnostics",logs/key/"diagnostics")
        add(home/"logs",logs/key/"logs")
        for p in sorted((home/"r8").glob("*/films")):
            add(p,out/key/"films"/p.parent.name)
        for p in sorted((home/"hf12").glob("*/drafts")):
            add(p,out/key/"drafts"/p.parent.name)
        for name in ("cache","temp","github_skills"):
            add(home/name,runtime/key/name)
    add(original/"gateway",gateways/"MUSE2API"/"gateway")
    for name in ("GPT2API_Gateway","GPT2API_AccountTest","Muse2API"):
        add(localapp/"HungPV"/name,gateways/("MUSE2API" if name=="Muse2API" else "GPT2API")/name)
    add(parent/"02. AI_MOVIE_FACTORY_DATA",backups/"MEGA08_PHASE1")
    # Never move tracked source/assets or the live Python venv. Ignored model
    # payloads may move, while a tracked manifest must remain in Git.
    tracked=set(os.fsdecode(x) for x in git(source,"ls-files","-z").split(b"\0") if x)
    models=source/"models"
    if models.is_dir() and not is_reparse(models):
        for p in sorted(models.iterdir()):
            rel=p.relative_to(source).as_posix()
            if not p.is_dir() or any(x==rel or x.startswith(rel+"/") for x in tracked):continue
            r=subprocess.run(["git","-C",str(source),"check-ignore","-q",rel],capture_output=True)
            if r.returncode==0:add(p,runtime/"models"/p.name)
    for src,dst in moves:
        if is_reparse(src) or exists(dst):raise RuntimeError("ALREADY_MOVED_OR_COLLISION: "+str(src))
        # A nested destination must never point outside the new root.
        if not inside(dst,parent):raise RuntimeError("DESTINATION_OUTSIDE_WORKSPACE")
    return layout,moves
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--root",required=True);ap.add_argument("--apply",action="store_true")
    a=ap.parse_args()
    if os.name!="nt":raise SystemExit("WINDOWS_REQUIRED")
    source=Path(a.root).resolve();parent=source.parent
    if source.name!="01. Muse Video" or parent.name!="10. AI_Film_Studio":raise SystemExit("MAIN_WORKSPACE_REQUIRED")
    if Path(os.fsdecode(git(source,"rev-parse","--show-toplevel")).strip()).resolve()!=source:raise SystemExit("WRONG_GIT_ROOT")
    if git(source,"status","--porcelain","--untracked-files=normal").strip():raise SystemExit("DIRTY_MAIN_SOURCE")
    original=Path.home()/"Documents"/"HungPV_AI_Movie_Studio_R1";live=parent/"CP07_LIVE_FILM_01_DATA"
    localapp=Path(os.environ["LOCALAPPDATA"]);homes=[original,live]
    config=parent/"02. DATA"/"workspace_paths.json"
    if exists(config):raise SystemExit("LAYOUT_ALREADY_PRESENT; no repeated relocation")
    layout,moves=plan(source,original,live,localapp)
    test=parent/"CP07_GPT_FIX01_TEST_02"
    for src,dst in moves:print("PLAN:",src,"=>",dst)
    print("Known runtime Python and tracked GPT source remain in main. FFmpeg stays at its current installation.")
    if not a.apply:
        print("PLAN_ONLY; no files changed");return
    offline();check_studio_locks(homes)
    before={str(p):read_db(p) for p in homes}
    archive_ok=exists(test) and not has_test_reference(homes,before,test)
    for name in GROUPS:
        p=parent/name
        if exists(p) and (not p.is_dir() or is_reparse(p)):raise RuntimeError("UNSAFE_WORKSPACE_FOLDER")
        p.mkdir(exist_ok=True)
    # Reject all unknown reparse points BEFORE moving the first directory.
    for src,dst in moves:inventory(src)
    offline();check_studio_locks(homes)
    folder=parent/"07. BACKUPS"/("migration_"+uuid.uuid4().hex[:12]);folder.mkdir()
    # Backup DBs independently before physical relocation.
    for i,p in enumerate(homes):
        db=sqlite3.connect((p/"studio.db").resolve().as_uri()+"?mode=ro",uri=True)
        backup=sqlite3.connect(folder/("studio_%d.sqlite3"%i))
        try:
            db.backup(backup)
            if backup.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise RuntimeError("BACKUP_DB_FAILED")
        finally:backup.close();db.close()
    tx=Transaction(folder/"migration_journal.json");tx.save("PREPARED")
    with FileLock(str(parent/"02. DATA"/"migration.lock"),timeout=0):
        try:
            for src,dst in moves:
                offline();tx.relocate(src,dst)
            for key,entry in layout["workspaces"].items():
                home=Path(entry["logical"])
                if read_db(home)!=before[str(home)]:raise RuntimeError("DB_MEDIA_REFERENCE_CHANGED")
                # If no existing media directory, establish a new empty one
                # through the same transaction rather than changing legacy paths.
                for src,dst in ((home/"media",parent/"03. MEDIA"/key),(home/"backups",parent/"07. BACKUPS"/key),(home/"diagnostics",parent/"08. LOGS"/key/"diagnostics")):
                    if not exists(src):
                        src.mkdir(parents=True,exist_ok=False);tx.relocate(src,dst)
                Path(entry["outputs"]).mkdir(parents=True,exist_ok=True)
            if not (original/"gateway"/"muse2api"/".env").is_file():raise RuntimeError("MUSE_CONFIG_MISSING")
            atomic(config,layout)
            tx.save("VERIFIED")
        except BaseException:
            # Do not roll back after subsequent live writes; this path is
            # only for failures inside the closed/offline migration.
            if config.exists():config.unlink()
            try:tx.rollback()
            except Exception:print("ROLLBACK_REVIEW_REQUIRED:",tx.path,file=sys.stderr)
            raise
    archive="NOT_PRESENT"
    if exists(test):
        archive="DEFERRED_REFERENCES_OR_UNREGISTERED"
        if archive_ok:
            try:
                if not is_reparse(test) and not git(test,"status","--porcelain","--untracked-files=normal").strip():
                    listing=os.fsdecode(git(source,"worktree","list","--porcelain")).splitlines()
                    registered=any(line.startswith("worktree ") and Path(line[9:]).resolve()==test.resolve() for line in listing)
                    target=parent/"99. old"/test.name
                    if registered and not exists(target):
                        git(source,"worktree","move",str(test),str(target))
                        archive="ARCHIVED_GIT_WORKTREE"
            except (OSError,subprocess.CalledProcessError):archive="DEFERRED_GIT_MOVE_FAILED"
    atomic(folder/"migration_summary.json",{"schema":1,"state":"STORAGE_VERIFIED","worktree":archive,
        "db_reference_counts":{k:{"total":len(v),"existing":sum(v.values())} for k,v in before.items()},
        "cross_volume_rollback_copies":[r["backup"] for r in tx.rows if exists(Path(r["backup"]))],
        "live_acceptance":False})
    print("STORAGE MIGRATION VERIFIED; worktree:",archive)
    print("REPORT:",folder)
    print("Keep cross-volume rollback copies until real production is accepted.")
if __name__=="__main__":main()
