"""Read-only full episode prompt planner and gateway contract inspection."""
import argparse,json
from pathlib import Path

def plan(project,episode,aspect):
    if aspect not in ("9:16","16:9"):raise ValueError("Invalid aspect")
    matches=[e for e in project["episodes"] if e["episodeNumber"]==episode]
    if len(matches)!=1:raise ValueError("Invalid episode")
    e=matches[0]; scenes=e["scenes"]
    if not scenes:raise ValueError("No scenes")
    assets={a["name"]:a for a in project.get("masterAssets",[])}
    if len(assets)!=len(project.get("masterAssets",[])):raise ValueError("Duplicate Master")
    target=e.get("targetDurationSeconds",project.get("exportSettings",{}).get("episodeDurationSeconds"))
    if target is not None and (type(target) is not int or not 1<=target<=60):raise ValueError("Episode target must be 1–60 seconds")
    start=0;names=[];blocks=[];timeline=[]
    for s in scenes:
        duration=s.get("durationSeconds",10)
        if type(duration) is not int or not 1<=duration<=10:raise ValueError("Scene duration must be 1–10 seconds")
        if not isinstance(s.get("videoPrompt"),str) or not s["videoPrompt"].strip():raise ValueError("Missing video prompt")
        used=list(dict.fromkeys(s.get("assetNames",[])))
        for n in used:
            if n not in assets:raise ValueError("Unknown Master: "+n)
            if n not in names:names.append(n)
        end=start+duration
        timeline.append({"scene":s["sceneNumber"],"start":start,"end":end,"duration":duration})
        blocks.append(f"SCENE {s['sceneNumber']} | GLOBAL {start:02d}s–{end:02d}s | {duration}s\nTitle (metadata only): {s['title']}\nOriginal scene direction (local timecodes relative to this scene):\n{s['videoPrompt']}")
        for k in ("dialogue","audioPrompt","soundDesign","camera","cut","transition","continuityMode","dependencies","technicalSpecs"):
            v=s.get(k)
            if v:
                blocks[-1]+="\n"+k+" (production instructions, not on-screen text): "+(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False))
        if used:blocks[-1]+="\nMaster identities: "+", ".join(used)
        start=end
    if target is None:target=start
    refs=[n for n in names if assets[n]["category"] not in ("voice","audio","style")]
    warnings=[]
    if start!=target:warnings.append("DURATION_MISMATCH")
    if start>60:warnings.append("EPISODE_OVER_60")
    if len(refs)>10:warnings.append("REFERENCE_LIMIT_EXCEEDED")
    parts=[f"Create ONE continuous edited film, episode {episode}. Planned duration: {start} seconds. Aspect ratio: {aspect}. 720p. Follow the chronological global scene intervals and interpret each original scene's timestamps as local. Execute deliberate cinematic cuts; never display technical labels, asset IDs, or timecodes. Preserve the exact original dialogue and all essential action."]
    for k in ("masterPrompt","consistencyRules","logline"):
        v=project.get(k)
        if v:parts.append(k+" (production context):\n"+(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False)))
    for k in ("masterPrompt","episodePrompt","synopsis","consistencyRules"):
        v=e.get(k)
        if v:parts.append("Episode "+k+":\n"+(v if isinstance(v,str) else json.dumps(v,ensure_ascii=False)))
    if names:
        parts.append("MASTER ASSETS (identifiers are metadata, never visible):\n"+"\n".join(f"{n} ({assets[n]['category']}): "+str(assets[n].get("description") or "")+"\n"+str(assets[n].get("prompt") or "") for n in names))
    if refs:parts.append("PLANNED IMAGE ORDER (requires verified approved images before generation):\n"+"\n".join(f"Image {i+1}: {n}" for i,n in enumerate(refs)))
    parts.extend(blocks)
    return {"target_seconds":target,"planned_seconds":start,"aspect":aspect,"reference_names":refs,"timeline":timeline,"warnings":warnings,"prompt":"\n\n".join(parts),"dispatch_enabled":False}

