"""Local Muse test workstation. Uses the installed Center SDK, never direct provider APIs."""
import argparse, hashlib, json, os, re, secrets, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SDK = Path(r"D:\HUNGPV_AI_GATEWAY_CONTROL_HUB_PRO\CONNECT_SDK\MUSE_CENTER_PRO_V1")
HTML = Path(__file__).resolve().parents[1] / "web" / "muse_movie_factory.html"
TOOL = "movie"
ALLOWED_DURATIONS = (5, 6, 8, 10)
ASPECTS = {"16:9": (1280, 720), "9:16": (720, 1280)}
lock = threading.Lock()

def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()

def save_new(path, obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)
    with path.open("x", encoding="utf-8") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())

def prepare_spec(data):
    p, aspect = data["project"], data["aspect"]
    if aspect not in ASPECTS or not isinstance(p, dict):
        raise ValueError("Invalid project or aspect")
    ep, sc = data["episode"], data["scene"]
    matches = [s for e in p["episodes"] if e["episodeNumber"] == ep for s in e["scenes"] if s["sceneNumber"] == sc]
    if len(matches) != 1:
        raise ValueError("Ambiguous shot")
    s = matches[0]
    duration = s.get("durationSeconds", 10)
    if type(duration) is not int or duration not in ALLOWED_DURATIONS:
        raise ValueError("SDK pilot supports 5, 6, 8 or 10 seconds")
    prompt = s["videoPrompt"]
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt)>200000:
        raise ValueError("Invalid video prompt")
    assets = {a["name"]:a for a in p.get("masterAssets", [])}
    if len(assets) != len(p.get("masterAssets", [])):
        raise ValueError("Duplicate Master")
    # Nonvisual assets are not silently converted into images.
    refs = []
    for name in s.get("assetNames", []):
        if name not in assets:
            raise ValueError("Unknown Master")
        if assets[name]["category"] not in ("style", "voice", "audio"):
            refs.append(name)
    if s.get("dependencies") or s.get("startFrameReference") or s.get("endFrameReference") or s.get("continuityMode") in ("CONTINUOUS", "EXTEND"):
        raise ValueError("Pilot supports independent shots only; continuity requires verified prior frames")
    if s.get("dialogue") and not isinstance(s["dialogue"],str):
        raise ValueError("Dialogue must be text")
    return p, s, aspect, refs

def provider_prompt(shot, names):
    """Preserve original creative text; append explicit reference map and locked dialogue."""
    prompt=shot["videoPrompt"]
    if names:
        prompt += "\n\nReference image order:\n" + "\n".join(
            "Image "+str(i+1)+": "+name for i,name in enumerate(names))
    dialogue=shot.get("dialogue") or ""
    if dialogue and dialogue not in shot["videoPrompt"]:
        prompt += "\n\nSpeak the following exact dialogue in its original language:\n"+dialogue
    return prompt

def safe_project_path(root, rel):
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
        raise ValueError("Reference must be a relative path inside the project")
    candidate = root / rel
    if not candidate.resolve(strict=True).is_relative_to(root):
        raise ValueError("Reference outside project")
    for x in (candidate, *candidate.parents):
        if x == root:
            break
        if x.is_symlink() or (x.exists() and getattr(x.lstat(), "st_file_attributes", 0) & 1024):
            raise ValueError("Unsafe reference path")
    if not candidate.is_file() or candidate.suffix.lower() not in (".jpg",".jpeg",".png",".webp"):
        raise ValueError("Master reference must be an image")
    return candidate

def load_sdk():
    if not (SDK / "muse_runtime.py").is_file():
        raise RuntimeError("Installed Center SDK missing")
    if str(SDK) not in sys.path:
        sys.path.insert(0, str(SDK))
    from unified_center import Center
    from muse_runtime import make_manifest, execute
    return Center, make_manifest, execute

