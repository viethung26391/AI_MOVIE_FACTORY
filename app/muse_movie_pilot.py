"""Local Muse-only workstation; direct local gateway, no other AI API."""
import argparse, hashlib, json, os, re, secrets, sys, threading, webbrowser, mimetypes
from urllib.parse import urlsplit, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SDK = Path(r"D:\HUNGPV_AI_GATEWAY_CONTROL_HUB_PRO\CONNECT_SDK\MUSE_CENTER_PRO_V1")
HTML = Path(__file__).resolve().parents[1] / "web" / "muse_movie_factory.html"
TOOL = "movie"
ALLOWED_DURATIONS = (5, 6, 8, 10)
ASPECTS = {"16:9": (1280, 720), "9:16": (720, 1280)}
from app.muse_responsiveness import EngineGate, needs_dispatch, fingerprint
lock = EngineGate()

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
    if type(ep) is not int or type(sc) is not int or ep<1 or sc<1:
        raise ValueError("Invalid episode or shot number")
    if p.get("postOnly"):
        if ep!=1 or sc!=1:raise ValueError("Invalid imported source")
        return p,p["episodes"][0]["scenes"][0],aspect,[]
    if data.get("whole_episode") is True:
        from app import muse_episode_planner as planner
        s=planner.episode_unit(p,ep,aspect)
        if s["sceneNumber"]!=sc:raise ValueError("Invalid whole episode unit")
        return p,s,aspect,s["assetNames"]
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
    if s.get("dialogue") and not isinstance(s["dialogue"],str):
        raise ValueError("Dialogue must be text")
    return p, s, aspect, refs

def provider_prompt(shot, names):
    """Preserve original creative text; append explicit reference map and locked dialogue."""
    prompt=shot["videoPrompt"]
    if shot.get("whole_episode"):return prompt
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
    from app.muse_direct_connection import Direct, make_manifest, execute
    return Direct, make_manifest, execute

def preflight():
    from app.muse_direct_connection import preflight as inspect_direct
    return {"state":"MUSE_DIRECT_PREFLIGHT","muse":inspect_direct()}

def run_action(data, base, batch=None):
    action = data["action"]
    if action=="post_import_projects":
        from app import muse_post_import
        return {"state":"POST_IMPORT_PROJECTS","projects":muse_post_import.list_projects(base,sys.modules[__name__])}
    if action in ("project_trash_list","project_restore"):
        from app import muse_project_lifecycle as lifecycle
        if action=="project_trash_list":return {"state":"PROJECT_TRASH","snapshots":lifecycle.snapshot_list(base)}
        return lifecycle.restore(base,data,sys.modules[__name__])
    if action == "preflight":
        return preflight()
    if action == "muse_monitor":
        from app.muse_direct_connection import pool_snapshot,observed_id
        from app.muse_studio_post import inside
        snapshot=pool_snapshot(isolated=True)
        p,aspect=data.get("project"),data.get("aspect")
        links={}
        if isinstance(p,dict) and aspect in ASPECTS:
            root=base/("muse-direct-"+digest({"project":p,"aspect":aspect})[:24])
            if root.is_dir() and not root.is_symlink() and root.resolve()==root and not getattr(root.lstat(),"st_file_attributes",0)&1024:
                titles={(e.get("episodeNumber"),s.get("sceneNumber")):s.get("title","") for e in p.get("episodes",[]) if isinstance(e,dict) for s in e.get("scenes",[]) if isinstance(s,dict)}
                for binding in root.glob("ep-*-sc-*.binding.json"):
                    m=re.fullmatch(r"ep-(\d+)-sc-(\d+)(?:-v(\d+))?\.binding\.json",binding.name)
                    if not m:continue
                    try:
                        row=json.loads(inside(root,binding.name,{".json"}).read_text(encoding="utf-8"))
                        task=row.get("task")
                        if not isinstance(task,str) or not re.fullmatch(r"shot-[0-9a-f]{40}",task):continue
                        rec=json.loads(inside(root,task+".direct.receipt.json",{".json"}).read_text(encoding="utf-8"))
                        jid=observed_id(rec.get("job"))
                        if rec.get("task")!=task or not jid:continue
                        epn,scn=int(m[1]),int(m[2])
                        links[jid]={"label":f"EP {epn} · S{scn}: "+str(titles.get((epn,scn),""))[:160],"version":int(m[3] or 1)}
                    except (OSError,ValueError,KeyError,TypeError):continue
        snapshot["shot_jobs"]=links
        from app import muse_pool_diagnostics as pd
        summary=pd.load_summary(base)
        snapshot["capacity"]=pd.metrics(snapshot,summary)
        return snapshot
    if action in ("connection_set","connection_clear"):
        from app import muse_direct_connection as direct
        if action=="connection_set":return direct.configure(data.get("base"),data.get("token"),remember=data.get("remember") is True)
        return direct.disconnect()
    p,aspect=data["project"],data["aspect"]
    if not isinstance(p,dict) or aspect not in ASPECTS:
        raise ValueError("Invalid project")
    # Immutable project identity. Re-importing identical JSON resolves to same directory.
    project = "muse-direct-" + digest({"project":p,"aspect":aspect})[:24]
    root = base / project
    from app import muse_project_lifecycle as lifecycle
    if action=="project_repair":
        if data.get("confirm") is not True:raise ValueError("Xác nhận khôi phục checkpoint")
        return lifecycle.repair(base,root)
    if lifecycle.pending(base,project):
        if action=="project_manage":return {"state":"PROJECT_MANAGEMENT","root":str(root),"pending":True,"deleted":False,"blockers":[],"snapshots":lifecycle.snapshot_list(base,project),"episodes":lifecycle.episodes(p)}
        raise ValueError("Có thao tác quản lý dở dang. Mở Quản lý phim để khôi phục.")
    root.mkdir(exist_ok=True)
    if root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:
        raise ValueError("Unsafe project path")
    if action=="project_manage":return lifecycle.inspect(base,root,p,aspect)
    if p.get("postOnly"):
        from app import muse_post_import
        muse_post_import.verified(root,p,aspect)
        if action=="project_reset" and data.get("mode") not in ("post","delete"):raise ValueError("Local source is not generated; reset postproduction only")
        if action not in ("shot_list","project_reset") and not action.startswith("post_"):raise ValueError("Local postproduction project: no Muse generation")
        if action=="post_import":raise ValueError("Create a separate local import project")
        if action!="project_reset" and data.get("episode")!=1:raise ValueError("Wrong local episode")
        data={**data,"whole_episode":False}
    if action=="project_reset":return lifecycle.reset(base,root,p,aspect,data,sys.modules[__name__])
    if lifecycle.deleted(root):raise ValueError("Dự án trong thùng rác. Khôi phục hoặc tạo lại toàn bộ từ Quản lý phim.")
    if action=="episode_acceptance_import":
        if data.get("confirm") is not True or data.get("whole_episode") is not True:raise ValueError("Confirm local acceptance import")
        from app import muse_episode_planner
        return muse_episode_planner.adopt_acceptance(root,p,data["episode"],aspect,sys.modules[__name__])
    if action=="episode_prompt_plan":
        from app import muse_episode_planner
        return {"state":"EPISODE_PROMPT_PLAN",**muse_episode_planner.plan(p,data["episode"],aspect)}
    if action=="shot_recover":
        from app import muse_shot_cards as cards
        matches=[b for b in cards.pending(root) if b["episode"]==data.get("episode") and b["scene"]==data.get("scene") and b["task"]==data.get("task")]
        if len(matches)!=1:raise ValueError("Không có nhiệm vụ đang chờ thu hồi thuộc tập này")
        cards.observe(root,matches[0])
        row=cards.read(root).get(matches[0]["task"],{})
        return {"state":row.get("state","STATUS_UNKNOWN"),"diagnostic_code":row.get("diagnostic_code")}
    if action=="shot_prompt":
        from app import muse_shot_cards as cards
        from app.muse_studio_post import inside
        matches=[b for b in cards.bindings(root) if b["episode"]==data.get("episode") and b["scene"]==data.get("scene") and b["task"]==data.get("task")]
        if len(matches)!=1:raise ValueError("Không tìm thấy nhiệm vụ thuộc cảnh này")
        task=matches[0]["task"]
        rec=json.loads(inside(root,task+".direct.receipt.json",{".json"}).read_text(encoding="utf-8"))
        manifest=rec.get("manifest",{})
        if rec.get("task")!=task or rec.get("kind")!="video" or manifest.get("task")!=task or manifest.get("operation")!="video":raise ValueError("Biên nhận không khớp nhiệm vụ")
        prompt=manifest.get("prompt")
        if not isinstance(prompt,str) or not prompt or len(prompt)>250000:raise ValueError("Prompt đã gửi không hợp lệ")
        return {"state":"SHOT_PROMPT","prompt":prompt,"task":task,"version":matches[0]["version"],"aspect":manifest.get("size"),"duration":manifest.get("duration")}
    if action=="shot_list":
        from app import muse_shot_cards
        from app import muse_auto_production as auto
        full=data.get("whole_episode") is True
        r=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],mode_episode=data.get("episode",1),connect=data.get("strict"),whole_episode=full)
        modes=auto.read(root)["episodes"]
        r["queue"]=auto.queue_view(root,data.get("episode",1),full,modes=modes)
        if full:r["episode_queues"]={str(e["episodeNumber"]):auto.queue_view(root,e["episodeNumber"],True,modes=modes) for e in p["episodes"]}
        from app import muse_frame_editor as frame
        qa=frame.load_qa(root)
        for row in r["scenes"]:
            latest=row["versions"][-1].get("source") if row["versions"] else None
            row["qa_alerts"]=[a for a in qa.get(str(row["episode"]),{}).get("alerts",[]) if latest and a["source_id"]==latest["id"]]
        return r
    if action=="queue_add_all":
        from app import muse_auto_production as auto, muse_shot_cards
        if data.get("whole_episode") is not True:raise ValueError("Whole episode mode required")
        rows=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],whole_episode=True)["scenes"]
        return auto.queue_episodes(root,p,aspect,data,rows)
    if action in ("queue_add","queue_pause","queue_resume"):
        from app import muse_auto_production as auto, muse_shot_cards
        rows=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],mode_episode=data.get("episode"),connect=data.get("strict") if action=="queue_add" else None,whole_episode=data.get("whole_episode") is True)["scenes"]
        return auto.queue_action(root,p,aspect,data,sys.modules[__name__],rows)
    if action=="shot_create":
        from app import muse_shot_cards, muse_master_live
        if data.get("approve") is not True:raise ValueError("Explicit generation approval required")
        rows=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],mode_episode=data.get("episode"),connect=data.get("strict") is True,whole_episode=data.get("whole_episode") is True)["scenes"]
        selected=[r for r in rows if r["episode"]==data.get("episode") and r["scene"]==data.get("scene")]
        if len(selected)!=1 or not selected[0]["can_create"]:raise ValueError("Scene blocked, missing approved Master, or already submitted")
        row=selected[0]
        refs=muse_master_live.approved_refs(root,row["required"])
        return run_action({**data,"action":"submit","version":row["next_version"],"references":refs,"referenceTrial":True},base,batch=batch)
    if action.startswith("master_"):
        from app import muse_master_live, muse_master_queue as mq
        if action in ("master_queue_pause","master_queue_resume","master_queue_cancel_waiting"):
            if action=="master_queue_cancel_waiting" and data.get("confirm") is not True:raise ValueError("Xác nhận bỏ các nhiệm vụ chưa gửi")
            return mq.control(root,action)
        if action in ("master_submit","master_regenerate"):return mq.enqueue(root,p,aspect,data,sys.modules[__name__])
        result=muse_master_live.process(data,root,project,sys.modules[__name__])
        if action=="master_list":
            result["jobs"]=mq.overlay(root,result["jobs"]);result["queue"]=mq.view(root)
        elif action in ("master_status","master_collect") and result.get("job"):
            result["job"]=mq.overlay(root,{data.get("asset"):result["job"]})[data.get("asset")]
        return result
    if action.startswith("post_") and (data.get("whole_episode") is True or p.get("postOnly")):
        from app import muse_episode_planner as planner
        from app.muse_studio_post import state
        ep=data.get("episode")
        if type(ep) is not int:raise ValueError("Episode required")
        unit=1 if p.get("postOnly") else planner.episode_number(p,ep)
        registry=state(root)
        def scoped(src):
            shot=src.get("shot") or {}
            return shot.get("episode")==ep and shot.get("scene")==unit
        def scoped_export(row):
            return row.get("episode")==ep and bool(row.get("sources")) and all(scoped(registry["sources"].get(h,{})) for h in row["sources"])
        if action=="post_list":
            return {"state":"POST_REGISTRY","root":str(root),"sources":{h:s for h,s in registry["sources"].items() if scoped(s)},"exports":[r for r in registry["exports"] if scoped_export(r)],"post_epoch":lifecycle.generation(root,"post",ep)}
        if action in ("post_approve","post_reject") and not scoped(registry["sources"].get(data.get("id"),{})):raise ValueError("Source belongs to another episode or legacy scene")
        if action in ("post_upscale","post_finalize") and not any(r["path"]==data.get("path") and r["sha256"]==data.get("sha256") and scoped_export(r) for r in registry["exports"]):raise ValueError("Export belongs to another episode or legacy scene")
        if action in ("post_gemini_request","post_gemini_validate") and not all(scoped(registry["sources"].get(h,{})) for h in data.get("ids",[])):raise ValueError("Wrong episode source")
        if action=="post_import":raise ValueError("Use an episode-bound production receipt")
    if action=="post_list":
        from app.muse_studio_post import process
        result=process(root,aspect,data);result["post_epoch"]=lifecycle.generation(root,"post",data.get("episode",1));return result
    if action.startswith("post_"):
        from app.muse_studio_post import process
        from app import muse_auto_production as auto
        if action=="post_approve":
            from app.muse_studio_post import state
            src=state(root)["sources"].get(data.get("id"))
            if src and src.get("shot") and not auto.current(root,src,auto.latest_sources(root)):
                raise ValueError("Continuity reference changed; regenerate scene")
        # Only server-validated smart cuts can use multiple segments from one scene.
        data={k:v for k,v in data.items() if k!="_smart_validated"}
        if action in ("post_smart_proxy","post_smart_validate","post_smart_render","post_frame_validate","post_frame_preview","post_frame_render","post_frame_stills"):
            from app import muse_smart_cut as smart, muse_shot_cards
            rows=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],whole_episode=data.get("whole_episode") is True)["scenes"]
            ep_rows=[r for r in rows if r["episode"]==data.get("episode")]
            expected=[r["versions"][-1]["source"]["id"] for r in ep_rows if r["versions"] and r["versions"][-1]["state"]=="APPROVED"]
            if not ep_rows or len(expected)!=len(ep_rows) or data.get("ids")!=expected:
                raise ValueError("Cần duyệt đủ các cảnh hiện tại theo đúng thứ tự kịch bản")
            if action=="post_smart_proxy":
                from app import muse_global_editor as glob
                return glob.export(root,aspect,data) if data.get("global_v3") is True else smart.export(root,aspect,data)
            if action.startswith("post_frame_"):
                from app import muse_frame_editor as frame
                from app import muse_global_editor as glob
                validated=glob.validate(root,aspect,data) if data.get("global_v3") is True else frame.validate(root,aspect,data)
                if action=="post_frame_validate":
                    validated["waveform"]=frame.timeline_waveform(root,aspect,validated["inventory"])
                    if not (data.get("global_v3") is True and data.get("baseline") is True):frame.save_qa(root,data["episode"],validated)
                    return validated
                if action=="post_frame_stills":return frame.stills(root,aspect,validated,data.get("index"))
                if action=="post_frame_preview":return frame.output(root,aspect,data,frame.preview_variant(validated,data.get("mode"),data.get("index")),preview=True)
                if data.get("global_v3") is True:glob.check_preview(root,data,validated)
                return frame.output(root,aspect,data,validated)
            validated=smart.validate(root,aspect,data)
            if action=="post_smart_validate":return validated
            if data.get("review") is not True:raise ValueError("Review proposed cuts and audio first")
            data={**data,"action":"post_render","clips":validated["clips"],"resolution":"720p","_smart_validated":True}
            action="post_render"
        if action=="post_render" and data.get("episode") is not None:
            from app import muse_shot_cards
            rows=muse_shot_cards.snapshot(root,p,aspect,sys.modules[__name__],whole_episode=data.get("whole_episode") is True)["scenes"]
            expected=[r["versions"][-1]["source"]["id"] for r in rows if r["episode"]==data["episode"] and r["versions"] and r["versions"][-1]["state"]=="APPROVED"]
            total=sum(r["episode"]==data["episode"] for r in rows)
            if total==0 or len(expected)!=total or list(dict.fromkeys(x.get("id") for x in data.get("clips",[])))!=expected:
                raise ValueError("Every current approved scene must be present in script order")
        return process(root,aspect,data)
    p,s,aspect,names = prepare_spec(data)
    version=data.get("version",1)
    if type(version) is not int or not 1<=version<=99:raise ValueError("Invalid shot version")
    stem="ep-"+str(data["episode"])+"-sc-"+str(data["scene"])
    def binding_for(v):
        return root/(stem+("" if v==1 else "-v"+str(v))+".binding.json")
    binding_path=binding_for(version)
    if version>1 and not binding_path.exists():
        from app.muse_studio_post import state,inside
        prev= binding_for(version-1)
        if not prev.exists():raise ValueError("Previous version does not exist")
        previous=json.loads(inside(root,prev.name,{".json"}).read_text(encoding="utf-8"))
        from app.muse_shot_cards import read as shot_progress
        rejected=any(r.get("task")==previous["task"] and r.get("rejected") is True for r in state(root)["sources"].values())
        failed=shot_progress(root).get(previous["task"],{}).get("state")=="FAILED"
        if not (rejected or failed):
            raise ValueError("Reject verified previous video or confirm provider failure before making a new version")
    if action == "project":
        prior=json.loads(binding_path.read_text(encoding="utf-8")) if binding_path.is_file() and not binding_path.is_symlink() else {}
        from app.muse_master_live import approved_refs
        return {"state":"PROJECT_READY","root":str(root),"masters":names,"references":prior.get("references",{}) if prior else approved_refs(root,names),"task":prior.get("task")}
    if action not in ("prepare","submit","status","collect"):
        raise ValueError("Unknown action")
    bindings = data.get("references",{})
    if not isinstance(bindings,dict) or set(bindings)!=set(names):
        raise ValueError("Bind all required Master images before execution")
    from app import muse_auto_production as auto
    if action in ("prepare","submit"):
        extra,proof=auto.references(root,p,aspect,data["episode"],data["scene"],data.get("strict") is True,connect=data.get("strict") is True and data.get("whole_episode") is not True)
        if set(extra)&set(bindings):raise ValueError("Continuity reference collision")
        bindings={**bindings,**extra}
        names=[*names,*extra]
    else:
        # Status/collect use original immutable receipt in worker, not a new frame.
        prior=json.loads(binding_path.read_text(encoding="utf-8"))
        bindings=prior["references"];names=[*names,*[n for n in bindings if n not in names]]
        proof=auto.lineage(root,prior["task"])
    if len(names)>10:raise ValueError("Muse supports at most 10 references")
    paths = [safe_project_path(root,bindings[n]) for n in names]
    from app.media import file_sha256
    task = "shot-" + digest({"project":project,"ep":data["episode"],"scene":data["scene"],"refs":[file_sha256(x) for x in paths]})[:40]
    generation=lifecycle.generation(root,"shot",data["episode"])
    if generation:task="shot-"+digest({"base_task":task,"generation":generation})[:40]
    if proof:
        task="shot-"+digest({"base_task":task,"lineage":proof})[:40]
    if version>1:task="shot-"+digest({"base_task":task,"version":version})[:40]
    Center, make_manifest, execute = load_sdk()
    prompt=provider_prompt(s,names)
    if any(n.startswith("CONTINUITY_EP") for n in names):
        prompt+="\nUse the designated continuity frame as the visual starting-state reference; preserve identity, positions and motion continuity."
    manifest = make_manifest(TOOL, project, root, task, "video", prompt, [x.relative_to(root).as_posix() for x in paths], duration=s.get("durationSeconds",10), size=aspect)
    binding={"task":task,"references":bindings}
    if data.get("whole_episode") is True:binding["whole_episode"]=True
    if proof and action in ("prepare","submit"):
        lineage_path=root/(task+".lineage.json")
        if lineage_path.exists():
            if auto.lineage(root,task)!=proof:raise ValueError("Continuity lineage changed")
        else:save_new(lineage_path,proof)
    if binding_path.exists():
        if binding_path.is_symlink() or getattr(binding_path.lstat(),"st_file_attributes",0)&1024 or json.loads(binding_path.read_text(encoding="utf-8"))!=binding:
            raise ValueError("Shot binding already locked; inspect original task and references")
    elif action in ("prepare","submit"):
        save_new(binding_path,binding)
    else:
        raise ValueError("Prepare this shot first")
    if action == "prepare":
        return {"state":"MANIFEST_READY","task":task,"root":str(root)}
    center = Center.from_saved(TOOL)
    cap = center.discover()["providers"]["muse"]
    direct=cap.get("route")=="MUSE2API_DIRECT"
    if action=="submit" and not direct and (cap.get("production") is not True or cap.get("state")!="OBSERVED"):
        raise RuntimeError("Muse production not observed by Center")
    if action == "submit":
        if data.get("approve") is not True:
            raise ValueError("Explicit approval required")
        if direct:
            if cap.get("state")!="MODELS_REACHABLE":raise ValueError("Configure reachable Muse2API in Settings")
            if paths and data.get("referenceTrial") is not True:raise ValueError("Confirm direct video reference trial before submission")
        else:
            if not isinstance(cap.get("available"),int) or cap["available"]<1:raise ValueError("Available slot required")
            opts=cap.get("video_options",{})
            if s.get("durationSeconds",10) not in opts.get("duration",[]) or aspect not in opts.get("size",[]):raise ValueError("Requested duration/aspect not in live Center capabilities")
        # Marker is created BEFORE attempting any submission; ambiguous attempts require status.
        if lifecycle.archived_attempt(root,task):raise ValueError("Nhiệm vụ đã gửi ở bản lưu cũ. Làm lại tập để cấp mã mới.")
        marker = root / (task+".submit.json")
        save_new(marker,{"task":task,"state":"SUBMIT_ATTEMPTED"})
        if batch is not None:
            from app import muse_shot_cards as cards
            batch.reserve(center,root,manifest,task,execute,lambda result,error:cards.finish_submission(root,task,result,error))
            return {"state":"SUBMIT_ATTEMPTED","task":task}
        result = execute(center,root,manifest,task,action="submit",allow_generation=True)
        if direct:
            from app import muse_shot_cards as cards
            cards.finish_submission(root,task,result,None)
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
        if data.get("whole_episode") is True and abs(info["duration_seconds"]-s["durationSeconds"])>1:raise ValueError("DURATION_MISMATCH")
        from app.muse_studio_post import register
        registered=register(root,path.relative_to(root).as_posix(),aspect,("DIRECT_MUSE_VERIFIED" if direct else "CENTER_MUSE_VERIFIED"),result["sha256"],task,shot={"episode":data["episode"],"scene":data["scene"],"version":version})
        return {"state":"MEDIA_VERIFIED","task":task,"path":str(path),"sha256":result["sha256"],"post_source":registered["source"]}
    # Do not relay raw SDK receipts, tokens, or provider response bodies to browser.
    return {"state":str(result.get("state","SDK_RETURNED")),"task":task,"job":result.get("job"),"account_id":result.get("account_id")}