def episode_number(project,episode):
    matches=[e for e in project["episodes"] if e["episodeNumber"]==episode]
    if len(matches)!=1 or not matches[0]["scenes"]:raise ValueError("Invalid episode")
    return max(s["sceneNumber"] for s in matches[0]["scenes"])+1

def episode_unit(project,episode,aspect):
    """A synthetic production unit, never part of the original script or its digest."""
    number=episode_number(project,episode)
    e=next(e for e in project["episodes"] if e["episodeNumber"]==episode)
    x=plan(project,episode,aspect)
    if x["warnings"]:raise ValueError("Episode plan blocked: "+", ".join(x["warnings"]))
    return {"sceneNumber":number,"title":e["title"],"durationSeconds":x["planned_seconds"],
            "videoPrompt":x["prompt"],"assetNames":x["reference_names"],
            "dialogue":"","whole_episode":True,
            "script_dialogue":"\n".join(s.get("dialogue","") for s in e["scenes"])}

def acceptance_folder(root,episode):
    return root.parent.parent/"LONG_VIDEO_ACCEPTANCE"/root.name/("EP%04d"%episode)

def acceptance_exists(root,episode):
    folder=acceptance_folder(root,episode)
    return any((folder/name).exists() for name in ("SUBMIT_ATTEMPT.json","PROVIDER_RECEIPT.json","MEDIA_EVIDENCE.json"))

def adopt_acceptance(root,project,episode,aspect,pilot):
    """Explicit local import of a verified acceptance job. Never sends a request."""
    import os, shutil, uuid
    from . import muse_studio_post as post, muse_master_live as master, muse_shot_cards as cards, muse_direct_connection as direct, media
    folder=acceptance_folder(root,episode)
    if not folder.is_dir() or folder.resolve()!=folder:raise ValueError("Acceptance directory unavailable")
    def load(name):
        return json.loads(post.inside(folder,name,{".json"}).read_text(encoding="utf-8"))
    attempt=load("SUBMIT_ATTEMPT.json");receipt=load("PROVIDER_RECEIPT.json");ev=load("MEDIA_EVIDENCE.json")
    unit=episode_unit(project,episode,aspect)
    names=unit["assetNames"];refs=master.approved_refs(root,names)
    if set(refs)!=set(names):raise ValueError("Approved Master missing")
    old={"episode":episode,"duration":60,"size":aspect,"prompt":unit["videoPrompt"],"references":[{"name":n,"sha256":media.file_sha256(post.inside(root,refs[n],master.IMAGE_EXT))} for n in names]}
    oldtask="long60-"+pilot.digest({"project":root.name,"manifest":old})[:40]
    if unit["durationSeconds"]!=60 or attempt.get("manifest")!=old or attempt.get("task")!=oldtask or receipt.get("task")!=oldtask or receipt.get("job")!=ev.get("job") or not direct.observed_id(receipt.get("job")) or receipt.get("base") not in (direct.VM_BASE,"http://127.0.0.1:19610") or ev.get("episode")!=episode or ev.get("requested_seconds")!=60 or ev.get("duration_pass") is not True or ev.get("resolution_pass") is not True:
        raise ValueError("Acceptance identity or evidence mismatch")
    src,h,info=post.verify(folder,"EP%04d_NATIVE_60S.mp4"%episode,aspect,ev["sha256"],decode=True)
    if abs(info["duration_seconds"]-60)>1:raise ValueError("Acceptance duration mismatch")
    task="shot-"+oldtask.split("-",1)[1]
    stem=f"ep-{episode}-sc-{unit['sceneNumber']}"
    binding=root/(stem+".binding.json")
    spec={"task":task,"references":refs,"whole_episode":True}
    for b in cards.bindings(root):
        if b["episode"]==episode and b["scene"]==unit["sceneNumber"] and (b["task"]!=task or b["version"]!=1):raise ValueError("Episode already has a different production version")
    if binding.exists():
        if json.loads(post.inside(root,binding.name,{".json"}).read_text(encoding="utf-8"))!=spec:raise ValueError("Episode binding changed")
    else:pilot.save_new(binding,spec)
    marker=root/(task+".submit.json")
    if not marker.exists():pilot.save_new(marker,{"task":task,"state":"IMPORTED_ACCEPTANCE","original_task":oldtask})
    dest=root/(task+".mp4")
    if not dest.exists():
        tmp=root/("acceptance-"+uuid.uuid4().hex+".tmp")
        try:
            shutil.copyfile(src,tmp)
            if media.file_sha256(tmp)!=h:raise ValueError("Acceptance copy SHA256 mismatch")
            os.replace(tmp,dest)
        finally:tmp.unlink(missing_ok=True)
    post.verify(root,dest.name,aspect,h)
    manifest=direct.make_manifest("movie",root.name,root,task,"video",unit["videoPrompt"],[refs[n] for n in names],duration=60,size=aspect)
    rec=root/(task+".direct.receipt.json")
    if not rec.exists():pilot.save_new(rec,{"task":task,"kind":"video","job":receipt["job"],"base":receipt["base"],"manifest":manifest})
    media_evidence=root/(task+".direct.media.json")
    if not media_evidence.exists():pilot.save_new(media_evidence,{"kind":"video","decoded":True,"relative_path":dest.name,"sha256":h})
    result=post.register(root,dest.name,aspect,"DIRECT_MUSE_VERIFIED",h,task,shot={"episode":episode,"scene":unit["sceneNumber"],"version":1})
    index=cards.read(root);index[task]={"state":"MEDIA_VERIFIED","job":receipt["job"],"requested_seconds":60,"actual_seconds":info["duration_seconds"]}
    cards.save(root,index)
    return {"state":"ACCEPTANCE_IMPORTED","episode":episode,"task":task,"sha256":h,"source":result["source"]}