def preflight():
    Center, _, _ = load_sdk()
    d = Center.from_saved(TOOL).discover()
    muse = d["providers"]["muse"]
    return {"state":"CENTER_OBSERVED", "muse":{k:muse.get(k) for k in ("granted","state","production","available","busy","configured_concurrency")}}

def run_action(data, base):
    action = data["action"]
    if action == "preflight":
        return preflight()
    p,s,aspect,names = prepare_spec(data)
    # Immutable project identity. Re-importing identical JSON resolves to same directory.
    project = "muse-movie-" + digest({"project":p,"aspect":aspect})[:24]
    root = base / project
    root.mkdir(exist_ok=True)
    if root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:
        raise ValueError("Unsafe project path")
    if action == "project":
        return {"state":"PROJECT_READY","root":str(root),"masters":names}
    if action not in ("prepare","submit","status","collect"):
        raise ValueError("Unknown action")
    bindings = data.get("references",{})
    if not isinstance(bindings,dict) or set(bindings)!=set(names):
        raise ValueError("Bind all required Master images before execution")
    paths = [safe_project_path(root,bindings[n]) for n in names]
    from app.media import file_sha256
    task = "shot-" + digest({"project":project,"ep":data["episode"],"scene":data["scene"],"refs":[file_sha256(x) for x in paths]})[:40]
    Center, make_manifest, execute = load_sdk()
    manifest = make_manifest(TOOL, project, root, task, "video", provider_prompt(s,names), [x.relative_to(root).as_posix() for x in paths], duration=s.get("durationSeconds",10), size=aspect)
    if action == "prepare":
        return {"state":"MANIFEST_READY","task":task,"root":str(root)}
    center = Center.from_saved(TOOL)
    cap = center.discover()["providers"]["muse"]
    if cap.get("production") is not True or cap.get("state")!="OBSERVED":
        raise RuntimeError("Muse production not observed by Center")
    if action == "submit":
        if data.get("approve") is not True or cap.get("available",0)<1:
            raise ValueError("Explicit approval and available slot required")
        # Marker is created BEFORE attempting any submission; ambiguous attempts require status.
        marker = root / (task+".submit.json")
        save_new(marker,{"task":task,"state":"SUBMIT_ATTEMPTED"})
        result = execute(center,root,manifest,task,action="submit",allow_generation=True)
    else:
        result = execute(center,root,manifest,task,action=action)
    if action=="collect":
        if result.get("kind")!="video" or not result.get("decoded"):
            raise RuntimeError("Verified decoded video required")
        from app.media import probe_media
        rel=result["relative_path"]
        path=(root/rel).resolve(strict=True)
        if not path.is_relative_to(root) or file_sha256(path)!=result["sha256"]:
            raise RuntimeError("Video integrity mismatch")
        info=probe_media(path)
        if (info["width"],info["height"])!=ASPECTS[aspect]:
            raise RuntimeError("Muse output not native 720p")
        return {"state":"MEDIA_VERIFIED","task":task,"path":str(path),"sha256":result["sha256"]}
    # Do not relay raw SDK receipts, tokens, or provider response bodies to browser.
    return {"state":str(result.get("state","SDK_RETURNED")),"task":task}

