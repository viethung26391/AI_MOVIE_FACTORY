"""Offline Gemini handoff, reusing the existing HF12 edit-plan validator."""
from . import muse_studio_post as post, hf12_director as director

def inventory(root,aspect,data):
    ids=data.get("ids")
    target=data.get("target_ms")
    episode=data.get("episode")
    if not isinstance(ids,list) or not 1<=len(ids)<=400 or any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids):
        raise ValueError("Select approved sources in story order")
    if type(episode) is not int or episode<1 or type(target) is not int or target<200:
        raise ValueError("Invalid episode or final target duration")
    registry=post.state(root)["sources"];rows=[]
    # Audio remains uncertain unless the operator explicitly reviews the cut boundaries.
    reviewed=data.get("reviewed_audio") is True
    for k in ids:
        row=registry.get(k)
        if not row or row.get("approved") is not True:raise ValueError("Every source must be approved")
        p,h,info=post.verify(root,row["path"],aspect,k)
        rows.append({"shot_id":k,"sha256":h,"path":str(p),"filename":p.name,"duration_ms":round(info["duration_seconds"]*1000),"locked_dialogue":[],"aligned_dialogue":[],"uncertain_audio":bool(info["has_audio"] and not reviewed)})
    if target>sum(r["duration_ms"] for r in rows):raise ValueError("Target exceeds source footage")
    # Use stable revision keyed to current sources, timing and audio-review policy.
    import hashlib,json
    revision=int(hashlib.sha256(json.dumps([ids,target,reviewed,aspect],separators=(",",":")).encode()).hexdigest()[:12],16)
    return {"schema":"HF12_EDIT_V1","project_id":root.name,"episode":episode,"revision":revision,"target_ms":target,"aspect":aspect,"shots":rows}

def process(root,aspect,data):
    inv=inventory(root,aspect,data)
    if data["action"]=="post_gemini_request":
        request=director.director_request(inv)
        request["instructions"]+=" Upload the actual approved video files in source order. Filenames and sha256 identify source media. Inspect real video and audio; protect every spoken line, essential action and intentional pause. If timing is uncertain, preserve the full clip and report the conflict. Human review of every proposed cut is mandatory. Return JSON only."
        return {"state":"GEMINI_REQUEST_READY","request":request,"sources":[{"filename":r["filename"],"path":r["path"],"sha256":r["sha256"]} for r in inv["shots"]]}
    if data["action"]!="post_gemini_validate":raise ValueError("Unknown Gemini action")
    if data.get("review") is not True:raise ValueError("Review every cut and dialogue boundary before applying")
    plan=data.get("plan")
    if not isinstance(plan,dict):raise ValueError("Edit plan must be an object")
    cuts,_,total=director.validate_edit(inv,plan)
    return {"state":"GEMINI_EDIT_VALIDATED","duration_ms":total,"clips":[{"id":c["sha256"],"in":c["in"],"out":c["out"]} for c in cuts]}