def contract(doc):
    """Inspect explicit bounds/enum for POST /v1/videos. No POST request."""
    try:
        s=doc["paths"]["/v1/videos"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        def resolve(v):
            for _ in range(12):
                if "$ref" not in v:return v
                ref=v["$ref"]
                if not ref.startswith("#/"):raise ValueError("External ref")
                v=doc
                for p in ref[2:].split("/"):v=v[p.replace("~1","/").replace("~0","~")]
            raise ValueError("Cyclic ref")
        s=resolve(s)
        d=resolve(s["properties"]["duration"])
        enum=d.get("enum")
        if isinstance(enum,list) and all(type(n) is int for n in enum):
            return {"state":"SCHEMA_ENUM","durations":enum,"schema_allows_60":60 in enum}
        if d.get("type")=="integer" and type(d.get("maximum")) in (int,float):
            return {"state":"SCHEMA_BOUNDS","minimum":d.get("minimum"),"maximum":d["maximum"],"schema_allows_60":d.get("minimum",1)<=60<=d["maximum"]}
    except (KeyError,TypeError,ValueError):pass
    return {"state":"DURATION_CONTRACT_UNVERIFIED","schema_allows_60":None}

def audit(root):
    from . import muse_direct_connection as direct
    direct.init_store(root.parent/"CONFIG")
    p=direct.preflight()
    result={"preflight":p.get("state"),"client_allowed_seconds":[5,6,8,10],"gateway":{"state":"DURATION_CONTRACT_UNVERIFIED","schema_allows_60":None},"live_60_verified":False,"generation_sent":False}
    if p.get("state")=="MODELS_REACHABLE":
        try:
            client=direct.Direct.from_saved("movie").client
            doc=client._request("GET","/openapi.json",timeout=10)
            result["gateway"]=contract(doc)
        except Exception:
            result["gateway"]["state"]="OPENAPI_UNAVAILABLE"
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--root",required=True);args=ap.parse_args()
    print(json.dumps(audit(Path(args.root).resolve()),ensure_ascii=True,indent=2))
if __name__=="__main__":main()
