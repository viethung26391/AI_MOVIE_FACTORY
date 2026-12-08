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
