"""Read-only recovery of multiple video segments from one confirmed provider job.

Never infer narrative order from transport order, filenames or download time.
Keep a manifest of the original asset identities and all verified local parts.
"""
import hashlib, json, math, uuid
from . import media, muse_studio_post as post

MAX_PARTS=60

class ReviewRequired(ValueError):
    def __init__(self,code,count=0):
        super().__init__(code)
        self.code=code
        self.count=count

def video_assets(raw):
    """Recognize explicit result collections without dropping extra video URLs.
    Generic list position is NOT evidence of segment order.
    """
    result=raw.get("result")
    result=result if isinstance(result,dict) else {}
    lists=[v for owner in (result,raw) for key in ("assets","videos","segments") if isinstance(v:=owner.get(key),list) and v]
    if not lists:return None
    def normalize(items):
        out=[]
        for x in items:
            if isinstance(x,str):x={"url":x}
            if not isinstance(x,dict):raise ValueError("Invalid video asset")
            url=x.get("assetId") or x.get("url")
            if not isinstance(url,str) or not url:raise ValueError("Missing video asset URL")
            if x.get("type","video")!="video" or x.get("mime","video/mp4")!="video/mp4":raise ValueError("Unexpected video asset type")
            row={"type":"video","assetId":url,"mime":"video/mp4"}
            for key in ("segment_index","start_ms","end_ms"):
                if type(x.get(key)) is int:row[key]=x[key]
            out.append(row)
        return out
    rows=normalize(lists[0])
    if any(normalize(v)!=rows for v in lists[1:]):raise ValueError("Conflicting video asset collections")
    # Some gateways also expose the first result as a legacy singular URL.
    for url in (result.get("url"),raw.get("url")):
        if url and url not in {r["assetId"] for r in rows}:raise ValueError("Conflicting singular video URL")
    return rows

def ordered_indices(rows,seconds):
    n=len(rows)
    if all(type(x.get("start_ms")) is int and type(x.get("end_ms")) is int for x in rows):
        order=sorted(range(n),key=lambda i:rows[i]["start_ms"])
        end=0
        for i in order:
            x=rows[i]
            if x["start_ms"]!=end or x["end_ms"]<=end:return None
            end=x["end_ms"]
        if end!=seconds*1000:return None
        # When both kinds of order metadata exist they must agree.
        if any("segment_index" in x for x in rows):
            values=[rows[i].get("segment_index") for i in order]
            if values not in (list(range(n)),list(range(1,n+1))):return None
        return order
    if any("start_ms" in x or "end_ms" in x for x in rows):return None
    values=[x.get("segment_index") for x in rows]
    if not all(type(v) is int for v in values):return None
    if sorted(values) not in (list(range(n)),list(range(1,n+1))):return None
    return sorted(range(n),key=lambda i:values[i])

