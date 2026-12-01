"""AI Review Sync: local, opt-in, data-minimized review publication.

No network calls, no external agent, no review-driven execution. Existing
diagnostics and SQLite ledgers remain authoritative. This is a projection,
not a second production event store.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import traceback
import zipfile
from pathlib import Path, PurePosixPath
from contextlib import closing
from .diagnostics import category

SCHEMA=1
FOLDERS=("01. SOURCE","02. PROJECT_MEMORY","03. ERROR_REPORTS","04. TEST_RESULTS",
         "05. GPT_HANDOFF","06. GEMINI_REVIEW","07. RESOLUTION","08. CURRENT_STATUS")
LIMIT=200
MAX_BLOB=2_000_000
MAX_ARCHIVE=40_000_000
BUNDLE_BYTES=400_000
TEXT_EXT={".py",".ps1",".bat",".cmd",".md",".txt",".json",".toml",".yaml",".yml",
          ".ini",".cfg",".html",".css",".js",".ts",".svg",".xml"}
SECRET_PATTERNS=(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    r"\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{24,}|gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{25,}|AIza[A-Za-z0-9_-]{35})\b",
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b",
    r"https?://[^/\s:@]+:[^/\s@]+@",
    r"(?im)^[ \t]*(?:[A-Za-z0-9_]*(?:PASSWORD|SECRET|TOKEN|API_KEY|COOKIE|AUTHORIZATION|PROXY_PASS)[A-Za-z0-9_]*)\s*[:=]\s*['\x22][^'\x22\r\n]{12,}['\x22]",
)
SECRET_RE=[re.compile(x) for x in SECRET_PATTERNS]
ID_RE=re.compile(r"(?:MOV_[A-F0-9]{10}|J_[A-F0-9]{10,24}|WORK_[A-F0-9]{18}|(?:SC|SH)[0-9]{3,5}(?:_SH[0-9]{3,5})?|S\d{2}E\d{2})\Z")
TIMESTAMP_RE=re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:?\d\d)?\Z")
HEX_RE=re.compile(r"[0-9a-f]{40}\Z")
COMMIT_UNVERIFIED="UNVERIFIED"
R8_STAGES={"MUSE_SUBMIT_ERROR","MUSE_POLL_ERROR","MUSE_IDENTITY_CONFLICT","MUSE_REVIEW_LOOKUP","QC_FAIL","QC_FAILED","STATE"}
FAIL_RUN={"REVIEW_REQUIRED","BLOCKED","FAILED","ERROR","INTERRUPTED"}
JOB_BAD={"FAILED","ERROR","UNKNOWN","REFUSED","PREFLIGHT_FAILED","CANCELLED","CANCELED","LEGACY_REVIEW"}
AI_BAD={"FAILED","UNKNOWN","REFUSED"}
PROGRESS_BAD={"FAILED","INTERRUPTED"}
PROVIDERS={"GPT","MUSE","CLAUDE","GEMINI"}
CATEGORIES={"MUSE_SUBMIT","MUSE_GATEWAY","MUSE_SESSION","PROXY_TEST","PROXY_SAVE","PROXY_IMPORT",
            "ACCOUNT_POOL","DIAGNOSTIC","GPT","MUSE","GATEWAY_STOP","GATEWAY_START",
            "AUDIO_QC","QC","RENDER","BACKGROUND_TASK","MUSE_DOWNLOAD","MUSE_POLL"}
_lock=threading.RLock()
_current=None

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def json_bytes(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode("utf-8")

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def git(source,*args):
    return subprocess.check_output(["git","-C",str(source),*args],stderr=subprocess.DEVNULL)

def commit_at(source):
    try:
        c=git(source,"rev-parse","HEAD").decode("ascii").strip()
        if HEX_RE.fullmatch(c):
            return c
    except (OSError,ValueError,subprocess.SubprocessError):
        pass
    return COMMIT_UNVERIFIED

def safe_id(value):
    s=str(value or "")
    return s if ID_RE.fullmatch(s) else ""

def correlation(value):
    # Opaque, non-authentication correlation ID; no account labels, emails,
    # raw provider request/task IDs or proxy details in the exported report.
    return digest(str(value).encode("utf-8"))[:20] if value else ""

def timestamp(value):
    return value if isinstance(value,str) and TIMESTAMP_RE.fullmatch(value) else ""

def classify(value):
    # Reuse the existing local diagnostic classification without exporting raw
    # free text. Additional fixed categories are indications, not root causes.
    text=str(value or "").lower()
    for needles,code in (
        (("browser_start","browser start","browser failure","browser failed"),"BROWSER_START_INDICATED"),
        (("session_renew","session expired","session renewal"),"SESSION_RENEW_INDICATED"),
        (("refused","refusal","không thể thực hiện"),"REFUSAL_INDICATED"),
        (("d_storage_","acl_verify","permission denied"),"STORAGE_OR_PERMISSION_INDICATED"),
        (("ffmpeg","ffprobe"),"MEDIA_TOOL_INDICATED"),
        (("continuity",),"CONTINUITY_INDICATED"),
        (("schema","json decode"),"STRUCTURE_INDICATED"),
        (("gpt_chat_only_policy","model_not_discovered","model_not_allowed"),"MODEL_POLICY_INDICATED"),
        (("review_required","review_blocking_errors"),"REVIEW_GATE_INDICATED"),
        (("gateway_database_changed","job_identity_mismatch","identity_conflict"),"IDENTITY_CONFLICT_INDICATED"),
        (("network_or_tls_error","gateway_unreachable"),"CONNECTION_INDICATED"),
        (("contracterror","contract_error","contract mismatch"),"CONTRACT_INDICATED"),
        (("routeerror","route_error","route blocked"),"ROUTING_INDICATED"),
        (("qc_fail","qc failed"),"QC_FAILURE_INDICATED"),
    ):
        if any(n in text for n in needles):
            return code
    return category(value) or "UNCLASSIFIED"

def safe_status(value, allowed):
    s=str(value or "").upper()
    return s if s in allowed else "OTHER"

def source_file_allowed(name):
    p=PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
        return False
    if any(x.lower() in {".git",".venv","venv","__pycache__","node_modules","data","backups","logs","media","outputs"} for x in p.parts):
        return False
    if any(x.lower().startswith((".env","cookies.","credentials.","secrets.","token.","account_state.","proxy_password")) for x in p.parts):
        return False
    return p.suffix.lower() in TEXT_EXT or p.name in (".gitignore",".gitattributes")

def source_text(raw):
    if len(raw)>MAX_BLOB or b"\0" in raw:
        return None,"NON_TEXT_OR_SIZE"
    try:
        text=raw.decode("utf-8-sig")
    except UnicodeError:
        return None,"ENCODING_UNSUPPORTED"
    if any(pattern.search(text) for pattern in SECRET_RE):
        return None,"POTENTIAL_SECRET_LITERAL"
    return text,None

class Review:
    def __init__(self,workspace,source,commit):
        self.workspace=Path(workspace).resolve()
        self.source=Path(source).resolve()
        self.root=self.workspace/"09. AI_REVIEW"
        if self.source.parent!=self.workspace:
            raise ValueError("REVIEW_WORKSPACE_SOURCE_MISMATCH")
        self.commit=commit if HEX_RE.fullmatch(commit) else COMMIT_UNVERIFIED

    def safe_path(self,path):
        p=Path(path).absolute()
        # Review data must stay in a real local folder; never write through
        # a Drive-supplied symlink/junction, including existing file targets.
        if not p.is_relative_to(self.root) or p.resolve()!=p:
            raise PermissionError("REVIEW_UNEXPECTED_PATH")
        return p

    def init_dirs(self):
        self.safe_path(self.root).mkdir(exist_ok=True)
        for folder in FOLDERS:
            self.safe_path(self.root/folder).mkdir(exist_ok=True)

    def write(self,path,value):
        return self.write_bytes(path,json_bytes(value))

    def write_bytes(self,path,raw,*,immutable=False):
        path=self.safe_path(path)
        self.safe_path(path.parent).mkdir(parents=True,exist_ok=True)
        with _lock:
            if path.is_file() and path.stat().st_size==len(raw) and path.read_bytes()==raw:
                return False
            if immutable and path.exists():raise ValueError('REVIEW_IMMUTABLE_BUNDLE_CONFLICT')
            fd,tmp=tempfile.mkstemp(prefix=".review-",dir=path.parent)
            try:
                with os.fdopen(fd,"wb") as f:
                    f.write(raw);f.flush();os.fsync(f.fileno())
                os.replace(tmp,path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        return True

    def incident(self,kind,payload):
        # Payloads must be constructed by fixed projections below, never raw
        # logs or arbitrary user/remote dictionaries.
        obj={"schema":SCHEMA,"kind":kind,"observed_commit":self.commit,
             "event_origin_commit":"NOT_RECORDED_BY_LEGACY_LEDGER",**payload}
        identity=dict(obj)
        if kind in ("MUSE_JOB","WORKFLOW_FAILURE","AI_EXCHANGE_FAILURE","R8_FAILURE_EVENT"):
            identity.pop("observed_commit",None)  # Keep first observation across upgrades.
        # Keep historical reports intact and avoid duplicates from the old
        # projection in which media kind overwrote the incident envelope.
        key=digest(json_bytes(identity))[:32]
        path=self.safe_path(self.root/"03. ERROR_REPORTS"/(key+".json"))
        with _lock:
            if path.exists():return False
            if kind == "MUSE_JOB" and "media_kind" in identity:
                old = dict(identity)
                old["kind"] = old.pop("media_kind")
                old_key = digest(json_bytes(old))[:32]
                if self.safe_path(self.root/"03. ERROR_REPORTS"/(old_key+".json")).exists():return False
            return self.write(path,{"report_id":key,**obj})

    def exception(self,exc,tb=None,stage="UI_EXCEPTION"):
        frames=[]
        for f in traceback.extract_tb(tb or getattr(exc,"__traceback__",None))[-24:]:
            try:
                p=Path(f.filename).resolve().relative_to(self.source).as_posix()
            except (OSError,ValueError):
                continue
            if source_file_allowed(p):
                frame={"file":p,"line":f.lineno}
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,120}",f.name):frame["function"]=f.name
                frames.append(frame)
        # Never serialize exception message, stack source line, locals or
        # third-party absolute path. Category is only a fixed code.
        name=type(exc).__name__ if isinstance(exc,BaseException) else "UnstructuredError"
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,80}",name):
            name="Exception"
        return self.incident(stage,{"error_type":name,"category":classify(exc),"frames":frames,
                                    "event_origin_commit":self.commit})

    def collect(self,db_path):
        db_path=Path(db_path).resolve()
        if not db_path.is_relative_to(self.workspace) or not db_path.is_file():
            raise ValueError("REVIEW_DATABASE_PATH_INVALID")
        counts={}
        digest_rows=[]
        new=0
        with closing(sqlite3.connect(db_path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            specs=[
                ("muse_jobs","MUSE_JOB", "SELECT id,project_id,shot_id,kind,status,error,created_at,provider_jobid FROM muse_jobs WHERE UPPER(status) IN ("+','.join('?' for _ in JOB_BAD)+") ORDER BY updated_at DESC LIMIT ?",tuple(sorted(JOB_BAD)),
                 lambda r:{"job_id":safe_id(r["id"]),"project_id":safe_id(r["project_id"]),"shot_id":safe_id(r["shot_id"]),"job_ref":correlation(r["id"]),"remote_task_ref":correlation(r["provider_jobid"]),"media_kind":safe_status(r["kind"],{"VIDEO","IMAGE","AUDIO","TEXT"}),"state":safe_status(r["status"],JOB_BAD),"category":classify(r["error"]),"created_at":timestamp(r["created_at"])}),
                ("workflow_progress","WORKFLOW_FAILURE","SELECT work_id,project_id,item_id,category,state,detail,created_at FROM workflow_progress WHERE state IN (?,?) ORDER BY updated_at DESC LIMIT ?",("FAILED","INTERRUPTED"),
                 lambda r:{"work_id":safe_id(r["work_id"]),"work_ref":correlation(r["work_id"]),"project_id":safe_id(r["project_id"]),"item_id":safe_id(r["item_id"]),"work_category":safe_status(r["category"],CATEGORIES),"state":safe_status(r["state"],PROGRESS_BAD),"category":classify(r["detail"]),"created_at":timestamp(r["created_at"])}),
                ("ai_exchanges","AI_EXCHANGE_FAILURE","SELECT exchange_id,project_id,provider,state,send_boundary,error_code,created_at,request_bytes,response_bytes FROM ai_exchanges WHERE state IN (?,?,?) ORDER BY updated_at DESC LIMIT ?",("FAILED","UNKNOWN","REFUSED"),
                 lambda r:{"exchange_ref":correlation(r["exchange_id"]),"project_id":safe_id(r["project_id"]),"provider":safe_status(r["provider"],PROVIDERS),"state":safe_status(r["state"],AI_BAD),"send_boundary":r["send_boundary"]==1,"category":classify(r["error_code"]),"created_at":timestamp(r["created_at"]),"request_bytes":r["request_bytes"] if type(r["request_bytes"]) is int else None,"response_bytes":r["response_bytes"] if type(r["response_bytes"]) is int else None}),
                ("r8_control_events","R8_FAILURE_EVENT","SELECT id,project_id,run_id,ts,stage,target,job_id,detail FROM r8_control_events WHERE (stage IN ("+','.join('?' for _ in R8_STAGES-{"STATE"})+")) OR (stage='STATE' AND detail IN ("+','.join('?' for _ in FAIL_RUN)+")) ORDER BY id DESC LIMIT ?",tuple(sorted(R8_STAGES-{"STATE"}))+tuple(sorted(FAIL_RUN)),
                 lambda r:{"event_id":r["id"] if type(r["id"]) is int else None,"project_id":safe_id(r["project_id"]),"run_ref":correlation(r["run_id"]),"time":timestamp(r["ts"]),"stage":safe_status(r["stage"],R8_STAGES),"target":safe_id(r["target"]),"job_id":safe_id(r["job_id"]),"run_state":safe_status(r["detail"],FAIL_RUN) if r["stage"]=="STATE" else None,"category":classify(r["detail"])})
            ]
            for table,kind,sql,args,projection in specs:
                if table not in tables:
                    counts[table]="TABLE_NOT_PRESENT"
                    continue
                rows=db.execute(sql,(*args,LIMIT)).fetchall()
                counts[table]=len(rows)
                for row in rows:
                    projected=projection(row)
                    new+=int(self.incident(kind,projected))
                    # Rebuild from fixed read-only projections, never consume a
                    # Drive-supplied report or include raw error strings.
                    digest_rows.append({"kind":kind,**projected})
        # No continually rewritten timestamps; repeated scans are idempotent.
        self.write(self.root/"08. CURRENT_STATUS"/"REPORT_COVERAGE.json",
                   {"schema":SCHEMA,"observed_commit":self.commit,"recent_failure_rows":counts,
                    "per_table_limit":LIMIT,"scope":"Studio persisted failure states and R8 selected error events; not raw gateway logs, transient unpersisted states or all QC evidence",
                    "origin_commit_limitation":"Historical ledger rows do not establish event-time commit."})
        lines=['OBSERVED COMMIT '+self.commit,'RECENT PERSISTED FAILURES; legacy event-time commit not recorded.','Counts may include different ledgers for the same incident.','']
        for row in digest_rows:
            lines.append(' | '.join(str(row.get(k) or '-') for k in ('kind','project_id','job_id','work_id','provider','state','stage','category','created_at','time')))
        self.write_bytes(self.root/'03. ERROR_REPORTS'/'INCIDENTS_DIGEST.txt',('\n'.join(lines)+'\n').encode('utf-8'))
        return new

def enabled_review(source):
    if os.environ.get("QT_QPA_PLATFORM")=="offscreen":
        return None
    source=Path(source).resolve()
    workspace=source.parent
    if os.environ.get("HUNGPV_D_STORAGE_ROOT")!=str(workspace):
        return None
    try:
        marker=workspace/"02. DATA"/"ai_review_enabled.json"
        if marker.resolve()!=marker or not marker.is_file():
            return None
        if json.loads(marker.read_text(encoding="utf-8"))!={"schema":SCHEMA,"enabled":True}:
            return None
        review=Review(workspace,source,commit_at(source))
        if review.commit==COMMIT_UNVERIFIED:
            return None
        review.init_dirs()
        return review
    except Exception:
        return None

def start(source):
    global _current
    _current=enabled_review(source)
    return _current

def record_exception(exc,tb=None,stage="UI_EXCEPTION"):
    if _current is not None:
        try:_current.exception(exc,tb,stage)
        except Exception:pass  # review availability cannot break production

def publish_source(review):
    """Immutable commit-specific text bundles; no working-tree/untracked copy."""
    if review.commit==COMMIT_UNVERIFIED:
        raise ValueError("REVIEW_COMMIT_REQUIRED")
    review.init_dirs()
    raw=git(review.source,"archive","--format=zip",review.commit)
    if len(raw)>MAX_ARCHIVE:
        raise ValueError("REVIEW_ARCHIVE_TOO_LARGE")
    records=[]
    groups={"source":[],"docs":[]}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist())>MAX_ARCHIVE*4:
            raise ValueError("REVIEW_EXPANDED_ARCHIVE_TOO_LARGE")
        for item in sorted(z.infolist(),key=lambda x:x.filename):
            if item.is_dir():continue
            name=item.filename
            # Never copy symlink payload or unknown file type.
            mode=(item.external_attr>>16)&0o170000
            if mode not in (0,0o100000) or not source_file_allowed(name):
                records.append({"path":name,"state":"EXCLUDED_PATH_OR_TYPE"})
                continue
            if item.file_size>MAX_BLOB:
                records.append({"path":name,"state":"EXCLUDED_SIZE"})
                continue
            data=z.read(item)
            text,reason=source_text(data)
            if reason:
                records.append({"path":name,"state":reason})
                continue
            group="docs" if name.startswith("PROJECT_MEMORY/") or name in ("AGENTS.md","README.md","CLAUDE.md","GEMINI.md") else "source"
            groups[group].append((name,text,digest(data)))
    with _lock:
        for group,items in groups.items():
            folder=review.root/("01. SOURCE" if group=="source" else "02. PROJECT_MEMORY")/review.commit
            review.safe_path(folder).mkdir(parents=True,exist_ok=True)
            # Bundles are plaintext for chat-based readers, grouped by commit.
            # No gigantic single bundle or claim of full context ingestion.
            parts=[];size=0;index=1
            def flush():
                nonlocal parts,size,index
                if not parts:return
                filename=f"{group.upper()}_{index:03d}.txt"
                p=review.safe_path(folder/filename)
                body=("COMMIT "+review.commit+"\n\n"+"".join(parts)).encode("utf-8")
                if p.exists():
                    if p.read_bytes()!=body:raise ValueError("REVIEW_IMMUTABLE_BUNDLE_CONFLICT")
                else:
                    fd,tmp=tempfile.mkstemp(prefix=".review-",dir=folder)
                    try:
                        with os.fdopen(fd,"wb") as f:f.write(body);f.flush();os.fsync(f.fileno())
                        os.replace(tmp,p)
                    finally:
                        if os.path.exists(tmp):os.unlink(tmp)
                parts=[];size=0;index+=1
            for name,text,sha in items:
                numbered="\n".join(f"{n:04d}: {line}" for n,line in enumerate(text.splitlines(),1))
                entry="\n==================== FILE: "+name+" ====================\n"+numbered+"\n"
                n=len(entry.encode("utf-8"))
                if parts and size+n>BUNDLE_BYTES:flush()
                records.append({"path":name,"state":"PUBLISHED","sha256":sha,
                                "bundle":folder.parent.name+"/"+review.commit+f"/{group.upper()}_{index:03d}.txt"})
                parts.append(entry);size+=n
            flush()
        manifest={"schema":SCHEMA,"commit":review.commit,"files":sorted(records,key=lambda x:x["path"]),
                  "published":sum(x["state"]=="PUBLISHED" for x in records),
                  "excluded":sum(x["state"]!="PUBLISHED" for x in records),
                  "limitations":"Committed text allowlist and heuristic secret scan only; not proof of absence of sensitive data or full model ingestion. Review before cloud sync."}
        review.write(review.root/"08. CURRENT_STATUS"/("SOURCE_MANIFEST_"+review.commit+".json"),manifest)
        # Index only published paths. Raw git diffs can reveal deleted secrets;
        # never publish the unsanitized diff or names from excluded paths.
        rows=['COMMIT '+review.commit,'PUBLISHED FILE INDEX (original line numbers inside bundles)','']
        rows.extend(r['path']+' -> '+r['bundle'] for r in manifest['files'] if r['state']=='PUBLISHED')
        try:
            parent=git(review.source,'rev-parse',review.commit+'^').decode('ascii').strip()
            if not HEX_RE.fullmatch(parent):raise ValueError('INVALID_PARENT')
            changed=set(git(review.source,'diff','--name-only','-z','--no-renames',parent,review.commit).decode('utf-8').split('\0'))
            rows.extend(['','PARENT '+parent,'CHANGED PUBLISHED PATHS (no raw/deleted contents):'])
            rows.extend(r['path'] for r in manifest['files'] if r['state']=='PUBLISHED' and r['path'] in changed)
        except (OSError,ValueError,UnicodeError,subprocess.SubprocessError):
            rows.extend(['','PARENT DIFF UNAVAILABLE'])
        review.write_bytes(review.root/'01. SOURCE'/review.commit/'00_INDEX_AND_DIFF.txt',('\n'.join(rows)+'\n').encode('utf-8'),immutable=True)
    return manifest