def serve(base,desktop=False):
    from app import muse_desktop_window as dw
    workspace=digest(str(base))
    if desktop and dw.existing(workspace):
        dw.open_window("http://127.0.0.1:"+str(dw.PORT)+"/",base.parent)
        return
    if desktop:
        from app import muse_direct_connection as direct
        direct.init_store(base.parent/"CONFIG")
    closing=threading.Event()
    scheduler_status={}
    def master_recovery():
        from app import muse_master_live as masters, muse_direct_connection as direct, muse_shot_cards as shots, muse_auto_production as auto, muse_master_queue as mq
        from app import muse_project_lifecycle as lifecycle, muse_pool_diagnostics as pd, muse_parallel_submit as parallel
        cursor={}
        turn=0
        # Recover receipts, then dispatch only explicitly authorized persisted queue items.
        while not closing.wait(5):
            if direct._config is None:continue
            turn+=1
            try:
                for root in base.glob("muse-direct-*"):
                    if closing.is_set():return
                    if not root.is_dir() or root.is_symlink() or root.resolve()!=root or getattr(root.lstat(),"st_file_attributes",0)&1024:continue
                    if lifecycle.pending(base,root.name) or lifecycle.deleted(root):continue
                    if (root/"POST_IMPORT_PROJECT.json").is_file():continue
                    if not (root/masters.JOBS).is_file() and not (root/auto.QUEUE).is_file() and not (root/mq.QUEUE).is_file() and not any(root.glob("ep-*-sc-*.binding.json")):continue
                    if not lock.acquire(blocking=False):break
                    try:
                        if closing.is_set():return
                        index=masters.jobs(root)
                        pending=[n for n,j in index.items() if j.get("state") not in masters.TERMINAL and (root/(j["task"]+".direct.receipt.json")).exists()]
                        # Rotate pending tasks to avoid starvation when several are running.
                        video_pending=shots.pending(root)
                        if video_pending and (not pending or turn%2==0):
                            pos=cursor.get(root,0)%len(video_pending)
                            shots.observe(root,video_pending[pos]);cursor[root]=pos+1
                        elif pending:
                            n=pending[0]
                            masters.observe(root,index,n,sys.modules[__name__])
                            if n in index:
                                index[n]=index.pop(n)
                                masters.save_jobs(root,index)
                        if ((root/auto.QUEUE).is_file() or (root/mq.QUEUE).is_file()) and not closing.is_set():
                            mq.reconcile(root,sys.modules[__name__])
                            auto.pause_legacy(root)
                            auto.reconcile(root,sys.modules[__name__])
                            if not needs_dispatch(mq.read(root),auto.read(root)):
                                scheduler_status[root.name]={"reason":"IDLE_NO_DISPATCH"}
                                continue
                            pool=direct.pool_snapshot()
                            from datetime import datetime, timezone
                            metrics=pd.metrics(pool,pd.load_summary(base))
                            scheduler_status[root.name]={**metrics,"observed_at":datetime.now(timezone.utc).isoformat()}
                            master_capacity=metrics["capacity"]
                            # Reserve up to the observed shared slot budget, then send concurrently.
                            batch=parallel.Batch(master_capacity)
                            try:
                                for slot in range(master_capacity):
                                    before=len(batch.items)
                                    if (turn+slot)%2:
                                        if not mq.dispatch(root,sys.modules[__name__],1,batch=batch):
                                            auto.dispatch(root,base,sys.modules[__name__],1,batch=batch)
                                    else:
                                        if not auto.dispatch(root,base,sys.modules[__name__],1,batch=batch):
                                            mq.dispatch(root,sys.modules[__name__],1,batch=batch)
                                    if len(batch.items)==before:break
                            finally:
                                batch.run()
                    except Exception as exc:
                        scheduler_status[root.name]={"reason":"WORKER_ERROR","error_type":type(exc).__name__}
                    finally:lock.release()
            except Exception as exc:
                scheduler_status["worker"]={"reason":"WORKER_ERROR","error_type":type(exc).__name__}
    threading.Thread(target=master_recovery,daemon=True,name="muse-master-recovery").start()
    session=secrets.token_urlsafe(32)
    tickets={}
    monitor_gate=threading.Lock()
    page=HTML.read_text(encoding="utf-8")
    panel=r"""<script>



const sceneSelections=new WeakMap();
window.museShotCards=(host,review=false)=>{
 if(!host)return;
 const boundProject=project,boundAspect=aspect,boundEpisode=project.episodes[ep].episodeNumber;
 let map=sceneSelections.get(project);if(!map){map=new Map();sceneSelections.set(project,map)}
 const selKey=boundAspect+':'+boundEpisode+':'+review;
 if(!map.has(selKey))map.set(selKey,new Set());
 const selected=map.get(selKey);
 let busy=false,rows=[],allEpisodes=[],episodeQueues={},queue={items:{}},current=null,strict=false,fullPrompt='';
 const alive=()=>host.isConnected&&project===boundProject&&aspect===boundAspect&&project.episodes[ep]?.episodeNumber===boundEpisode;
 const q=id=>host.querySelector('#'+id);
 async function call(action,extra={}){
  if(!alive())throw Error('Tập phim đã đổi');
  const data={action,project:boundProject,aspect:boundAspect,episode:boundEpisode,whole_episode:true,...extra};
  for(let i=0;i<8;i++){
   const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify(data)});
   const x=await res.json();
   if(res.status===409&&x.error==='Pilot busy'&&i<7){await new Promise(r=>setTimeout(r,500+i*200));continue}
   if(!res.ok)throw Error(x.error||'Request failed');return x;
  }
 }
 const latest=r=>r.versions.at(-1),phase=r=>latest(r)?.state||'NEW';
 const scriptEpisode=boundProject.episodes.find(e=>e.episodeNumber===boundEpisode);
 const scriptScenes=scriptEpisode?.scenes||[];
 const scriptPrompt=n=>fullPrompt||allPrompts();
 const allPrompts=()=>scriptScenes.map(s=>"S"+String(s.sceneNumber).padStart(3,"0")+" · "+s.title+"\n"+(s.videoPrompt||"")).join("\n\n");
 async function copyPrompt(value){try{await navigator.clipboard.writeText(value);q("shotMessage").textContent="Đã sao chép prompt."}catch(_){const t=document.createElement("textarea");t.value=value;host.append(t);t.select();if(document.execCommand("copy")){t.remove();q("shotMessage").textContent="Đã sao chép prompt."}else q("shotMessage").textContent="Chọn và sao chép prompt trong ô văn bản."}}

 const labels={SUBMIT_ATTEMPTED:'ĐANG GỬI',PROCESSING:'ĐANG TẠO',DOWNLOADING:'ĐANG TẢI',RECOVERY_REQUIRED:'KHÔI PHỤC',MULTI_VIDEO_REVIEW:'CHỜ KIỂM TRA CLIP',STATUS_UNKNOWN:'CHƯA RÕ',SUBMISSION_UNVERIFIED:'CHƯA XÁC MINH GỬI',FAILED:'LỖI',PREPARED:'SẴN SÀNG',REVIEW_REQUIRED:'CHỜ DUYỆT',APPROVED:'ĐÃ DUYỆT',REJECTED:'ĐÃ TỪ CHỐI',STALE:'CẦN KIỂM TRA LẠI'};
 const status=r=>{
  const p=phase(r),job=queue.items?.[r.scene];
  if(['NEW','PREPARED','FAILED','REJECTED'].includes(p)&&job?.state==='UNVERIFIED')return 'KIỂM TRA NHIỆM VỤ';
  if(['NEW','PREPARED','FAILED','REJECTED'].includes(p)){
   if(r.blocked)return 'CẦN XỬ LÝ';
   if(r.missing.length)return 'THIẾU MASTER';
   if(r.waiting?.length)return 'CHỜ CẢNH TRƯỚC';
   if(job?.state==='QUEUED'){
    if(!queue.running)return 'TẠM DỪNG';
    if(job.retry_count&&job.retry_at>Date.now()/1000)return 'CHỜ THỬ LẠI '+job.retry_count+'/2';
    if(queue.scheduler?.reason==='WORKER_ERROR')return 'LỖI ĐIỀU PHỐI';
    if(queue.scheduler?.capacity===0)return 'CHỜ SLOT MUSE';
    return job.retry_count?'XẾP HÀNG THỬ LẠI '+job.retry_count+'/2':'ĐANG XẾP HÀNG';
   }
  }
  return labels[p]||'SẴN SÀNG';
 };
 const createable=r=>['NEW','PREPARED'].includes(phase(r))&&!r.blocked&&!['QUEUED','DISPATCHING','UNVERIFIED'].includes(queue.items?.[r.scene]?.state);
 const retryableFailed=r=>phase(r)==='FAILED'&&!r.blocked&&latest(r)?.diagnostic_code!=='CONTENT_POLICY'&&!['QUEUED','DISPATCHING','UNVERIFIED'].includes(queue.items?.[r.scene]?.state);
 const failedAction=r=>phase(r)==='FAILED'?'<button data-scene-retry="'+r.scene+'" '+(retryableFailed(r)?'class="primary"':'disabled title="Kiểm tra nguyên nhân hoặc checkpoint trước"')+'>Tạo lại tập</button>':'';
 const recoveryAction=r=>['PROCESSING','DOWNLOADING','RECOVERY_REQUIRED','STATUS_UNKNOWN'].includes(phase(r))&&latest(r)?.task?'<button data-scene-recover="'+r.scene+'">Kiểm tra / tải lại kết quả</button>':'';
 const retryFailed=items=>{if(items.length&&confirm('Tạo phiên bản mới cho '+items.length+' tập đã xác nhận lỗi? Kiểm tra nguyên nhân trước; có thể tốn lượt Muse.'))return act(()=>add(items,true))};
 const approveable=r=>phase(r)==='REVIEW_REQUIRED'&&!!latest(r)?.source?.preview;
 const redoable=r=>phase(r)==='FAILED'?retryableFailed(r):['REVIEW_REQUIRED','APPROVED','STALE','REJECTED'].includes(phase(r))&&!['QUEUED','DISPATCHING','UNVERIFIED'].includes(queue.items?.[r.scene]?.state);
 const btn=(id,label,style='')=>'<button id="'+id+'" '+(style?'class="'+style+'"':'')+'>'+label+'</button>';
 host.innerHTML='<section class="studio-panel scene-bar"><div class="studio-tools">'+btn('sceneAll','Chọn tất cả')+btn('sceneNone','Bỏ chọn')+'<span id="sceneCount" class="tag"></span></div><div class="studio-tools">'+(review?btn('sceneApproveAll','Duyệt tất cả','primary')+btn('sceneApproveSel','Duyệt ô chọn')+btn('sceneRedoSel','Tạo lại ô chọn'):btn('episodeQueueAll','Tạo tất cả các tập','primary')+btn('sceneCreateAll','Tạo tập đang chọn','primary')+btn('sceneCreateSel','Tạo ô chọn')+btn('sceneRetryFailed','Tạo lại tập lỗi')+btn('episodeAdopt','Nhận video nghiệm thu 60s')+btn('scenePause','Tạm dừng')+btn('sceneResume','Tiếp tục')+'<span class="tag">SONG SONG LUÔN BẬT · TỐI ĐA 15 MUSE</span>')+'</div><div id="shotSummary" class="shot-summary"></div><div id="shotMessage" class="muted small" role="status"></div></section>'+(review?'<div class="qc-layout"><section class="studio-panel qc-main"><div id="qcTitle"></div><div id="qcMonitor"></div><div class="studio-tools">'+btn('qcPrev','Tập trước')+btn('qcNext','Tập tiếp')+btn('qcPlayAll','Xem liên tục')+btn('qcApprove','Duyệt & tiếp','primary')+btn('qcRedo','Tạo lại')+'</div></section><section id="shotGrid" class="qc-list"></section></div>':'<div class="shot-card-grid" id="shotGrid"></div>');
 if(!review){
  const overview=document.createElement('section');overview.className='studio-panel';overview.id='episodeOverview';host.insertBefore(overview,q('shotGrid'));
  const panel=document.createElement('section');panel.className='studio-panel';panel.id='episodePromptPanel';
  panel.innerHTML='<div class="studio-tools"><b>PROMPT TẬP '+boundEpisode+' · '+esc(scriptEpisode?.title||'')+'</b>'+btn('copyEpisodePrompts','Sao chép tất cả')+btn('downloadEpisodePrompts','Lưu TXT')+'</div><details><summary>Xem toàn bộ '+scriptScenes.length+' prompt gốc của tập</summary><textarea readonly id="episodePromptText" rows="12" style="width:100%;resize:vertical;font-family:Consolas,monospace"></textarea></details>';
  host.insertBefore(panel,q('shotGrid'));q('episodePromptText').value=allPrompts();
  q('copyEpisodePrompts').onclick=()=>copyPrompt(allPrompts());
  q('downloadEpisodePrompts').onclick=()=>{const url=URL.createObjectURL(new Blob([allPrompts()],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='EP'+String(boundEpisode).padStart(3,'0')+'_PROMPTS.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
  const full=document.createElement('section');full.className='studio-panel';full.id='fullEpisodePromptPanel';
  full.innerHTML='<b>MASTER PROMPT TOÀN TẬP · LONG VIDEO PRO</b><p class="muted">Một tập = một yêu cầu Muse. 60 giây đã nghiệm thu; mọi video đều cần QC đầu ra.</p><div id="fullEpisodeStatus">Đang lập kế hoạch…</div><details><summary>Xem prompt tổng hợp</summary><textarea id="fullEpisodeText" readonly rows="14" style="width:100%;resize:vertical"></textarea></details><div class="studio-tools"><button id="copyFullEpisode" disabled>Sao chép Master Prompt</button><button id="saveFullEpisode" disabled>Lưu Master Prompt TXT</button></div>';
  host.insertBefore(full,q('shotGrid'));
  call('episode_prompt_plan').then(x=>{
   if(!alive())return;
   const warning={DURATION_MISMATCH:'Tổng cảnh khác thời lượng mục tiêu; cần sửa JSON, không tự kéo giãn cảnh',EPISODE_OVER_60:'Tổng cảnh vượt 60 giây',REFERENCE_LIMIT_EXCEEDED:'Vượt 10 ảnh tham chiếu'};
   q('fullEpisodeStatus').textContent='Mục tiêu '+x.target_seconds+'s · Tổng cảnh '+x.planned_seconds+'s · '+x.reference_names.length+' ảnh dự kiến · '+(x.warnings.length?x.warnings.map(w=>warning[w]||w).join(' · '):'Kế hoạch khớp')+' · Tạo nguyên tập, không chia shot.';
   fullPrompt=x.prompt;q('fullEpisodeText').value=x.prompt;q('copyFullEpisode').disabled=false;q('saveFullEpisode').disabled=false;
   q('copyFullEpisode').onclick=()=>copyPrompt(x.prompt);
   q('saveFullEpisode').onclick=()=>{const url=URL.createObjectURL(new Blob([x.prompt],{type:'text/plain;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='EP'+String(boundEpisode).padStart(3,'0')+'_MASTER_PROMPT_'+x.planned_seconds+'s.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
  }).catch(e=>{if(alive())q('fullEpisodeStatus').textContent=e.message});

 }

 function toolbar(){
  const picked=rows.filter(r=>selected.has(r.scene));
  q('sceneCount').textContent=picked.length+' ô đã chọn';
  const rules=review?{sceneApproveAll:rows.some(approveable),sceneApproveSel:picked.some(approveable),sceneRedoSel:picked.some(redoable),qcApprove:rows.some(r=>r.scene===current&&approveable(r)),qcRedo:rows.some(r=>r.scene===current&&redoable(r)),qcPrev:rows.length>1,qcNext:rows.length>1,qcPlayAll:rows.some(r=>latest(r)?.source?.preview)}:{episodeQueueAll:allEpisodes.some(r=>!r.blocked&&['NEW','PREPARED'].includes(phase(r))&&!['QUEUED','DISPATCHING','SENT','UNVERIFIED'].includes(episodeQueues[String(r.episode)]?.items?.[r.scene]?.state)),sceneCreateAll:rows.some(createable),sceneCreateSel:picked.some(createable),sceneRetryFailed:rows.some(retryableFailed),episodeAdopt:rows.some(r=>r.acceptance_available),scenePause:queue.running,sceneResume:!queue.running&&Object.values(queue.items||{}).some(v=>['QUEUED','SENT','DISPATCHING'].includes(v.state))};
  for(const [id,enabled] of Object.entries(rules))q(id).disabled=busy||!enabled;
 }
 let playingAll=false;
 function move(delta,play=false){
  if(!rows.length)return;
  const i=rows.findIndex(r=>r.scene===current);
  if(i+delta<0||i+delta>=rows.length){playingAll=false;return}
  current=rows[i+delta].scene;draw();if(play){const v=q('qcMonitor').querySelector('video');if(v)v.play().catch(()=>{});else move(delta,play)}
 }
 function draw(){
  const grid=q('shotGrid'),approved=rows.filter(r=>phase(r)==='APPROVED').length;
  const sent=rows.filter(r=>['SUBMIT_ATTEMPTED','PROCESSING','DOWNLOADING','RECOVERY_REQUIRED','STATUS_UNKNOWN'].includes(phase(r))).length;
  q('shotSummary').textContent='EP '+boundEpisode+' · '+rows.length+' video toàn tập · '+approved+' đã duyệt · '+sent+' đang xử lý'+(!review?' · '+(queue.running?'Hàng đợi đang hoạt động':'Hàng đợi dừng'):'');
  if(!review){
   q('shotSummary').textContent+=' · SONG SONG LUÔN BẬT · 1 VIDEO/TẬP';
   q('episodeOverview').innerHTML='<b>HÀNG ĐỢI TOÀN SERIES · '+allEpisodes.length+' TẬP</b><div class="studio-tools">'+allEpisodes.map(r=>{const qi=episodeQueues[String(r.episode)]?.items?.[r.scene];return '<button data-jump-ep="'+r.episode+'" '+(r.episode===boundEpisode?'class="primary"':'')+'>EP '+r.episode+' · '+r.duration+'s · '+esc(qi?.state||labels[phase(r)]||phase(r))+'</button>'}).join('')+'</div>';
   q('episodeOverview').onclick=e=>{const b=e.target.closest('[data-jump-ep]');if(b){const selector=document.getElementById('studioEpisode');if(selector){selector.value=String(boundProject.episodes.findIndex(x=>x.episodeNumber===Number(b.dataset.jumpEp)));selector.dispatchEvent(new Event('change'))}}};
   const m=queue.scheduler||{},reasons={READY:'Sẵn sàng gửi',NO_ELIGIBLE_IDLE_ACCOUNT:'Chờ tài khoản đủ điều kiện',LOCAL_CHECKPOINT_LIMIT:'Chờ checkpoint đang xử lý',CONSERVATIVE_SINGLE_SLOT:'Pool chưa xác minh, giới hạn một slot',WORKER_ERROR:'Lỗi worker',TOKEN_REQUIRED:'Chưa kết nối Muse',WAITING_WORKER:'Chờ kiểm tra pool',IDLE_NO_DISPATCH:'Không có nhiệm vụ cần gửi',WAITING_VERIFIED_POOL:'Chưa xác minh pool Muse',POOL_FIELDS_UNVERIFIED:'Thiếu dữ liệu xác minh tài khoản',LOCAL_SCAN_ERROR:'Lỗi đọc checkpoint cục bộ'};
   const counts=Number.isInteger(m.capacity)?' · Slot gửi: '+m.capacity+(Number.isInteger(m.free)?' / '+m.accounts+' tài khoản (rảnh '+m.free+')':'')+' · Checkpoint: '+m.local_active:'';
   q('shotSummary').textContent+=' · '+(reasons[m.reason]||'Chưa đọc trạng thái điều phối')+counts+(m.error_type?' · '+m.error_type:'');
  }
  if(!rows.some(r=>r.scene===current))current=(rows.find(approveable)||rows[0])?.scene;
  const keep=new Set();
  for(const r of rows){
   const v=latest(r),src=v?.source,p=phase(r),key=String(r.scene),st=status(r);keep.add(key);
   let el=Array.from(grid.children).find(n=>n.dataset.scene===key);
   if(!el){el=document.createElement('section');el.dataset.scene=key;el.className=review?'studio-panel qc-row':'studio-panel shot-card';grid.append(el)}
   const signature=JSON.stringify([r.title,r.duration,r.required,r.missing,r.blocked,r.waiting,v?.version,p,v?.account_id,v?.diagnostic_code,src?.id,src?.preview,st,queue.items?.[r.scene]?.retry_count,queue.items?.[r.scene]?.job,queue.items?.[r.scene]?.error_type,selected.has(r.scene),review&&current===r.scene,r.qa_alerts]);
   if(el.dataset.signature===signature)continue;
   el.dataset.signature=signature;el.classList.toggle('master-selected',selected.has(r.scene)||(review&&current===r.scene));
   const check='<input type="checkbox" data-scene-check="'+key+'" '+(selected.has(r.scene)?'checked':'')+'>';
   const head='<div class="headrow"><label class="master-check">'+check+'<span class="tag">EP'+String(r.episode).padStart(4,'0')+' · '+r.duration+'s</span></label><span class="master-state '+(p==='APPROVED'?'approved':p==='FAILED'?'failed':'running')+'">'+esc(st)+'</span></div>';
   const name='<h3>'+esc(r.title)+'</h3>';
   if(review){const qaVi=v=>({HIGH:'Cao',MEDIUM:'Trung bình',LOW:'Thấp',CRITICAL:'Nghiêm trọng',PROMPT_TEXT_LEAK:'Lộ chữ kỹ thuật',STYLE_DRIFT:'Lệch phong cách',CHARACTER_DRIFT:'Lệch nhân vật',PROP_DRIFT:'Lệch đạo cụ',ENVIRONMENT_DRIFT:'Lệch bối cảnh',VISUAL_ARTIFACT:'Lỗi hình ảnh',ANATOMY_ERROR:'Lỗi giải phẫu',MOTION_ERROR:'Lỗi chuyển động',CONTINUITY_ERROR:'Lỗi liên tục',AUDIO_ISSUE:'Lỗi âm thanh',LIP_SYNC_ERROR:'Lỗi khớp khẩu hình',KEEP_AS_IS:'Giữ nguyên',TRIMMED_OUT:'Cắt bỏ',MANUAL_REVIEW:'Kiểm tra thủ công',RERENDER_SCENE:'Tạo lại cảnh'}[v]||v);const qa=(r.qa_alerts||[]).map(a=>'<div class="frame-qa-alert"><b>'+esc(qaVi(a.severity)+' · '+qaVi(a.issue_type))+'</b><small>'+esc(a.detail+' · '+qaVi(a.recommended_action))+'</small></div>').join('');el.innerHTML=head+name+qa+'<button data-scene-open="'+key+'">'+(current===r.scene?'Đang xem':'Xem tập')+'</button>'+failedAction(r)+recoveryAction(r);continue}
   const video=src?.preview?'<video controls playsinline preload="metadata" src="'+esc(src.preview)+'"></video>':'<div class="shot-placeholder"><span>▶</span><b>'+esc(st)+'</b></div>';
   const reasonVi={STATUS_UNAVAILABLE:'Chưa đọc được trạng thái Muse',RECEIPT_UNVERIFIED:'Biên nhận chưa xác minh',MEDIA_COLLECT_UNVERIFIED:'Chưa thu hồi được kết quả',MEDIA_DOWNLOAD_UNVERIFIED:'Tải video chưa thành công',MEDIA_DECODE_UNVERIFIED:'File tải về chưa giải mã được',MEDIA_REGISTER_UNVERIFIED:'Chưa đăng ký video vào dự án',EXISTING_MEDIA_HASH_CONFLICT:'File cũ khác file trên Muse; giữ nguyên, cần kiểm tra',MULTI_VIDEO_ORDER_UNVERIFIED:'Đã thu hồi clip; chưa xác minh thứ tự',MULTI_VIDEO_DURATION_MISMATCH:'Tổng hoặc từng đoạn sai thời lượng',MULTI_VIDEO_DUPLICATE:'Clip trùng nhau',MULTI_VIDEO_INVENTORY_CHANGED:'Danh sách clip thay đổi',MULTI_VIDEO_PART_UNVERIFIED:'Clip cần xác minh',MULTI_VIDEO_FINAL_UNVERIFIED:'Video ghép cần xác minh',MULTI_VIDEO_CONTRACT_UNSUPPORTED:'Không đủ điều kiện ghép tự động',MULTI_VIDEO_INVALID_ASSET:'Clip không hợp lệ',PROVIDER_DECLINED:'Muse từ chối tạo; xem lại nội dung trong Muse',DURATION_MISMATCH:'Video không đạt thời lượng JSON',PROVIDER_INTERNAL:'Lỗi xử lý phía Muse',TIMEOUT:'Hết thời gian phản hồi',CONNECTION:'Lỗi kết nối',HTTP_500:'Lỗi máy chủ',HTTP_502:'Lỗi gateway',HTTP_503:'Dịch vụ tạm không sẵn sàng',HTTP_504:'Gateway hết thời gian',HTTP_408:'Hết thời gian yêu cầu',CONTENT_POLICY:'Nội dung bị chặn',ASPECT_CONFLICT:'Mâu thuẫn tỷ lệ',QUOTA_OR_CREDIT:'Giới hạn lượt',RATE_LIMIT:'Giới hạn tốc độ',ACCOUNT_AUTH:'Lỗi xác thực',INVALID_INPUT:'Đầu vào không hợp lệ',PROVIDER_REASON_UNKNOWN:'Muse chưa cung cấp nguyên nhân',SUBMIT_RESPONSE_UNVERIFIED:'Chưa xác minh đã gửi'};const qi=queue.items?.[r.scene]||{};const why=v?.diagnostic_code||qi.last_failure;const details=(r.missing.length?'Thiếu '+r.missing.join(', '):r.waiting?.length?'Chờ '+r.waiting.join(', '):r.blocked||'')+(queue.items?.[r.scene]?.job?' · Job '+queue.items[r.scene].job:'')+(queue.items?.[r.scene]?.error_type?' · '+queue.items[r.scene].error_type:'')+(why?' · '+(reasonVi[why]||why):'')+(qi.retry_count?' · Thử lại '+qi.retry_count+'/2':'')+(v?.part_count?' · '+v.part_count+' clip · Mã '+v.task:'');
   const prompts='<details class="shot-prompt"><summary>Master Prompt tập '+r.episode+'</summary><textarea readonly rows="6" style="width:100%;resize:vertical;font-family:Consolas,monospace">'+esc(scriptPrompt(r.scene))+'</textarea><div class="studio-tools"><button data-copy-prompt="'+key+'">Sao chép</button>'+(v?.task?'<button data-sent-prompt="'+key+'">Prompt đã gửi</button>':'')+'</div><textarea readonly data-sent-text rows="8" style="width:100%;resize:vertical" hidden></textarea></details>';
   el.innerHTML=head+'<div class="shot-preview '+(boundAspect==='9:16'?'portrait':'')+'">'+video+'</div>'+name+prompts+'<div class="master-meta"><span>V'+(v?.version||1)+'</span><span>720p</span><span>Master '+(r.required.length-r.missing.length)+'/'+r.required.length+'</span>'+(v?.account_id?'<span>Muse · '+esc(v.account_id)+'</span>':'')+'</div>'+(details?'<small class="shot-missing">'+esc(details)+'</small>':'')+'<div class="studio-tools">'+(createable(r)?'<button class="primary" data-scene-create="'+key+'">Đưa vào hàng đợi</button>':'<span class="tag">'+esc(st)+'</span>')+failedAction(r)+recoveryAction(r)+'</div>';
  }
  for(const el of [...grid.children])if(!keep.has(el.dataset.scene))el.remove();
  if(review){
   const r=rows.find(r=>r.scene===current),v=r&&latest(r),src=v?.source,monitor=q('qcMonitor');
   q('qcTitle').textContent=r?'EP'+String(r.episode).padStart(4,'0')+' · '+r.title+' · '+status(r)+(r.qa_alerts?.length?' · Cảnh báo Gemini: '+r.qa_alerts.length+' cảnh báo':''):'Chưa có cảnh';
   const sig=String(current)+':'+(src?.preview||'');
   if(monitor.dataset.signature!==sig){monitor.dataset.signature=sig;monitor.innerHTML=src?.preview?'<video controls playsinline preload="metadata" src="'+esc(src.preview)+'"></video>':'<div class="cinema-monitor empty">Chưa có video để duyệt</div>';const player=monitor.querySelector('video');if(player)player.onended=()=>{if(playingAll)move(1,true)}}
  }
  toolbar();
 }
 async function refresh(){
  if(!alive()||busy)return;
  busy=true;try{const x=await call('shot_list');if(!alive())return;allEpisodes=x.scenes;episodeQueues=x.episode_queues||{};rows=x.scenes.filter(s=>s.episode===boundEpisode);queue=x.queue||{items:{}};draw()}
  catch(e){if(alive())q('shotMessage').textContent=e.message}
  finally{busy=false;if(alive())toolbar()}
 }
 async function act(fn){
  if(busy)return;busy=true;toolbar();let msg='';
  try{await fn();msg='Đã lưu checkpoint.'}catch(e){msg=e.message+' · Không tự gửi lại.'}
  finally{busy=false;if(alive()){q('shotMessage').textContent=msg;await refresh()}}
 }
 const add=(items,retry=false)=>call('queue_add',{scenes:items.map(r=>r.scene),approve:true,strict:false,retry});
 async function batchCreate(items){if(items.length&&confirm('Đưa '+items.length+' tập vào hàng đợi Muse? Tool sẽ tự gửi khi đủ điều kiện.'))await act(()=>add(items))}
 async function batchReview(items,redo=false){
  if(!items.length||!confirm((redo?'Tạo lại ':'Duyệt ')+items.length+' cảnh? '+(redo?'Các cảnh phụ thuộc có thể cần kiểm tra lại.':'Xác nhận đã xem nội dung các cảnh.')))return;
  await act(async()=>{
   for(const r of items){
    const v=latest(r);
    if(redo){if(v?.source&&!v.source.rejected)await call('post_reject',{id:v.source.id});await add([r],true)}
    else await call('post_approve',{id:v.source.id,review:true});
   }
  });
 }
 q('sceneAll').onclick=()=>{for(const r of rows)if(review?(approveable(r)||redoable(r)):createable(r))selected.add(r.scene);draw()};
 q('sceneNone').onclick=()=>{selected.clear();draw()};
 q('shotGrid').onchange=e=>{if(e.target.dataset.sceneCheck===undefined)return;const n=Number(e.target.dataset.sceneCheck);if(e.target.checked)selected.add(n);else selected.delete(n);draw()};
 q('shotGrid').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.sceneRecover){const r=rows.find(v=>v.scene===Number(b.dataset.sceneRecover));if(r&&latest(r)?.task)act(()=>call('shot_recover',{scene:r.scene,task:latest(r).task}));return}if(b.dataset.sceneRetry){const r=rows.find(v=>v.scene===Number(b.dataset.sceneRetry));if(r&&retryableFailed(r))retryFailed([r]);return}if(b.dataset.copyPrompt){copyPrompt(scriptPrompt(Number(b.dataset.copyPrompt)));return}if(b.dataset.sentPrompt){const r=rows.find(r=>r.scene===Number(b.dataset.sentPrompt));const v=r&&latest(r);if(v?.task)call('shot_prompt',{scene:r.scene,task:v.task}).then(x=>{const t=b.closest('details')?.querySelector('[data-sent-text]');if(t){t.hidden=false;t.value=x.prompt}}).catch(e=>{q('shotMessage').textContent='Chưa có prompt gửi được xác minh: '+e.message});return}if(b.dataset.sceneOpen){playingAll=false;current=Number(b.dataset.sceneOpen);draw()}if(b.dataset.sceneCreate){const r=rows.find(r=>r.scene===Number(b.dataset.sceneCreate));if(r&&createable(r))batchCreate([r])}};
 if(review){
  q('sceneApproveAll').onclick=()=>batchReview(rows.filter(approveable));
  q('sceneApproveSel').onclick=()=>batchReview(rows.filter(r=>selected.has(r.scene)&&approveable(r)));
  q('sceneRedoSel').onclick=()=>batchReview(rows.filter(r=>selected.has(r.scene)&&redoable(r)),true);
  q('qcPrev').onclick=()=>{playingAll=false;move(-1)};
  q('qcNext').onclick=()=>{playingAll=false;move(1)};
  q('qcPlayAll').onclick=()=>{playingAll=true;current=rows.find(r=>latest(r)?.source?.preview)?.scene;draw();q('qcMonitor').querySelector('video')?.play().catch(()=>{})};
  q('qcApprove').onclick=async()=>{const r=rows.find(r=>r.scene===current);if(r&&approveable(r)){await act(()=>call('post_approve',{id:latest(r).source.id,review:true}));if(alive())move(1)}};
  q('qcRedo').onclick=()=>batchReview(rows.filter(r=>r.scene===current&&redoable(r)),true);
 }else{
  q('episodeQueueAll').onclick=()=>{const items=allEpisodes.filter(r=>!r.blocked&&['NEW','PREPARED'].includes(phase(r)));if(items.length&&confirm('Tạo '+items.length+' tập độc lập theo JSON? Tối đa 15 Muse khả dụng.'))act(()=>call('queue_add_all',{episodes:items.map(r=>r.episode),approve:true}))};
  q('episodeAdopt').onclick=()=>act(()=>call('episode_acceptance_import',{confirm:true}));
  q('sceneCreateAll').onclick=()=>batchCreate(rows.filter(createable));
  q('sceneCreateSel').onclick=()=>batchCreate(rows.filter(r=>selected.has(r.scene)&&createable(r)));
  q('sceneRetryFailed').onclick=()=>retryFailed(rows.filter(retryableFailed));
  q('scenePause').onclick=()=>act(()=>call('queue_pause'));
  q('sceneResume').onclick=()=>act(()=>call('queue_resume'));
 }
 async function tick(){if(!alive())return;if(!document.hidden)await refresh();if(alive())setTimeout(tick,queue.running?5000:12000)}
 tick();
};
window.museShotLive=host=>window.museShotCards(host,false);

const healthBtn=document.createElement('button');healthBtn.className='muse-connection';healthBtn.textContent='MUSE2API · Kiểm tra';healthBtn.title='Kiểm tra Muse2API local, không phát sinh credit';document.querySelector('.top').insertBefore(healthBtn,$('saveBtn'));
async function checkConnection(){
 healthBtn.disabled=true;healthBtn.textContent='MUSE2API · Checking';
 try{
 const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action:'preflight'})});
 const x=await res.json();if(!res.ok)throw Error(x.error);const m=x.muse||{};
 const ready=m.state==='MODELS_REACHABLE';healthBtn.dataset.state=ready?'ready':'blocked';
 healthBtn.textContent='MUSE · '+(ready?'REACHABLE':String(m.state||'NOT VERIFIED'))+(Number.isFinite(m.available)?' / '+m.available+' free':'');
 healthBtn.title=JSON.stringify(m);
 }catch(e){healthBtn.dataset.state='blocked';healthBtn.textContent='MUSE2API · BLOCKED';healthBtn.title=e.message}
 finally{healthBtn.disabled=false}
}
healthBtn.onclick=checkConnection;checkConnection();


// One authoritative post workspace, mounted inside steps 4–7. No modal.
const postDrafts=new WeakMap();
window.museForgetProjectDrafts=(p,root,episodes)=>{postDrafts.delete(p);for(const ep of episodes||[]){try{const base="HUNGPV_TIMELINE_V25:"+root+":"+ep;for(let i=localStorage.length-1;i>=0;i--){const k=localStorage.key(i);if(k===base||k?.startsWith(base+":"))localStorage.removeItem(k)}}catch(_){}}};
window.museProjectAdmin=async(action,extra={})=>{for(let attempt=0;attempt<8;attempt++){const res=await fetch("/pilot",{method:"POST",headers:{"Content-Type":"application/json","X-Local-Session":SESSION},body:JSON.stringify({action,project,aspect,...extra})});const x=await res.json();if(res.status===409&&x.error==="Pilot busy"&&attempt<7){await new Promise(r=>setTimeout(r,500+attempt*250));continue}if(!res.ok)throw Error(x.error||"Không xử lý được dự án");return x}};
const postProgressActions=new Set(['post_smart_proxy','post_frame_validate','post_frame_preview','post_frame_render','post_frame_stills','post_render','post_upscale','post_finalize','post_approve']);
function makePostProgress(host){
 const box=document.createElement('section');box.className='studio-panel post-live-progress';box.setAttribute('role','status');
 box.style.cssText='position:sticky;top:0;z-index:40;border:1px solid #54b9a6;background:#152934';
 box.innerHTML='<div class="studio-tools"><b data-progress-title>TIẾN ĐỘ XỬ LÝ</b><strong data-progress-number></strong></div><progress max="100" style="width:100%;height:18px;accent-color:#59d3ad"></progress><p data-progress-detail class="muted small"></p>';
 host.prepend(box);box.hidden=true;
 return x=>{if(!box.isConnected)return;box.hidden=false;
  box.querySelector('[data-progress-title]').textContent=x.stage||'Đang xử lý';
  const stopped=x.state==='FAILED'||x.state==='UNKNOWN';
  box.querySelector('[data-progress-number]').textContent=stopped?(x.state==='FAILED'?'Không hoàn tất':'Chưa xác minh'):x.percent==null?'Đang xử lý':x.percent+'%'+(x.state==='RUNNING'?' · công đoạn':'');
  const bar=box.querySelector('progress');bar.hidden=stopped;if(x.percent==null)bar.removeAttribute('value');else bar.value=x.percent;
  box.querySelector('[data-progress-detail]').textContent=(x.total!=null?Number(x.done||0).toFixed(x.unit==='s'?1:0)+' / '+Number(x.total).toFixed(x.unit==='s'?1:0)+' '+x.unit+' · ':'')+'Đã chạy: '+Math.floor(x.elapsed_seconds||0)+'s';
 };
}
async function trackedPost(url,options,paint){
 if(!paint)return fetch(url,options);
 const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join(''),started=Date.now();let stopped=false,timer=null;
 paint({state:'RUNNING',stage:'Đang gửi dữ liệu local',percent:null});
 async function poll(){if(stopped)return;try{const res=await fetch('/post-progress/'+id,{headers:{'X-Local-Session':SESSION},cache:'no-store'});if(res.ok){const x=await res.json();if(!stopped)paint(x)}}catch(_){}finally{if(!stopped)timer=setTimeout(poll,750)}}
 poll();
 try{const response=await fetch(url,{...options,headers:{...options.headers,'X-Post-Progress':id}});
  let failure='Tác vụ chưa hoàn tất';
  if(!response.ok){try{const x=await response.clone().json();if(x.error)failure=x.error}catch(_){}}
  paint({state:response.ok?'DONE':'FAILED',stage:response.ok?'Hoàn tất và xác minh':failure,percent:response.ok?100:null,elapsed_seconds:(Date.now()-started)/1000});
  return response;
 }catch(e){paint({state:'UNKNOWN',stage:'Mất kết nối · chưa xác minh kết quả',percent:null,elapsed_seconds:(Date.now()-started)/1000});throw e}
 finally{stopped=true;if(timer!==null)clearTimeout(timer)}
}
window.museImportLocalVideo=async(file,paint)=>{
 const response=await trackedPost('/post-import',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Local-Session':SESSION,'X-Video-Name':encodeURIComponent(file.name)},body:file},paint);
 const x=await response.json();if(!response.ok)throw Error(x.error||'Import failed');return x;
};
window.museMakePostProgress=makePostProgress;
async function postReadWithRetry(options,alive=()=>true){
 for(let i=0;i<20;i++){
  if(!alive())throw Error('Workspace đã đổi');
  const res=await fetch('/pilot',options);const x=await res.json();
  if(res.status===409&&x.error==='Pilot busy'&&i<19){await new Promise(r=>setTimeout(r,Math.min(2000,500+i*150)));continue}
  if(!res.ok)throw Error(x.error==='Pilot busy'?'Engine đang bận. Có thể bấm tải lại hậu kỳ.':x.error);
  return x;
 }
}
window.museListLocalVideos=async()=>{
 const x=await postReadWithRetry({method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action:'post_import_projects'})});return x.projects;
};
window.musePostWorkspace=async(host,step,localContext=null)=>{
 const boundProject=localContext?.project||project,boundAspect=localContext?.aspect||aspect,boundEpisode=localContext?.episodeIndex??ep,episode=boundProject.episodes[boundEpisode].episodeNumber;
 let map=postDrafts.get(boundProject);if(!map){map=new Map();postDrafts.set(boundProject,map)}
 const key=boundAspect+':'+episode;
 if(!map.has(key))map.set(key,{clips:[],tracks:'[]',srt:'',lang:'en',target:'',audio:false,plan:'',draft:'',final:'',resolution:'2K'});
 const d=map.get(key);
 const alive=()=>host.isConnected&&(localContext!==null||(project===boundProject&&aspect===boundAspect&&ep===boundEpisode));
 let paintProgress=null;
 async function call(action,extra={}){
  if(!alive())throw Error('Dự án hoặc tập đã đổi');
  const options={method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action,project:boundProject,aspect:boundAspect,episode,whole_episode:!boundProject.postOnly,...extra})};
  if(['post_list','shot_list'].includes(action))return postReadWithRetry(options,alive);
  if(postProgressActions.has(action)&&!host.querySelector('.post-live-progress'))paintProgress=makePostProgress(host);
  const res=await trackedPost('/pilot',options,postProgressActions.has(action)?paintProgress:null);
  const x=await res.json();if(!res.ok)throw Error(x.error==='Pilot busy'?'Engine đang bận, chưa chạy thao tác. Bấm lại khi rảnh.':x.error);return x;
 }
 const q=id=>host.querySelector('#'+id);
 const btn=(id,label,extra='')=>'<button id="'+id+'" '+extra+'>'+label+'</button>';
 const video=v=>v?.preview?'<div class="cinema-monitor"><video class="post-media-preview" controls preload="metadata" src="'+esc(v.preview)+'"></video></div>':'<div class="cinema-monitor empty"><div class="monitor-play">▶</div><strong>Chưa có video</strong><small>Chọn video đã xác minh để xem tại đây.</small></div>';
 const label=v=>v.shot?'EP '+v.shot.episode+' / V'+v.shot.version:'Chưa gán cảnh · chọn thủ công';
 const sourceCard=(v,i,review)=>'<section class="studio-panel">'+video(v)+'<h3>'+esc(label(v))+'</h3><p>'+esc(v.path)+' · '+v.duration.toFixed(2)+'s</p><span class="tag">'+(v.approved?'ĐÃ DUYỆT':v.rejected?'TỪ CHỐI':'CHỜ DUYỆT')+'</span><div class="studio-tools">'+(review?'<button data-qc="'+i+'" data-review="approve" '+(v.approved||!v.preview?'disabled':'')+'>Duyệt</button><button data-qc="'+i+'" data-review="reject" '+(v.rejected?'disabled':'')+'>Từ chối / làm lại</button>':'<button data-add="'+i+'">Thêm timeline</button>')+'</div></section>';
 const exportLabel=v=>v.resolution+' · '+Number(v.duration).toFixed(2)+'s · '+(v.episode==null?'chưa gán tập':'EP '+v.episode)+' · '+v.path;
 const result='<pre id="postResult" class="studio-code post-status" role="status" style="max-height:220px;white-space:pre-wrap">Sẵn sàng · Chưa thực hiện tác vụ</pre>';
 let busy=false;
 async function draw(message=''){
  const r=await call('post_list');if(!alive())return;
  const rows=Object.values(r.sources).filter(v=>v.shot?.episode===episode);
  const exports=r.exports.filter(v=>v.episode===episode);
  const drafts=exports.filter(v=>v.resolution==='720p');
  const options=(list,selected)=>'<option value="">Chọn bản phim…</option>'+list.map((v,i)=>'<option value="'+i+'" '+(v.path===selected?'selected':'')+'>'+esc(exportLabel(v))+'</option>').join('');
  if(step===9){
   const postEpoch=r.post_epoch||'';if(d.postEpoch!==undefined&&d.postEpoch!==postEpoch)Object.assign(d,{clips:[],tracks:'[]',srt:'',lang:'en',target:'',audio:false,plan:'',draft:'',final:'',smartCuts:null,smartPlan:null,smartIds:null,frameDraft:null,frameUndo:[],frameRedo:[],frameQaAck:false});d.postEpoch=postEpoch;
   const storage='HUNGPV_TIMELINE_V25:'+r.root+':'+episode+(postEpoch?':'+postEpoch:'');
   try{const stored=JSON.parse(localStorage.getItem(storage)||'null');if(stored&&typeof stored==='object'){for(const k of ['clips','tracks','srt','lang','target','audio','plan','draft','final','resolution','smartCuts','smartPlan','smartTarget','smartIds','frameDraft','frameUndo','frameRedo','frameZoom','frameQaAck'])if(stored[k]!==undefined)d[k]=stored[k]}}catch(_){}
   function persist(){try{localStorage.setItem(storage,JSON.stringify(d))}catch(_){}}
   let sceneRows=[],approvedRows=[],sourceMap=new Map(),lastSignature='';
   host.innerHTML='<div class="cinema-editor"><section class="cinema-library"><div class="cinema-panelbar"><b>VIDEO CỦA TẬP</b><span id="editCount" class="tag"></span></div><div id="editList"></div></section><section class="cinema-preview"><div class="cinema-panelbar"><b>MÀN HÌNH XEM PHIM</b><span class="tag">720p</span></div><div id="postPreview">'+video(null)+'</div><div id="monitorInfo" class="muted small">Chọn cảnh trên timeline để xem.</div><div class="studio-tools">'+btn('playTimeline','Xem lần lượt cảnh gốc')+btn('resetTimeline','Khôi phục điểm cắt')+'</div></section><section class="cinema-inspector"><div class="cinema-panelbar"><b>HẬU KỲ TẬP ĐANG CHỌN</b></div><details open><summary>Gemini · Cắt phim điện ảnh</summary><p>1. Ghép toàn bộ cảnh đã duyệt thành phim gốc 720p. Xuất bản phân tích có số frame lớn trên từng khung hình và sóng âm thật.</p><input id="gemTarget" type="hidden" value="">'+btn('gemRequest','Ghép phim gốc & tạo gói Gemini','class="primary"')+'<div id="gemFiles"></div><p>2. Tải 1 video + 2 JSON bên trên, gửi cùng prompt. Chỉ nhập file kết quả Gemini của đúng gói.</p><label>Nhập JSON kết quả</label><input id="gemImport" type="file" accept=".json,application/json"><textarea id="gemPlan" rows="5" placeholder="Hoặc dán JSON kết quả"></textarea>'+btn('gemValidate','Kiểm tra & xem đề xuất')+'<div id="gemCutsReview"></div><label><input id="gemAudio" type="checkbox"> Tôi đã xem các điểm cắt và kiểm tra thoại / âm thanh.</label>'+btn('gemApply','Duyệt & cắt phim 720p','class="primary"')+'<p class="muted">Không gửi API Gemini, không dùng video 360p làm nguồn dựng.</p></details><details><summary>Âm thanh / phụ đề</summary><label>Audio / SFX tracks (JSON)</label><textarea id="postTracks" rows="3"></textarea><label>Phụ đề SRT (đường dẫn trong dự án)</label><input id="postSrt" class="field"><select id="postLang"><option value="en">English</option><option value="vi">Vietnamese</option></select></details><div class="studio-tools">'+btn('postBuildOriginal','Dựng bản gốc 720p')+'</div><label class="label">Bản 720p đã dựng · chọn đúng thành phẩm</label><select id="postReadyRender"></select><div class="studio-tools">'+btn('postShowReady','Xem bản đã dựng')+btn('postRender','Duyệt & xuất bản 720p (không dựng lại)','class="primary"')+'</div><div id="postDownloadReady"></div>'+result+'</section></div><section class="cinema-timeline"><div hidden><div class="cinema-panelbar"><b>TIMELINE · TỰ XẾP THEO KỊCH BẢN</b><span id="timelineStats" class="tag"></span></div><div id="timelineRuler" class="cinema-ruler"></div><div class="cinema-track"><span class="track-label">V1</span><div id="timelineBlocks" class="cinema-blocks"></div></div><div class="cinema-track secondary"><span class="track-label">A1</span><span>Âm thanh gốc của cảnh · SFX trong inspector</span></div><div class="cinema-track secondary"><span class="track-label">CC</span><span>Phụ đề SRT tùy chọn</span></div><div class="cinema-panelbar"><b>ĐIỂM CẮT IN / OUT</b></div><div id="postTimeline"></div></div><section id="frameWorkspace" class="frame-workspace"></section></section>';
   const field=(id,k,check=false)=>{const el=q(id);if(check)el.checked=!!d[k];else el.value=d[k]??'';el.oninput=()=>{d[k]=check?el.checked:el.value;persist()}};
   field('gemTarget','target');field('gemAudio','audio',true);field('gemPlan','plan');field('postTracks','tracks');field('postSrt','srt');field('postLang','lang');
   const complete=()=>d.clips.length>0&&d.clips.every(v=>v.id&&Number.isFinite(v.in)&&Number.isFinite(v.out)&&v.in>=0&&v.out>v.in&&v.out<=v.duration+.001);
   const smartValid=()=>Array.isArray(d.smartCuts)&&Array.isArray(d.smartIds)&&JSON.stringify(d.smartIds)===JSON.stringify(d.clips.map(v=>v.id));
   const displayClips=()=>d.clips;
   function selectedReady(){return drafts.find(v=>v.path===q('postReadyRender').value)}
   function readyOptions(preferred){
    const sel=q('postReadyRender');sel.replaceChildren(new Option('Chọn bản 720p đã dựng…',''));
    for(const v of drafts){const o=new Option(exportLabel(v),v.path);sel.append(o)}
    sel.value=drafts.some(v=>v.path===preferred)?preferred:(drafts.length===1?drafts[0].path:'');
   }
   function rememberReady(v){
    const i=drafts.findIndex(a=>a.path===v.path);
    if(i<0)drafts.push(v);else drafts[i]=v;
    d.draft=v.path;d.final=v.path;readyOptions(v.path);q('postDownloadReady').replaceChildren();persist();
   }
   function controls(){const ok=complete()&&!busy;for(const id of ['postBuildOriginal','gemRequest','gemValidate','gemApply'])q(id).disabled=!ok;
    q('postRender').disabled=busy||!selectedReady();q('postShowReady').disabled=busy||!selectedReady();q('playTimeline').disabled=!displayClips().some(v=>v.id)}
   readyOptions(d.draft);
   q('postReadyRender').onchange=()=>{q('postDownloadReady').replaceChildren();controls()};
   q('postShowReady').onclick=()=>{const v=selectedReady();if(!v)return;playing=false;q('postPreview').innerHTML=video(v);q('monitorInfo').textContent='BẢN 720p ĐÃ DỰNG · '+v.duration.toFixed(3)+'s'};

   function clearSmart(){d.smartCuts=null;d.smartPlan=null;d.smartIds=null;d.smartTarget=null;d.frameDraft=null;d.frameUndo=[];d.frameRedo=[];d.frameQaAck=false;d.audio=false;q('gemAudio').checked=false;q('gemCutsReview').textContent='';}
   function drawTrack(){
    const list=displayClips(),duration=list.reduce((n,v)=>n+Math.max(0,Number(v.out)-Number(v.in)||0),0),ready=d.clips.filter(v=>v.id).length;
    q('timelineStats').textContent=ready+'/'+d.clips.length+' cảnh · '+list.length+' đoạn · '+duration.toFixed(2)+'s';
    q('timelineRuler').innerHTML=Array.from({length:5},(_,i)=>'<span>'+((duration||10)*i/4).toFixed(1)+'s</span>').join('');
    q('timelineBlocks').innerHTML=list.map((v,i)=>'<button class="cinema-block '+(!v.id?'waiting':'')+'" data-monitor="'+i+'" style="flex:'+Math.max(.2,Number(v.out)-Number(v.in)||0)+'"><b>EP'+String(episode).padStart(4,'0')+'</b><small>'+(!v.id?'Chờ duyệt':(v.out-v.in).toFixed(2)+'s')+'</small></button>').join('');
    controls();
   }
   function timeline(){
    drawTrack();
    q('postTimeline').innerHTML=displayClips().map((v,i)=>'<div class="post-clip-row"><b>EP'+String(episode).padStart(4,'0')+' · '+esc(v.title)+'</b>'+(v.id?'<label>IN (s)</label><input class="field" type="number" min="0" step=".01" data-time="in" data-index="'+i+'" value="'+v.in+'" '+(smartValid()||frameValid()?'disabled':'')+'><label>OUT (s)</label><input class="field" type="number" min="0" max="'+v.duration+'" step=".01" data-time="out" data-index="'+i+'" value="'+v.out+'" '+(smartValid()||frameValid()?'disabled':'')+'>':'<p class="muted">Chờ video đã duyệt</p>')+'</div>').join('');
    q('editCount').textContent=d.clips.filter(v=>v.id).length+'/'+d.clips.length;
    q('editList').innerHTML=displayClips().map((v,i)=>'<button class="edit-scene" data-monitor="'+i+'"><b>EP'+String(episode).padStart(4,'0')+' · '+esc(v.title)+'</b><small>'+ (v.id?'ĐÃ DUYỆT · '+v.duration.toFixed(2)+'s':'CHỜ DUYỆT')+'</small></button>').join('');
   }
   async function sync(){
    const x=await call('shot_list');if(!alive())return;
    sceneRows=x.scenes.filter(s=>s.episode===episode);
    approvedRows=sceneRows.filter(s=>s.versions.at(-1)?.state==='APPROVED').map(s=>s.versions.at(-1).source);
    sourceMap=new Map(approvedRows.map(v=>[v.id,v]));
    const old=new Map((Array.isArray(d.clips)?d.clips:[]).filter(v=>v&&v.id).map(v=>[v.id,v]));
    const next=sceneRows.map(s=>{
     const v=s.versions.at(-1),src=v?.state==='APPROVED'?v.source:null,prev=src&&old.get(src.id);
     const duration=src?Number(src.duration):s.duration;
     const valid=prev&&Number.isFinite(prev.in)&&Number.isFinite(prev.out)&&0<=prev.in&&prev.in<prev.out&&prev.out<=duration+.001;
     return {scene:s.scene,title:s.title,id:src?.id||null,path:src?.path||'',duration,in:valid?prev.in:0,out:valid?prev.out:duration};
    });
    const sig=JSON.stringify(next);
    if(sig!==lastSignature){d.clips=next;if((d.smartIds&&!smartValid())||(d.frameDraft&&!frameValid()))clearSmart();lastSignature=sig;timeline();drawFrameWorkspace();persist()}
   }
   let playing=false,playIndex=0;
   function monitorAt(i,auto=false){
    const list=displayClips();if(i>=list.length){playing=false;return}
    const v=list[i],src=sourceMap.get(v.id);
    q('postPreview').innerHTML=video(src);
    q('monitorInfo').textContent='EP'+String(episode).padStart(4,'0')+' · '+v.title+' · '+(v.id?v.in+'–'+v.out+'s':'Chờ duyệt');
    const player=q('postPreview').querySelector('video');if(!player){if(auto)playing=false;return}
    let advanced=false;
    const next=()=>{if(advanced)return;advanced=true;if(playing&&auto)monitorAt(i+1,true)};
    player.onloadedmetadata=()=>{player.currentTime=Math.min(Math.max(0,v.in),player.duration);if(auto)player.play().catch(()=>{})};
    player.ontimeupdate=()=>{if(player.currentTime>=v.out){player.pause();next()}};
    player.onended=next;
   }
   q('postTimeline').oninput=e=>{const el=e.target;if(el.dataset.time&&!smartValid()&&!frameValid()){d.clips[Number(el.dataset.index)][el.dataset.time]=el.value===''?NaN:Number(el.value);drawTrack();persist()}};
   for(const id of ['timelineBlocks','editList'])q(id).onclick=e=>{const b=e.target.closest('[data-monitor]');if(!b)return;playing=false;monitorAt(Number(b.dataset.monitor))};
   q('playTimeline').onclick=()=>{playing=true;monitorAt(0,true)};
   q('resetTimeline').onclick=()=>{clearSmart();for(const v of d.clips){v.in=0;v.out=v.duration}timeline();drawFrameWorkspace();persist()};
   const gemArgs=()=>({ids:d.clips.map(v=>v.id),target_ms:0,global_v3:true});
   const getPlan=()=>JSON.parse(d.plan);
   const saveText=(name,value,type='text/plain')=>{const url=URL.createObjectURL(new Blob([value],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),15000)};
   function appendDownload(container,label,row){
    if(!row.preview)return;
    const a=document.createElement('a');a.href=row.preview;a.download=row.path.split('/').pop();a.textContent=label;a.className='smart-download';container.append(a);
   }
   q('gemRequest').onclick=()=>act(async()=>{
    if(!complete())throw Error('Duyệt đủ cảnh trước.');
    const x=await call('post_smart_proxy',gemArgs());if(!alive())return;
    const f=q('gemFiles');f.replaceChildren();
    const label=document.createElement('p');label.textContent='Gói phim tổng · '+x.analysis.total_frames+' frame · '+(x.analysis.total_ms/1000).toFixed(2)+'s';f.append(label);
    const aid=document.createElement('small');aid.textContent='Mã phân tích: '+x.analysis.analysis_id;aid.style.overflowWrap='anywhere';f.append(aid);
    appendDownload(f,'Tải video phân tích · '+x.analysis.filenames.video,x.analysis.proxy);
    for(const [title,fn] of [['Tải bản đồ phim JSON',()=>saveText(x.analysis.filenames.map,JSON.stringify(x.analysis,(k,v)=>k==='preview'?undefined:v,2),'application/json')],['Tải quy chuẩn JSON',()=>saveText(x.analysis.filenames.schema,JSON.stringify(x.schema_document,null,2),'application/json')],['Tải prompt',()=>saveText(x.analysis.filenames.prompt,x.prompt_text)],['Sao chép prompt',async()=>{try{await navigator.clipboard.writeText(x.prompt_text);q('postResult').textContent='Đã sao chép prompt.'}catch(e){saveText(x.analysis.filenames.prompt,x.prompt_text)}}]]){
     const b=document.createElement('button');b.textContent=title;b.onclick=fn;f.append(b)
    }
    const t=document.createElement('textarea');t.readOnly=true;t.rows=4;t.value=x.prompt_text;f.append(t);
    q('postPreview').innerHTML=video(x.analysis.proxy);q('monitorInfo').textContent='BẢN PHÂN TÍCH · 360p · GLOBAL FRAME · SÓNG ÂM';
    const empty={schema:'HUNGPV_SMART_CUT_V3',analysis_id:x.analysis.analysis_id,master_sha256:x.analysis.master.sha256,fps:30,total_frames:x.analysis.total_frames,discard_segments:[],protected_dialogue:[],qa_alerts:[]};
    const v=await call('post_frame_validate',{...gemArgs(),plan:empty,baseline:true});if(!alive())return;
    d.plan='';q('gemPlan').value='';q('gemImport').value='';d.frameDraft={inventory:v.inventory,plan:v.plan,wire_plan:v.wire_plan,edits:v.edits,waveform:v.waveform,baseline:true};d.frameUndo=[];d.frameRedo=[];invalidateReview();timeline();drawFrameWorkspace();persist();
    q('postResult').textContent='Gói đã lưu: '+x.root+'\\'+x.analysis.proxy.path.split('/')[0]+'\\';
   });
   function frameValid(){return !!(d.frameDraft&&d.frameDraft.wire_plan?.schema==='HUNGPV_SMART_CUT_V3'&&Array.isArray(d.frameDraft.inventory?.source_scenes)&&JSON.stringify(d.frameDraft.inventory.source_scenes.map(r=>r.source_id))===JSON.stringify(d.clips.map(v=>v.id)))}
   const frameSeconds=n=>(n/30).toFixed(3)+'s';
   const sceneLabel=n=>n===0?'TOÀN PHIM':'Cảnh '+String(n).padStart(3,'0');
   const vi=v=>({HIGH:'Cao',MEDIUM:'Trung bình',LOW:'Thấp',CRITICAL:'Nghiêm trọng',PROMPT_TEXT_LEAK:'Lộ chữ kỹ thuật',STYLE_DRIFT:'Lệch phong cách',CHARACTER_DRIFT:'Lệch nhân vật',PROP_DRIFT:'Lệch đạo cụ',ENVIRONMENT_DRIFT:'Lệch bối cảnh',VISUAL_ARTIFACT:'Lỗi hình ảnh',ANATOMY_ERROR:'Lỗi giải phẫu',MOTION_ERROR:'Lỗi chuyển động',CONTINUITY_ERROR:'Lỗi liên tục',AUDIO_ISSUE:'Lỗi âm thanh',LIP_SYNC_ERROR:'Lỗi khớp khẩu hình',KEEP_AS_IS:'Giữ nguyên',TRIMMED_OUT:'Cắt bỏ',MANUAL_REVIEW:'Kiểm tra thủ công',RERENDER_SCENE:'Tạo lại cảnh',LAST_KEEP_BEFORE:'Frame giữ cuối trước cắt',FIRST_DISCARD:'Frame bỏ đầu',LAST_DISCARD:'Frame bỏ cuối',FIRST_KEEP_AFTER:'Frame giữ đầu sau cắt'}[v]||v);
   const clone=v=>JSON.parse(JSON.stringify(v));
   const draft=()=>d.frameDraft;
   function model(){
    if(!frameValid())return null;
    const x=draft(),keep=[],discard=[],blocked=[];let total=0;
    const marks=x.plan.protected_dialogue||[];
    for(const r of x.inventory.scenes){
     const cuts=x.edits.map((e,i)=>({...e,cut:x.plan.discard_segments[i]})).filter(e=>e.enabled&&e.cut.scene===r.scene).sort((a,b)=>a.start_frame-b.start_frame);
     let pos=0;
     for(const e of cuts){
      const a=e.start_frame,b=e.end_frame_exclusive;
      if(!Number.isInteger(a)||!Number.isInteger(b)||a<pos||a>=b||b>r.frames){blocked.push('Điểm cắt sai hoặc chồng lấn '+sceneLabel(r.scene));continue}
      if(marks.some(p=>p.scene===r.scene&&a<Math.min(r.frames,p.end_frame_exclusive+5)&&b>Math.max(0,p.start_frame-5)))blocked.push(sceneLabel(r.scene)+' · cut '+(e.index+1)+' chồng lấn thoại/SFX + 5F');
      if(a>pos)keep.push({scene:r.scene,id:r.source_id,a:pos,b:a});
      discard.push({scene:r.scene,id:r.source_id,a,b,index:e.index});
      pos=b;
     }
     if(pos<r.frames)keep.push({scene:r.scene,id:r.source_id,a:pos,b:r.frames});
     if(!keep.some(k=>k.scene===r.scene))blocked.push(sceneLabel(r.scene)+' không được bỏ toàn bộ phim');
    }
    total=keep.reduce((n,s)=>n+s.b-s.a,0);
    return {keep,discard,blocked,total,removed:x.inventory.total_frames-total};
   }
   
   const frameArgs=()=>({...gemArgs(),plan:draft().wire_plan,edits:draft().edits});
   function invalidateReview(){d.audio=false;q('gemAudio').checked=false;d.frameQaAck=false;if(d.frameDraft)d.frameDraft.previewPath=null;}
   function changedPlan(){if(frameValid()){d.frameDraft.pending=true;invalidateReview();q('gemCutsReview').textContent='JSON đã thay đổi. Bấm Kiểm tra & xem đề xuất.';}else clearSmart();drawFrameWorkspace();timeline();persist()}
   q('gemImport').onchange=async e=>{const file=e.target.files?.[0];if(!file)return;if(file.size>2*1024*1024){q('postResult').textContent='JSON quá lớn.';return}d.plan=await file.text();q('gemPlan').value=d.plan;changedPlan()};
   q('gemPlan').oninput=()=>{d.plan=q('gemPlan').value;changedPlan()};
   function drawFrameWorkspace(){
    const host2=q('frameWorkspace');if(!host2)return;
    if(!frameValid()){host2.hidden=false;host2.innerHTML='<div class="frame-header"><b>GLOBAL FRAME EDITOR · 30 FPS</b></div><div class="frame-monitors"><div><b>TRƯỚC CẮT</b>'+video(null)+'</div><div><b>SAU CẮT</b>'+video(null)+'</div></div><p class="muted">Ghép phim gốc & tạo gói Gemini để hiện timeline toàn phim. Không còn cắt theo giây.</p>';return}
    host2.hidden=false;
    const x=draft(),m=model(),inv=x.inventory,qa=x.plan.qa_alerts,zoom=Number(d.frameZoom||1);
    const severe=qa.some(a=>['HIGH','CRITICAL'].includes(a.severity)&&a.recommended_action==='RERENDER_SCENE');
    const total=inv.total_frames;
    const bar=(kind)=>{
     let html='';
     if(kind==='before'){
      for(const r of inv.scenes){
       const xs=m.discard.filter(k=>k.scene===r.scene);let pos=0;
       let chunks='';
       const part=(a,b,cls,idx)=>b>a?'<button class="frame-range '+cls+'" style="flex:'+(b-a)+'" title="'+sceneLabel(r.scene)+' · Global F'+a+'–'+b+' · '+(b-a)+'F" '+(idx!=null?'data-cut-focus="'+idx+'"':'')+'>'+((b-a)>=30?b-a+'F':'')+'</button>':'';
       for(const k of xs){chunks+=part(pos,k.a,'frame-keep');chunks+=part(k.a,k.b,'frame-discard',k.index);pos=k.b}chunks+=part(pos,r.frames,'frame-keep');
       html+='<div class="frame-scene" style="flex:'+r.frames+'"><div class="frame-scene-name">'+sceneLabel(r.scene)+' · F'+r.global_start_frame+'–'+(r.global_start_frame+r.frames)+'</div><div class="frame-parts">'+chunks+'</div></div>';
      }
     }else{
      let pos=0;
      for(const s of m.keep){const count=s.b-s.a;html+='<div class="frame-scene frame-after" style="flex:'+count+'" title="'+sceneLabel(s.scene)+' · frame gốc F'+s.a+'–'+s.b+'"><div class="frame-scene-name">'+sceneLabel(s.scene)+' · F'+pos+'–'+(pos+count)+'</div><div class="frame-parts"><div class="frame-range frame-keep" style="flex:1">'+count+'F</div></div></div>';pos+=count}
     }
     return '<div class="frame-scroll"><div class="frame-bar" style="width:'+(zoom*100)+'%;min-width:'+(Math.max(500,zoom*total/2))+'px">'+html+'</div></div>';
    };
    const waveform=kind=>{
     if(!x.waveform)return '<p class="muted">Chưa có sóng âm: kiểm tra lại JSON để trích âm thanh.</p>';
     let peaks=[];
     if(kind==='before'){for(const r of inv.scenes)peaks.push(...(x.waveform[r.source_id]||[]))}
     else {for(const s of m.keep)peaks.push(...(x.waveform[s.id]||[]).slice(s.a,s.b))}
     if(!peaks.length)return '';
     const width=Math.max(500,zoom*(kind==='before'?total:m.total)/2), bins=Math.min(peaks.length,Math.max(100,Math.min(16000,Math.ceil(width))));
     const bars=Array.from({length:bins},(_,i)=>{
      const a=Math.floor(i*peaks.length/bins),b=Math.max(a+1,Math.floor((i+1)*peaks.length/bins));
      let peak=0;for(let j=a;j<b;j++)peak=Math.max(peak,peaks[j]||0);
      const h=1+Math.min(19,peak/1000*19);return 'M'+(i+.5).toFixed(1)+','+(20-h).toFixed(1)+'v'+(h*2).toFixed(1);
     }).join('');
     return '<div class="frame-scroll"><div style="width:'+(zoom*100)+'%;min-width:'+width+'px"><svg class="frame-waveform" viewBox="0 0 '+bins+' 40" preserveAspectRatio="none"><path d="'+bars+'" fill="none" stroke="#73d8b4" stroke-width="0.8"/></svg></div></div><small class="muted">A1 · Biên độ âm thanh thật, đồng bộ frame</small>';
    };
    const qaHtml=qa.length?qa.map(a=>'<div class="frame-qa-alert"><b>'+sceneLabel(a.scene)+' · '+esc(vi(a.severity))+' · '+esc(vi(a.issue_type))+'</b><small>F'+a.global_start_frame+'–'+a.global_end_frame_exclusive+' · '+esc(vi(a.recommended_action))+'</small><p>'+esc(a.detail)+'</p></div>').join(''):'<p class="muted">Không có cảnh báo QA trong JSON.</p>';
    const cards=x.plan.discard_segments.map((cut,i)=>{
     const e=x.edits[i],r=inv.scenes.find(r=>r.scene===cut.scene),a=e.start_frame,b=e.end_frame_exclusive;
     const number=(side,val,min,max)=>'<div class="frame-adjust"><button data-frame-nudge="'+i+':'+side+':-1">−1F</button><input type="number" step="1" min="'+min+'" max="'+max+'" value="'+val+'" data-frame-field="'+i+':'+side+'"><button data-frame-nudge="'+i+':'+side+':1">+1F</button></div>';
     return '<div id="frameCut'+i+'" class="frame-cut-card"><div class="frame-cut-head"><label><input type="checkbox" data-frame-toggle="'+i+'" '+(e.enabled?'checked':'')+'> '+sceneLabel(cut.scene)+' · '+esc(vi(cut.confidence))+'</label><span class="tag">'+(b-a)+'F · '+frameSeconds(b-a)+'</span></div><p>'+esc(cut.reason)+'</p><small>GLOBAL F'+(r.global_start_frame+a)+' – F'+(r.global_start_frame+b)+' (không gồm frame cuối)</small><div class="frame-fields"><div><label>FRAME BẮT ĐẦU BỎ</label>'+number('start_frame',a,0,b-1)+'</div><div><label>FRAME GIỮ TIẾP (không tính vào đoạn bỏ)</label>'+number('end_frame_exclusive',b,a+1,r.frames)+'</div></div><div class="studio-tools"><button data-frame-still="'+i+'">4 ảnh tại biên cắt</button><button data-frame-discard="'+i+'">Xem đoạn bỏ</button></div></div>';
    }).join('');
    const protectedHtml=(x.plan.protected_dialogue||[]).map(a=>'<p>'+sceneLabel(a.scene)+' · F'+a.global_start_frame+'–'+a.global_end_frame_exclusive+' + 5F · '+esc(a.dialogue)+'</p>').join('')||'<p class="muted">Không có đoạn thoại được định vị trong JSON; vẫn phải nghe và duyệt thủ công.</p>';
    host2.innerHTML='<div class="frame-header"><b>GLOBAL FRAME EDITOR · 30 FPS</b><span class="tag">TRƯỚC / SAU</span></div><div class="frame-stats"><div><small>GỐC</small><strong>'+total+'F · '+frameSeconds(total)+'</strong></div><div><small>CẮT</small><strong class="frame-red">'+m.removed+'F · '+frameSeconds(m.removed)+'</strong></div><div><small>SAU CẮT</small><strong class="frame-green">'+m.total+'F · '+frameSeconds(m.total)+'</strong></div></div><div class="studio-tools"><button id="frameUndo" '+(!d.frameUndo?.length?'disabled':'')+'>Hoàn tác</button><button id="frameRedo" '+(!d.frameRedo?.length?'disabled':'')+'>Làm lại</button><button id="frameAll">Chọn tất cả</button><button id="frameNone">Bỏ tất cả / bản gốc</button><button id="frameRestore">Khôi phục đề xuất</button><label>Zoom <select id="frameZoom">'+[1,2,4,8,16,30].map(n=>'<option value="'+n+'" '+(zoom===n?'selected':'')+'>'+n+'×</option>').join('')+'</select></label></div><h4>TRƯỚC CẮT · xanh giữ / đỏ bỏ (frame gốc)</h4>'+bar('before')+waveform('before')+'<h4>SAU CẮT · thứ tự frame dựng</h4>'+bar('after')+waveform('after')+'<div class="frame-monitors"><div><b>TRƯỚC CẮT</b><div id="frameBeforeMonitor">'+video(null)+'</div><button data-frame-preview="before">Xem phim gốc 360p</button></div><div><b>SAU CẮT</b><div id="frameAfterMonitor">'+video(null)+'</div><button data-frame-preview="after" '+(m.blocked.length?'disabled':'')+'>Xem thử phim sau cắt</button></div></div><div id="frameInspect"></div><div class="frame-warnings">'+m.blocked.concat(m.keep.filter(s=>s.b-s.a<9).map(s=>'Đoạn giữ F'+s.a+'–'+s.b+' ngắn dưới 9F; kiểm tra chớp hình.')).map(s=>'<p>'+esc(s)+'</p>').join('')+'</div><h4>ĐỀ XUẤT CẮT</h4><div class="frame-cuts">'+(cards||'<p>Giữ toàn bộ cảnh.</p>')+'</div><details open><summary>BẢO VỆ THOẠI / ÂM THANH · '+(x.plan.protected_dialogue||[]).length+'</summary>'+protectedHtml+'</details><details open><summary>CẢNH BÁO CHẤT LƯỢNG · '+qa.length+'</summary>'+qaHtml+'</details>'+(severe?'<p class="muted">Cảnh báo QA chỉ để tham khảo. Bấm Duyệt & cắt phim để xác nhận giữ nguyên nếu chấp nhận.</p>':'')+'<p class="muted">Bản xem thử là video 360p riêng, không phải thành phẩm. Chỉ dựng 720p sau khi duyệt. Thay đổi điểm cắt sẽ hủy xác nhận trước đó.</p>';
    if(q('frameQaAck'))q('frameQaAck').onchange=e=>{d.frameQaAck=e.target.checked;persist()};
    q('frameZoom').onchange=e=>{d.frameZoom=Number(e.target.value);persist();drawFrameWorkspace()};
    q('frameUndo').onclick=()=>history(-1);q('frameRedo').onclick=()=>history(1);
    q('frameAll').onclick=()=>edit(()=>{x.edits.forEach(e=>e.enabled=true)});
    q('frameNone').onclick=()=>edit(()=>{x.edits.forEach(e=>e.enabled=false)});
    q('frameRestore').onclick=()=>edit(()=>{x.edits=x.plan.discard_segments.map((c,i)=>({index:i,enabled:c.confidence!=='LOW',start_frame:c.start_frame,end_frame_exclusive:c.end_frame_exclusive}))});
    host2.onchange=e=>{
     const t=e.target;
     if(t.dataset.frameToggle!==undefined){const i=Number(t.dataset.frameToggle);edit(()=>x.edits[i].enabled=t.checked)}
     if(t.dataset.frameField){const [idx,key]=t.dataset.frameField.split(':');const n=Number(t.value);changeBoundary(Number(idx),key,n)}
    };
    host2.onclick=e=>{
     const b=e.target.closest('button');if(!b||busy)return;
     if(b.dataset.cutFocus!==undefined){q('frameCut'+b.dataset.cutFocus)?.scrollIntoView({block:'nearest'});return}
     if(b.dataset.frameNudge){const [idx,key,delta]=b.dataset.frameNudge.split(':');changeBoundary(Number(idx),key,x.edits[Number(idx)][key]+Number(delta));return}
     if(b.dataset.framePreview){const mode=b.dataset.framePreview;preview(mode);return}
     if(b.dataset.frameDiscard!==undefined){preview('discard',Number(b.dataset.frameDiscard));return}
     if(b.dataset.frameStill!==undefined)inspect(Number(b.dataset.frameStill));
    };
   }
   function edit(fn){
    if(!frameValid()||busy)return;
    d.frameUndo=(d.frameUndo||[]).slice(-29);d.frameUndo.push(clone(draft().edits));d.frameRedo=[];fn();invalidateReview();timeline();drawFrameWorkspace();persist();
   }
   function history(direction){
    const from=direction<0?'frameUndo':'frameRedo',to=direction<0?'frameRedo':'frameUndo';
    if(!d[from]?.length||!frameValid()||busy)return;
    d[to]=d[to]||[];d[to].push(clone(draft().edits));draft().edits=d[from].pop();invalidateReview();timeline();drawFrameWorkspace();persist();
   }
   function changeBoundary(i,key,n){
    const e=draft().edits[i],c=draft().plan.discard_segments[i],r=draft().inventory.scenes.find(r=>r.scene===c.scene);
    if(!Number.isInteger(n)){drawFrameWorkspace();return}
    n=key==='start_frame'?Math.max(0,Math.min(e.end_frame_exclusive-1,n)):Math.max(e.start_frame+1,Math.min(r.frames,n));
    if(n!==e[key])edit(()=>e[key]=n);else drawFrameWorkspace();
   }
   async function preview(mode,index){
    await act(async()=>{
     if(!frameValid()||draft().pending)throw Error('Nhập và kiểm tra JSON trước.');
     if(mode==='after'&&model().blocked.length)throw Error(model().blocked.join('; '));
     const x=await call('post_frame_preview',{...frameArgs(),mode,index});if(!alive())return;
     const target=mode==='before'?'frameBeforeMonitor':mode==='after'?'frameAfterMonitor':'frameInspect';
     if(mode==='after'){draft().previewPath=x.export.path;persist();}
      q(target).innerHTML=video(x.export);q(target).querySelector('video')?.play().catch(()=>{});
     q('postResult').textContent='Bản xem thử '+({before:'trước cắt',after:'sau cắt',discard:'đoạn bỏ'}[mode]||mode)+' · '+x.export.frames+'F · '+x.export.duration.toFixed(3)+'s (không phải thành phẩm)';
    });
   }
   async function inspect(index){
    await act(async()=>{const x=await call('post_frame_stills',{...frameArgs(),index});if(!alive())return;
     q('frameInspect').innerHTML='<div class="frame-stills">'+x.stills.map(s=>'<figure><img src="'+esc(s.preview||'')+'"><figcaption>'+esc(vi(s.label))+' · GLOBAL F'+s.global_frame+'</figcaption></figure>').join('')+'</div>';
    });
   }
   q('gemValidate').onclick=()=>act(async()=>{
    q('gemCutsReview').textContent='Đang kiểm tra JSON…';
    try{
     const input=getPlan();if(frameValid()&&input.analysis_id!==draft().inventory.analysis_id)throw Error('Mã phân tích không khớp gói đang mở. Hãy dùng đúng file kết quả của gói này.');
     const x=await call('post_frame_validate',{...gemArgs(),plan:input});
     if(!alive())return;
     d.smartCuts=null;d.smartPlan=null;d.smartIds=null;d.smartTarget=null;
     d.frameDraft={inventory:x.inventory,plan:x.plan,wire_plan:x.wire_plan,edits:x.edits,waveform:x.waveform};d.frameUndo=[];d.frameRedo=[];invalidateReview();
     q('gemCutsReview').textContent='JSON hợp lệ · '+x.plan.discard_segments.length+' đề xuất · xem dòng thời gian trước/sau phía dưới.';
     timeline();drawFrameWorkspace();persist();q('postResult').textContent='Chưa cắt ghép. Kiểm tra đề xuất, xem thử và duyệt.';
     q('frameWorkspace').scrollIntoView({block:'nearest'});
    }catch(e){if(alive())q('gemCutsReview').textContent=e.message;throw e}
   });
   const mixArgs=()=>({tracks:JSON.parse(d.tracks),subtitle:d.srt.trim(),subtitleLanguage:d.lang});
   async function renderFrame(){
    if(!frameValid()||draft().pending)throw Error('Nhập và kiểm tra JSON để tạo timeline đề xuất.');
     if(!draft().previewPath)throw Error('Bấm Xem thử phim sau cắt trước khi xuất.');
    if(model().blocked.length)throw Error(model().blocked.join('; '));
    const severe=draft().plan.qa_alerts.filter(a=>['HIGH','CRITICAL'].includes(a.severity)&&a.recommended_action==='RERENDER_SCENE').length;
    const short=model().keep.some(s=>s.b-s.a<9);
    if(!confirm('Duyệt hình ảnh, lời thoại và âm thanh; xuất 720p từ '+model().total+' frame giữ lại?'+(severe?' Giữ nguyên '+severe+' cảnh báo QA nghiêm trọng theo quyết định của anh.':'')+(short?' Có đoạn giữ dưới 9 frame.':'')+' Video nguồn giữ nguyên.'))return;
    d.audio=true;d.frameQaAck=true;q('gemAudio').checked=true;persist();
    playing=false;
    const x=await call('post_frame_render',{...frameArgs(),...mixArgs(),review:true,qa_ack:true,preview_path:draft().previewPath,short_ack:true});
    if(!alive())return;
    rememberReady(x.export);
    if(alive()){q('postPreview').innerHTML=video(x.export);q('monitorInfo').textContent='PHIM ĐÃ CẮT · 720p · 30 FPS';q('postResult').textContent='Đã dựng 720p · '+x.export.frames+' frame xác minh · '+x.export.duration.toFixed(3)+'s'}
   }
   q('gemApply').onclick=()=>act(renderFrame);
   q('postBuildOriginal').onclick=()=>act(async()=>{
    if(!complete())throw Error('Cần duyệt video của tập hiện tại.');
    if(!confirm('Dựng bản gốc 720p tập '+episode+' từ timeline nguồn, không áp dụng các điểm cắt Gemini?'))return;
    const x=await call('post_render',{clips:d.clips.map(v=>({id:v.id,in:v.in,out:v.out})),...mixArgs(),resolution:'720p'});
    if(!alive())return;
    rememberReady(x.export);q('postPreview').innerHTML=video(x.export);q('postResult').textContent='Đã dựng bản gốc 720p · '+x.export.duration.toFixed(3)+'s';
   });
   q('postRender').onclick=()=>act(async()=>{
    const v=selectedReady();if(!v)throw Error('Chọn bản 720p đã dựng. Nút xuất bản không dựng phim.');
    if(!confirm('Xuất chính bản 720p đã dựng '+v.duration.toFixed(3)+'s? Không áp dụng thay đổi timeline chưa dựng. Không mã hóa lại.'))return;
    const x=await call('post_finalize',{path:v.path,sha256:v.sha256,review:true});
    if(!alive())return;
    rememberReady(x.export);q('postPreview').innerHTML=video(x.export);
    q('monitorInfo').textContent='ĐÃ DUYỆT XUẤT BẢN · 720p';
    q('postResult').textContent='FINAL_APPROVED · Giữ nguyên video đã dựng · '+x.export.duration.toFixed(3)+'s · SHA-256 '+x.export.sha256+'\nFile: '+r.root+'\\'+x.export.path;
    appendDownload(q('postDownloadReady'),'Tải MP4 720p đã duyệt',x.export);
   });
   if(boundProject.postOnly){
    const pending=rows.find(v=>!v.approved&&!v.rejected);
    if(pending){
     const panel=document.createElement('section');panel.className='studio-panel';
     panel.innerHTML='<h3>VIDEO NHẬP · DUYỆT NGUỒN</h3>'+video(pending)+'<p>Video gốc được lưu riêng. Bản làm việc 720p · '+pending.duration.toFixed(2)+'s</p>'+btn('localApprove','Duyệt video nguồn & xử lý','class="primary"');
     host.prepend(panel);
     q('localApprove').onclick=()=>act(async()=>{if(!confirm('Xác nhận đã xem và duyệt nội dung video nguồn?'))return;await call('post_approve',{id:pending.id,review:true});panel.remove();await sync();drawFrameWorkspace()});
    }
   }
   await sync();drawFrameWorkspace();
   async function tick(){if(!alive())return;if(!busy&&!document.hidden&&!host.contains(document.activeElement)){try{await sync()}catch(e){if(alive())q('postResult').textContent=e.message}}if(alive())setTimeout(tick,complete()?20000:8000)}
   setTimeout(tick,complete()?20000:8000);
  }else if(step===14){
   host.innerHTML='<div class="cinema-upscale"><section class="cinema-preview"><div class="cinema-panelbar"><b>PHIM GỐC · 720p</b><span class="tag">NGUỒN ĐÃ KHÓA</span></div><div id="upSource">'+video(null)+'</div><div id="upSourceMeta" class="muted small">Chưa có bản dựng</div></section><section class="cinema-preview"><div class="cinema-panelbar"><b>XEM BẢN NÂNG ĐỘ PHÂN GIẢI</b><span id="upTargetLabel" class="tag">2K</span></div><div id="postPreview">'+video(null)+'</div><div id="upOutputMeta" class="muted small">Chưa upscale</div></section><section class="studio-panel upscale-controls"><h3>Nâng độ phân giải bản dựng 720p</h3><p>Không dựng lại timeline, không gọi Muse. FFmpeg Lanczos, không phải AI Super Resolution.</p><label class="label">Bản dựng</label><select id="draftSelect">'+options(drafts,d.draft)+'</select><label class="label">Độ phân giải</label><select id="upRes"><option>1080p</option><option>2K</option><option>4K</option></select><div class="studio-tools">'+btn('upRun','Nâng độ phân giải','class="primary"')+'</div>'+result+'</section></div>';
   q('upRes').value=d.resolution;const targetLabel=()=>{const heights={'1080p':1080,'2K':1440,'4K':2160},h=heights[d.resolution],w=Math.round(h*16/9);q('upTargetLabel').textContent=d.resolution+' · '+(boundAspect==='9:16'?h+'×'+w:w+'×'+h)};q('upRes').onchange=()=>{d.resolution=q('upRes').value;targetLabel();showSource()};targetLabel();
   const selected=()=>q('draftSelect').value===''?null:drafts[Number(q('draftSelect').value)];
   function showSource(){const v=selected();d.draft=v?.path||'';q('upSource').innerHTML=video(v);q('upSourceMeta').textContent=v?exportLabel(v):'Dựng phim 720p ở bước 05 trước.';const out=v?exports.find(a=>a.parent_path===v.path&&a.parent_sha256===v.sha256&&a.resolution===d.resolution):null;q('postPreview').innerHTML=video(out);q('upOutputMeta').textContent=out?exportLabel(out):'Chưa có bản upscale tương ứng.';q('upRun').disabled=!v||busy}
   q('draftSelect').onchange=showSource;
   if(drafts.length===1&&!d.draft)q('draftSelect').value='0';showSource();
   q('upRun').onclick=()=>act(async()=>{const v=selected();if(!v)throw Error('Chọn bản dựng 720p từ bước 05.');const x=await call('post_upscale',{path:v.path,sha256:v.sha256,resolution:d.resolution});d.final=x.export.path;if(alive()){q('postPreview').innerHTML=video(x.export);q('upOutputMeta').textContent=exportLabel(x.export);q('postResult').textContent=x.state+' · '+x.export.resolution+' · '+x.export.path}});
  }else{
   host.innerHTML='<section class="studio-panel"><h3>Duyệt cuối & xuất MP4</h3><p>Chỉ bấm Duyệt phim & xác minh xuất sau khi xem toàn bộ phim.</p><label class="label">Bản phim</label><select id="finalSelect">'+options(exports,d.final)+'</select><div id="postPreview"></div><div id="finalActions"></div>'+result+'</section>';
   const selected=()=>q('finalSelect').value===''?null:exports[Number(q('finalSelect').value)];
   function show(){const v=selected();d.final=v?.path||'';q('postPreview').innerHTML=video(v);q('finalActions').innerHTML=v?'<p class="studio-code">'+esc(v.path)+' · SHA-256 '+esc(v.sha256)+'</p>'+btn('finalApprove','Duyệt phim & xác minh xuất','class="primary" '+(!v.preview?'disabled':'')):'<p>Chọn phim đã dựng.</p>';if(v){q('finalApprove').onclick=()=>act(async()=>{const x=await call('post_finalize',{path:v.path,sha256:v.sha256,review:true});if(!alive())return;q('postResult').textContent='FINAL_APPROVED · '+x.export.sha256+'\nFile: '+r.root+'\\'+x.export.path;if(x.export.preview){const a=document.createElement('a');a.href=x.export.preview;a.download='EP_'+episode+'_'+x.export.resolution+'.mp4';a.textContent='Tải MP4 đã duyệt';q('finalActions').append(a)}})}}
   host.firstElementChild.classList.add('cinema-export');
   q('finalSelect').onchange=show;if(exports.length===1&&!d.final)q('finalSelect').value='0';show();
  }
  if(message&&q('postResult'))q('postResult').textContent=message;
 }
 async function act(fn){if(busy)return;busy=true;const output=q('postResult');const btns=[...host.querySelectorAll('button')].filter(b=>!b.disabled);btns.forEach(b=>b.disabled=true);if(output)output.textContent='Đang xử lý…';try{await fn()}catch(e){if(alive()&&q('postResult'))q('postResult').textContent=e.message}finally{busy=false;btns.forEach(b=>b.disabled=false);if(alive()&&step===9&&q('postRender')){const ok=d.clips.length>0&&d.clips.every(v=>v.id&&Number.isFinite(v.in)&&Number.isFinite(v.out)&&v.in>=0&&v.out>v.in&&v.out<=v.duration+.001);for(const id of ['postBuildOriginal','gemRequest','gemValidate','gemApply'])q(id).disabled=!ok;const ready=!!q('postReadyRender')?.value;q('postRender').disabled=!ready;q('postShowReady').disabled=!ready;}if(alive()&&step===14&&q('upRun'))q('upRun').disabled=q('draftSelect').value===''}}
 host.innerHTML='<p>Đang đọc thư viện video đã xác minh…</p>';
 try{await draw()}catch(e){if(alive()){
  host.replaceChildren();const panel=document.createElement('section');panel.className='studio-panel';
  const message=document.createElement('p');message.textContent=e.message;panel.append(message);
  const retry=document.createElement('button');retry.textContent='Tải lại màn hậu kỳ';retry.className='primary';retry.onclick=()=>window.musePostWorkspace(host,step,localContext);panel.append(retry);host.append(panel);
 }}
};

// Direct card actions. Polling is read-only; server recovery performs status/collect.
let masterBusy=false,masterPollBusy=false;
window.museMasterRegistry=async()=>{
 if(masterPollBusy)return;
 masterPollBusy=true;
 const boundProject=project,boundAspect=aspect;
 try{
  const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action:'master_list',project:boundProject,aspect:boundAspect})});
  const x=await res.json();if(!res.ok)throw Error(x.error);
  if(project===boundProject&&aspect===boundAspect)window.dispatchEvent(new CustomEvent('muse-master-registry',{detail:{project:boundProject,rows:x.masters,jobs:x.jobs||{},queue:x.queue||{}}}));
 }finally{masterPollBusy=false}
};
window.museMasterBatch=async(items,action)=>{
 if(masterBusy||!Array.isArray(items)||!items.length)return;
 const boundProject=project,boundAspect=aspect;
 if(!['master_submit','master_regenerate','master_approve','master_status'].includes(action))return;
 const title={master_submit:'Tạo ảnh',master_regenerate:'Tạo lại',master_approve:'Duyệt',master_status:'Kiểm tra nhiệm vụ'}[action];
 if((items.length>1||action==='master_regenerate')&&!confirm(title+' '+items.length+' Master? '+(action==='master_approve'?'Xác nhận đã xem các ảnh được chọn.':'Có thể phát sinh lượt Muse; giữ nguyên ảnh và checkpoint cũ.')))return;
 masterBusy=true;
 const report={total:items.length,done:0,ok:0,failed:0,errors:[],busy:true};
 const publish=()=>window.dispatchEvent(new CustomEvent('muse-master-batch',{detail:{project:boundProject,...report,errors:[...report.errors]}}));
 publish();
 try{
  for(const item of items){
   if(project!==boundProject||aspect!==boundAspect)break;
   try{
    const data={action,project:boundProject,aspect:boundAspect,asset:item.name,approve:action!=='master_approve',review:action==='master_approve'};
    if(action!=='master_submit')data.expected_task=item.task;
    if(action==='master_approve')data.expected_sha256=item.sha256;
    let x;
    for(let attempt=0;attempt<10;attempt++){
     const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify(data)});
     x=await res.json();
     // Only a confirmed pre-dispatch lock rejection is safe to retry.
     if(res.status===409&&x.error==='Pilot busy'&&attempt<9){await new Promise(r=>setTimeout(r,600+attempt*300));continue}
     if(!res.ok)throw Error(x.error||'Request failed');
     break;
    }
    if(project===boundProject&&aspect===boundAspect)window.dispatchEvent(new CustomEvent('muse-master-action',{detail:{project:boundProject,asset:item.name,row:x.master,job:x.job}}));
    if(action!=='master_status'&&x.state==='SUBMISSION_UNVERIFIED')throw Error('Chưa xác minh gửi. Không gửi lại.');
    if(action!=='master_status'&&x.state==='FAILED')throw Error('Muse xác nhận thất bại. Mở chi tiết thẻ để xem nguyên nhân.');
    report.ok++;
   }catch(e){report.failed++;report.errors.push(item.name+': '+e.message)}
   report.done++;publish();
  }
 }finally{
  masterBusy=false;report.busy=false;publish();
  if(project===boundProject&&aspect===boundAspect)window.museMasterRegistry().catch(()=>{});
 }
};
window.museMasterQueueControl=async(action)=>{const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action,project,aspect,confirm:action==="master_queue_cancel_waiting"})});const x=await res.json();if(!res.ok)throw Error(x.error);await window.museMasterRegistry()};
window.museMasterAction=(asset,action,expected={})=>window.museMasterBatch([{name:asset.name,...expected}],action);
window.museMasterLive=asset=>window.museMasterAction(asset,'master_submit');
let monitorBusy=false;
async function monitor(){
 if(monitorBusy)return;monitorBusy=true;
 try{
  const res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action:'muse_monitor',project,aspect})});
  const x=await res.json();if(!res.ok)throw Error(x.error);
  window.dispatchEvent(new CustomEvent('muse-pool-update',{detail:x}));
 }catch(e){if(e.message!=='Pilot busy')window.dispatchEvent(new CustomEvent('muse-pool-update',{detail:{state:'UNAVAILABLE',accounts:[]}}))}finally{monitorBusy=false}
}
setInterval(()=>{if(!document.hidden&&document.querySelector('#masterGrid'))window.museMasterRegistry().catch(()=>{})},8000);
setInterval(()=>{if(!document.hidden)monitor()},15000);
monitor();

window.museConnectionSettings=()=>{
 modal('MUSE2API · VM LAN DIRECT','<p>Windows → HUNGPV-MUSE2API-LINUX qua mạng quản trị riêng. Không dùng Center, Flow2API hoặc SSH tunnel cho kết nối mới.</p><label class="label">Base URL</label><input class="field" id="directBase" value="http://192.168.231.2:19610" autocomplete="off"><label class="label">Muse2API Client API key</label><input class="field" id="directToken" type="password" autocomplete="off" placeholder="Nhập token lần đầu"><label><input type="checkbox" id="directRemember" checked> Ghi nhớ token bằng Windows DPAPI (Desktop)</label><p>Token mã hóa theo tài khoản Windows, không ghi vào GitHub, JSON dự án hay log. REACHABLE chưa chứng minh tạo media LIVE.</p><div class="studio-tools"><button class="primary" id="directSave">Kiểm tra & kết nối</button><button id="directClear">Ngắt & quên token</button></div><pre id="directResult" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>');
 const result=$('directResult');
 async function call(action,extra={}){
  let res;
  try{res=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action,...extra})})}
  catch(e){throw Error('Backend Studio đã mất kết nối. Mở lại bằng biểu tượng Desktop.')}
  const x=await res.json();if(!res.ok)throw Error(x.error);return x;
 }
 let busy=false;
 $('directSave').onclick=async()=>{if(busy)return;busy=true;const key=$('directToken').value,base=$('directBase').value.trim();$('directToken').value='';result.textContent='Đang xác minh Muse VM...';try{const r=await call('connection_set',{base,token:key,remember:$('directRemember').checked});result.textContent=JSON.stringify(r,null,2)}catch(e){result.textContent=e.message}finally{busy=false;checkConnection()}};
 $('directClear').onclick=async()=>{if(busy)return;busy=true;try{result.textContent=JSON.stringify(await call('connection_clear'),null,2)}catch(e){result.textContent=e.message}finally{busy=false;checkConnection()}};
 call('preflight').then(r=>{if($('directResult')!==result)return;const m=r.muse||{};if(m.base)$('directBase').value=m.base;result.textContent=JSON.stringify(m,null,2)}).catch(e=>{result.textContent=e.message});
};

if(DESKTOP_FLAG){
 const exitBtn=document.createElement('button');exitBtn.textContent='Thoát Studio';exitBtn.title='Dừng backend local, không dừng Muse VM';document.querySelector('.top').append(exitBtn);
 exitBtn.onclick=async()=>{if(!confirm('Thoát Studio? Các tác vụ Muse đã gửi vẫn chạy trên VM. Lưu bản nháp trước khi thoát.'))return;
 try{const r=await fetch('/pilot',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Session':SESSION},body:JSON.stringify({action:'desktop_exit'})});const x=await r.json();if(!r.ok)throw Error(x.error);document.body.textContent='Studio đã đóng. Mở lại bằng biểu tượng Desktop.';window.close()}catch(e){toast(e.message)}};
}
</script>"""
    page=page.replace("</body>",panel.replace("SESSION",json.dumps(session)).replace("DESKTOP_FLAG","true" if desktop else "false")+"</body>")
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def reply(self,status,data,kind="application/json; charset=utf-8"):
            raw=data.encode() if isinstance(data,str) else json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(raw)
        def valid_host(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def media_get(self,ticket):
            entry=tickets.get(ticket)
            if not entry:return self.reply(404,{"error":"Media not found"})
            path,root,stat_key,expected_hash=entry
            from app.muse_studio_post import inside
            try:
                p=inside(root,path.relative_to(root).as_posix(),{".mp4",".mov",".mkv",".png",".jpg",".jpeg",".webp"})
                st=p.stat()
                if fingerprint(st)!=stat_key:raise ValueError("Media changed")
                size=st.st_size
                start,end=0,size-1
                request_range=self.headers.get("Range")
                if request_range:
                    m=re.fullmatch(r"bytes=(\d+)-(\d*)",request_range)
                    if not m:raise ValueError("Unsupported range")
                    start=int(m[1]);end=min(size-1,int(m[2])) if m[2] else size-1
                    if not 0<=start<=end<size:raise ValueError("Invalid range")
                self.send_response(206 if request_range else 200)
                self.send_header("Content-Type",mimetypes.guess_type(str(p))[0] or "video/mp4")
                self.send_header("Content-Length",str(end-start+1));self.send_header("Accept-Ranges","bytes")
                self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
                if request_range:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                self.end_headers()
                with p.open("rb") as stream:
                    stream.seek(start);remaining=end-start+1
                    while remaining:
                        chunk=stream.read(min(1024*1024,remaining))
                        if not chunk:break
                        self.wfile.write(chunk);remaining-=len(chunk)
            except (BrokenPipeError,ConnectionResetError):return
            except (ValueError,OSError):
                self.reply(416,{"error":"Media unavailable or changed"})
        def do_GET(self):
            if not self.valid_host():return self.reply(403,{"error":"Local host required"})
            if self.path=="/":return self.reply(200,page,"text/html; charset=utf-8")
            if desktop and self.path=="/desktop-info":return self.reply(200,{"product":dw.PRODUCT,"workspace":workspace})
            if re.fullmatch(r"/media/[A-Za-z0-9_-]{43}",self.path):
                return self.media_get(self.path.split("/")[-1])
            if re.fullmatch(r"/post-progress/[0-9a-f]{32}",self.path):
                if not secrets.compare_digest(self.headers.get("X-Local-Session",""),session):return self.reply(403,{"error":"Local session required"})
                from app import muse_post_progress
                row=muse_post_progress.read(self.path.rsplit("/",1)[-1])
                return self.reply(200,row) if row is not None else self.reply(404,{"error":"Progress not found"})
            self.reply(404,{"error":"Not found"})
        def attach_previews(self,d,r):
            from app.muse_studio_post import inside
            from app.media import file_sha256
            root=base/("muse-direct-"+digest({"project":d["project"],"aspect":d["aspect"]})[:24])
            def ticket(row):
                try:
                    p=inside(root,row["path"],{".mp4",".mov",".mkv",".png",".jpg",".jpeg",".webp"})
                    before=fingerprint(p.stat())
                    expected=row.get("sha256",row.get("id"))
                    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected):return None
                    entry=(p,root,before,expected)
                    # Preview-only reuse. All submit, approval and export validation
                    # still perform fresh hashes via their existing verification paths.
                    for old,record in list(tickets.items()):
                        if record==entry:return "/media/"+old
                    if file_sha256(p)!=expected or fingerprint(p.stat())!=before:return None
                    t=secrets.token_urlsafe(32)
                    if len(tickets)>=1024:tickets.pop(next(iter(tickets)))
                    tickets[t]=entry
                    return "/media/"+t
                except (ValueError,OSError,KeyError):return None
            if r.get("state")=="GEMINI_PROXY_READY":
                r["analysis"]["proxy"]["preview"]=ticket(r["analysis"]["proxy"])
                for row in r["analysis"]["thumbnails"]:row["preview"]=ticket(row)
            elif r.get("state")=="FRAME_STILLS_READY":
                for row in r["stills"]:row["preview"]=ticket(row)
            elif r.get("state")=="SHOT_REGISTRY":
                for scene in r["scenes"]:
                    for v in scene["versions"]:
                        if v["source"]:v["source"]["preview"]=ticket(v["source"])
            elif r.get("state")=="MASTER_REGISTRY":
                for row in r["masters"].values():row["preview"]=ticket(row)
            elif r.get("state") in ("MASTER_APPROVED","MASTER_REVIEW_REQUIRED"):r["master"]["preview"]=ticket(r["master"])
            elif r.get("state")=="POST_REGISTRY":
                for row in list(r["sources"].values())+r["exports"]:row["preview"]=ticket(row)
            elif r.get("state")=="MEDIA_VERIFIED":r["preview"]=ticket(r["post_source"])
            elif r.get("state") in ("FRAME_PREVIEW_READY","DRAFT_RENDERED","UPSCALE_RENDERED","UPSCALE_REUSED","FINAL_APPROVED"):r["export"]["preview"]=ticket(r["export"])

        def do_POST(self):
            if not self.valid_host() or self.path not in ("/pilot","/post-import") or self.headers.get("Origin")!=f"http://127.0.0.1:{self.server.server_port}" or not secrets.compare_digest(self.headers.get("X-Local-Session",""),session):
                return self.reply(403,{"error":"Local session required"})
            try:
                n=int(self.headers.get("Content-Length","0"))
                if self.path=="/post-import":
                    from app import muse_post_import
                    from urllib.parse import unquote
                    self.close_connection=True
                    if self.headers.get("Content-Type")!="application/octet-stream" or not 0<n<=muse_post_import.MAX_BYTES:raise ValueError("Invalid video upload size or type")
                    if closing.is_set() or not lock.acquire(timeout=1.5):return self.reply(409,{"error":"Pilot busy; try again"})
                    try:
                        if closing.is_set():return self.reply(503,{"error":"Studio closing"})
                        self.connection.settimeout(120)
                        from app import muse_post_progress
                        from contextlib import nullcontext
                        key=self.headers.get("X-Post-Progress")
                        with muse_post_progress.operation(key,"post_import") if key else nullcontext():
                            result=muse_post_import.create(base,self.rfile,n,unquote(self.headers.get("X-Video-Name","")),sys.modules[__name__])
                    finally:lock.release()
                    return self.reply(200,result)
                if not 0<n<=8*1024*1024:raise ValueError("Request size")
                d=json.loads(self.rfile.read(n))
                if closing.is_set():return self.reply(503,{"error":"Studio closing"})
                # Pool diagnostics only: independent HTTP session, no project mutations,
                # no use of this read as scheduler authorization.
                if d.get("action")=="muse_monitor":
                    if not monitor_gate.acquire(blocking=False):return self.reply(409,{"error":"Pilot busy"})
                    try:return self.reply(200,run_action(d,base))
                    finally:monitor_gate.release()
                if not lock.acquire(timeout=1.5):return self.reply(409,{"error":"Pilot busy"})
                try:
                    if closing.is_set():return self.reply(503,{"error":"Studio closing"})
                    if desktop and d.get("action")=="desktop_exit":
                        closing.set()
                        self.reply(200,{"state":"CLOSED"})
                        threading.Thread(target=self.server.shutdown,daemon=True).start()
                        return
                    from app import muse_post_progress
                    from contextlib import nullcontext
                    key=self.headers.get("X-Post-Progress") if str(d.get("action","")).startswith("post_") else None
                    with muse_post_progress.operation(key,d["action"]) if key else nullcontext():
                        r=run_action(d,base)
                    if r.get("state") in ("PROJECT_RESET","PROJECT_RESTORED","PROJECT_REPAIRED"):
                        affected=Path(r["root"])
                        for key,entry in list(tickets.items()):
                            if entry[1]==affected:tickets.pop(key,None)
                        scheduler_status.pop(affected.name,None)
                    if r.get("state")=="SHOT_REGISTRY":
                        from app import muse_direct_connection as direct
                        key="muse-direct-"+digest({"project":d["project"],"aspect":d["aspect"]})[:24]
                        r["queue"]["scheduler"]={"reason":"TOKEN_REQUIRED"} if direct._config is None else scheduler_status.get(key,scheduler_status.get("worker",{"reason":"WAITING_WORKER"}))
                    if r.get("state") in ("FRAME_STILLS_READY","FRAME_PREVIEW_READY","GEMINI_PROXY_READY","SHOT_REGISTRY","POST_REGISTRY","MEDIA_VERIFIED","DRAFT_RENDERED","MASTER_REGISTRY","MASTER_APPROVED","MASTER_REVIEW_REQUIRED","UPSCALE_RENDERED","UPSCALE_REUSED","FINAL_APPROVED"):self.attach_previews(d,r)
                finally:lock.release()
                self.reply(200,r)
            except (ValueError,FileNotFoundError,FileExistsError) as e:
                self.reply(400,{"error":str(e)[:300]})
            except Exception:
                self.reply(500,{"error":"Muse2API or local media verification blocked. Check same task status; no direct resend."})
    with ThreadingHTTPServer(("127.0.0.1",dw.PORT if desktop else 0),Handler) as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print(url,flush=True)
        if desktop:dw.open_window(url,base.parent)
        else:webbrowser.open(url)
        server.serve_forever()

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True,type=Path);ap.add_argument("--preflight",action="store_true");ap.add_argument("--desktop",action="store_true");args=ap.parse_args()
    root=args.root.resolve();root.mkdir(parents=True,exist_ok=True)
    if args.preflight:
        print(json.dumps(preflight(),ensure_ascii=True));return
    if args.desktop:
        from app import muse_desktop_window as dw
        try:serve(root,desktop=True)
        except Exception as exc:
            dw.show_error("Studio startup failed ("+type(exc).__name__+"). Check port 19731 and Chrome/Edge. No task was submitted.")
    else:serve(root)
if __name__=="__main__":
    main()