def recover(root,manifest,task,job,assets,client):
    from .muse_movie_pilot import save_new
    seconds=manifest.get("duration");aspect=manifest.get("size")
    n=len(assets)
    if type(seconds) is not int or not 10<seconds<=60 or not 2<=n<=MAX_PARTS or aspect not in post.ASPECTS:
        raise ReviewRequired("MULTI_VIDEO_CONTRACT_UNSUPPORTED",n)
    if any(not isinstance(x,dict) or x.get("type")!="video" or x.get("mime")!="video/mp4" or not isinstance(x.get("assetId"),str) or not x["assetId"] for x in assets):
        raise ReviewRequired("MULTI_VIDEO_INVALID_ASSET",n)
    ids=[hashlib.sha256(x["assetId"].encode()).hexdigest() for x in assets]
    if len(set(ids))!=n:raise ReviewRequired("MULTI_VIDEO_DUPLICATE",n)
    # Stable filenames derived from asset identity, not returned array order.
    rows=[{"asset_sha256":key,**{k:x[k] for k in ("segment_index","start_ms","end_ms") if k in x}} for key,x in zip(ids,assets)]
    inventory={"task":task,"job":job,"duration":seconds,"aspect":aspect,"assets":sorted(rows,key=lambda x:x["asset_sha256"])}
    inv=root/(task+".multi.inventory.json")
    if inv.exists():
        if json.loads(post.inside(root,inv.name,{".json"}).read_text(encoding="utf-8"))!=inventory:
            raise ReviewRequired("MULTI_VIDEO_INVENTORY_CHANGED",n)
    else:save_new(inv,inventory)
    parts=[];hashes=[];durations=[]
    for x,key in zip(assets,ids):
        path=root/(task+".part-"+key+".mp4")
        proof=root/(task+".part-"+key+".json")
        if proof.exists():
            saved=json.loads(post.inside(root,proof.name,{".json"}).read_text(encoding="utf-8"))
            if saved.get("asset_sha256")!=key or saved.get("job")!=job:raise ReviewRequired("MULTI_VIDEO_INVENTORY_CHANGED",n)
            _,sha,info=post.verify(root,path.name,aspect,saved["sha256"])
        else:
            if path.exists():raise ReviewRequired("MULTI_VIDEO_PART_UNVERIFIED",n)
            tmp=root/(task+".download-"+uuid.uuid4().hex+".mp4")
            try:
                client.download(x["assetId"],tmp,expected_kind="video")
                _,sha,info=post.verify(root,tmp.name,aspect,decode=True)
                post.replace_checkpoint(tmp,path)
                save_new(proof,{"job":job,"asset_sha256":key,"sha256":sha,"duration":info["duration_seconds"]})
            finally:tmp.unlink(missing_ok=True)
        parts.append(path);hashes.append(sha);durations.append(info["duration_seconds"])
    if len(set(hashes))!=n:raise ReviewRequired("MULTI_VIDEO_DUPLICATE",n)
    order=ordered_indices(rows,seconds)
    if order is None:raise ReviewRequired("MULTI_VIDEO_ORDER_UNVERIFIED",n)
    if any("start_ms" in x for x in rows):
        if any(abs(durations[i]-(rows[i]["end_ms"]-rows[i]["start_ms"])/1000)>0.5 for i in order):
            raise ReviewRequired("MULTI_VIDEO_DURATION_MISMATCH",n)
    if any(not math.isfinite(v) or v<=0 for v in durations) or abs(sum(durations)-seconds)>1:
        raise ReviewRequired("MULTI_VIDEO_DURATION_MISMATCH",n)
    dest=root/(task+".mp4")
    evidence=root/(task+".direct.media.json")
    expected_parts=[{"path":parts[i].name,"sha256":hashes[i],"duration":durations[i],"asset_sha256":ids[i]} for i in order]
    if evidence.exists():
        saved=json.loads(post.inside(root,evidence.name,{".json"}).read_text(encoding="utf-8"))
        if saved.get("job")!=job or saved.get("parts")!=expected_parts or saved.get("relative_path")!=dest.name:raise ReviewRequired("MULTI_VIDEO_INVENTORY_CHANGED",n)
        post.verify(root,dest.name,aspect,saved["sha256"])
        return saved
    if dest.exists():raise ReviewRequired("MULTI_VIDEO_FINAL_UNVERIFIED",n)
    tmp=root/(task+".merge-"+uuid.uuid4().hex+".mp4")
    try:
        media.concat_scenes([parts[i] for i in order],tmp,aspect)
        _,sha,info=post.verify(root,tmp.name,aspect,decode=True)
        if abs(info["duration_seconds"]-seconds)>1:raise ReviewRequired("MULTI_VIDEO_DURATION_MISMATCH",n)
        if any(media.file_sha256(path)!=h for path,h in zip(parts,hashes)):raise ReviewRequired("MULTI_VIDEO_INVENTORY_CHANGED",n)
        post.replace_checkpoint(tmp,dest)
        saved={"kind":"video","decoded":True,"relative_path":dest.name,"sha256":sha,"job":job,"recovery":"ORDERED_SEGMENTS","parts":expected_parts,"actual_seconds":info["duration_seconds"]}
        save_new(evidence,saved)
        return saved
    finally:tmp.unlink(missing_ok=True)