def serve(base):
    session=secrets.token_urlsafe(32)
    page=HTML.read_text(encoding="utf-8")
    panel=r"""<script>
let pilotRefs={};
const pilot=async(action,approve=false)=>{
  const shot=current(),e=project.episodes[ep],data={action,project,aspect,episode:e.episodeNumber,scene:shot.sceneNumber,references:pilotRefs,approve};
  const response=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify(data)});
  const x=await response.json();if(!response.ok)throw Error(x.error);return x;
};
const b=document.createElement('button');b.textContent='Muse LIVE · 1 shot';b.className='primary';document.querySelector('.top').insertBefore(b,$('saveBtn'));
b.onclick=async()=>{try{
  pilotRefs={}; const x=await pilot('project');modal('Muse LIVE · kiểm thử 1 shot','<p>Chép ảnh Master đã duyệt vào thư mục dự án:<br><code>'+esc(x.root)+'</code></p>'+x.masters.map((n,i)=>'<label class="label">'+esc(n)+'</label><input class="field pilot-ref" data-i="'+i+'" placeholder="MASTER/filename.png">').join('')+'<p class="muted">Chỉ hỗ trợ shot độc lập. Prompt gốc giữ nguyên; tool nối thêm bản đồ ảnh và nguyên văn thoại nếu cần. Không tự sinh Master.</p><button id="pilotHealth">Kiểm tra Center</button> <button id="pilotPrepare">Prepare</button> <button id="pilotSubmit" class="primary">Submit 1 shot</button> <button id="pilotStatus">Status</button> <button id="pilotCollect">Collect 720p</button><pre id="pilotResult" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>');
  const boundProject=project,boundEp=ep,boundSh=sh,boundAspect=aspect;
  for(const [id,action] of [['pilotHealth','preflight'],['pilotPrepare','prepare'],['pilotSubmit','submit'],['pilotStatus','status'],['pilotCollect','collect']]){
    $(id).onclick=async()=>{if(project!==boundProject||ep!==boundEp||sh!==boundSh||aspect!==boundAspect){toast('Shot đã thay đổi, mở lại LIVE.');return}
    if(action==='submit'&&!confirm('Gửi đúng một shot qua Center? Có thể phát sinh lượt Muse.'))return;
    pilotRefs=Object.fromEntries([...document.querySelectorAll('.pilot-ref')].map(el=>[x.masters[Number(el.dataset.i)],el.value.trim()]));
    for(const el of document.querySelectorAll('#dialogContent button'))el.disabled=true;
    $('pilotResult').textContent='Đang gọi SDK...';
    try{$('pilotResult').textContent=JSON.stringify(await pilot(action,action==='submit'),null,2)}
    catch(e){$('pilotResult').textContent=e.message+' — Không tự gửi lại.'}
    finally{for(const el of document.querySelectorAll('#dialogContent button'))el.disabled=false}
  }}
}catch(e){toast(e.message)}};
</script>"""
    page=page.replace("</body>",panel.replace("SESSION",json.dumps(session))+"</body>")
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,data,kind="application/json; charset=utf-8"):
            raw=data.encode() if isinstance(data,str) else json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(raw)
        def valid_host(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def do_GET(self):
            if self.valid_host() and self.path=="/": self.reply(200,page,"text/html; charset=utf-8")
            else:self.reply(404,{"error":"Not found"})
        def do_POST(self):
            if not self.valid_host() or self.path!="/pilot" or self.headers.get("Origin")!=f"http://127.0.0.1:{self.server.server_port}" or not secrets.compare_digest(self.headers.get("X-Local-Session",""),session):
                return self.reply(403,{"error":"Local session required"})
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=8*1024*1024:raise ValueError("Request size")
                d=json.loads(self.rfile.read(n))
                if not lock.acquire(blocking=False):return self.reply(409,{"error":"Pilot busy"})
                try:r=run_action(d,base)
                finally:lock.release()
                self.reply(200,r)
            except (ValueError,FileNotFoundError,FileExistsError) as e:
                self.reply(400,{"error":str(e)[:300]})
            except Exception:
                self.reply(500,{"error":"Center or local media verification blocked. Check same task status; no direct resend."})
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    url=f"http://127.0.0.1:{server.server_port}/"
    print(url,flush=True);webbrowser.open(url);server.serve_forever()

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True,type=Path);ap.add_argument("--preflight",action="store_true");args=ap.parse_args()
    root=args.root.resolve();root.mkdir(parents=True,exist_ok=True)
    if args.preflight:
        print(json.dumps(preflight(),ensure_ascii=True));return
    serve(root)
if __name__=="__main__":
    main()
