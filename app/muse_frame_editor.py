"""V2 frame-authoritative editorial contract; no external AI calls.

30fps normalized timeline. Local frame indices are half-open; global coordinates
are checked, never independently rounded from displayed seconds.
"""
import array, hashlib, json, math, os, tempfile, uuid
from pathlib import Path
from . import media, muse_studio_post as post, muse_smart_cut as legacy

SCHEMA="HUNGPV_SMART_CUT_V2"
FPS=30
SAMPLES=1600
HUD=84
WAVE=48
ISSUES={"PROMPT_TEXT_LEAK","STYLE_DRIFT","CHARACTER_DRIFT","PROP_DRIFT","ENVIRONMENT_DRIFT","VISUAL_ARTIFACT","ANATOMY_ERROR","MOTION_ERROR","CONTINUITY_ERROR","AUDIO_ISSUE","LIP_SYNC_ERROR"}
SEVERITY={"LOW","MEDIUM","HIGH","CRITICAL"}
ACTIONS={"KEEP_AS_IS","TRIMMED_OUT","MANUAL_REVIEW","RERENDER_SCENE"}
CONFIDENCE={"HIGH","MEDIUM","LOW"}

def _obj(properties):
    return {"type":"object","properties":properties,"required":list(properties),"additionalProperties":False}

def _enum(values):return {"type":"string","enum":sorted(values)}
def _arr(item):return {"type":"array","items":item}
def _i():return {"type":"integer","minimum":0}
def _s():return {"type":"string"}
def schema():
    interval={"start_frame":_i(),"end_frame_exclusive":_i(),"global_start_frame":_i(),"global_end_frame_exclusive":_i()}
    scene={"scene":_i(),"source_id":_s()}
    keep=_obj({**scene,**interval})
    discard=_obj({**scene,**interval,"reason":_s(),"confidence":_enum(CONFIDENCE)})
    protected=_obj({**scene,**interval,"dialogue":_s()})
    alert=_obj({**scene,**interval,"severity":_enum(SEVERITY),"issue_type":_enum(ISSUES),"recommended_action":_enum(ACTIONS),"detail":_s()})
    return {"$schema":"https://json-schema.org/draft/2020-12/schema",**_obj({"schema":{"const":SCHEMA},"analysis_id":_s(),"source_info":_obj({"fps":{"const":30},"total_frames":_i(),"optimized_frames":_i()}),"keep_segments":_arr(keep),"discard_segments":_arr(discard),"protected_dialogue":_arr(protected),"qa_alerts":_arr(alert)})}

def prompt(inv):
    return """# HUNGPV SMART CUT & CONTINUITY QA PRO V2
You are a senior film editor and AI-video continuity/audio quality supervisor.
Analyze the actual moving 360p picture, original audio, embedded half-second thumbnails, waveform, SCENE_MAP.json (also named GEMINI_ANALYSIS_REQUEST.json), and SMART_CUT_SCHEMA.json. The large yellow GLOBAL FRAME and green LOCAL FRAME counters update every frame. All indices refer to a normalized constant 30 FPS timeline, starting at zero. Timecode is a display aid only. Each embedded still thumbnail has its own frame index; do not mistake the intentionally still rail or HUD for frozen footage or text leaks. The waveform is real amplitude, not a speech transcript. The waveform shows a moving two-second window centered on the current frame.
Remove needless dead air, stiff/idle poses, static holds, repeated or redundant motion and removable artifacts. Start with a strong hook but preserve story, essential reactions, intentional pauses, continuity and meaningful action. Listen to dialogue and sound effects. Protect each observed essential spoken interval in protected_dialogue, including important SFX. The engine adds five-frame safety padding around each protected interval within its scene. Never propose a removal that overlaps that padding. When uncertain, keep footage and flag manual review rather than claiming a precise observation. Cuts are integer frame intervals [start_frame,end_frame_exclusive) LOCAL to each scene; include the corresponding global_start_frame and global_end_frame_exclusive equal to scene.global_start_frame plus each local boundary. No cut may cross scene boundaries. No reordering, speed changes, synthetic footage, or prompt rewriting. Retain at least one interval per scene. Keep and discard intervals must partition every scene exactly, in script order, without gaps or overlaps. Keep at least one frame; prefer segments longer than 0.3s. A discard may be internal; include its reason and HIGH/MEDIUM/LOW confidence. If the observed evidence is only half-second samples, do not fabricate finer timing. Label uncertain cuts LOW or keep the footage. source_info.optimized_frames is the integer sum of retained frame counts. Target duration is a preference, not a requirement.
Report visual/audio QA issues with real scene-local/global frame ranges, severity and recommended action. Detect PROMPT_TEXT_LEAK, STYLE_DRIFT, CHARACTER_DRIFT, PROP_DRIFT, ENVIRONMENT_DRIFT, VISUAL_ARTIFACT, ANATOMY_ERROR, MOTION_ERROR, CONTINUITY_ERROR, AUDIO_ISSUE and LIP_SYNC_ERROR only when supported. Actions: KEEP_AS_IS, TRIMMED_OUT, MANUAL_REVIEW, RERENDER_SCENE. Flag an unusable scene for review/rerender; retain its footage in the proposal rather than deleting it. No automatic rerender or render authorization.
Copy analysis_id and every scene/source_id exactly from the supplied source map. Never invent or shorten identifiers. Return exactly one JSON object matching SMART_CUT_SCHEMA.json. No Markdown or text outside JSON. Use English for all reasons and details; preserve original spoken dialogue language.
"""+"Analysis ID: "+inv["analysis_id"]+"\nFPS: 30\nTotal frames: "+str(inv["total_frames"])+"\nTarget seconds: "+str(inv.get("target_ms")/1000 if inv.get("target_ms") else "not specified")+"\n"

def normalization(frames):
    return f"fps=30,tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={frames},setpts=PTS-STARTPTS"

def font():
    candidates=[Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"consolab.ttf",Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"arialbd.ttf",Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")]
    for p in candidates:
        if p.is_file():return str(p).replace("\\","/").replace(":","\\:")
    return legacy._font()

def hud_filter(row,w,h,f):
    offset=row["global_start_frame"]
    common=f"fontfile='{f}':x=7:fontcolor=white"
    g=r"%{eif\:n+"+str(offset)+r"\:d\:6}"
    l=r"%{eif\:n\:d\:6}"
    gt=r"%{pts\:hms\:"+f"{offset/30:.9f}"+"}"
    lt=r"%{pts\:hms}"
    return (normalization(row["frames"])+f",scale={w}:{h},setsar=1,pad={w}:{h+HUD}:0:{HUD}:color=black,"
        f"drawtext={common}:y=3:fontsize=20:text='SCENE S{row['scene']:03d}  30 FPS',"
        f"drawtext={common}:y=25:fontsize=23:fontcolor=yellow:text='GLOBAL F{g}',"
        f"drawtext={common}:y=50:fontsize=23:fontcolor=0x80ffba:text='LOCAL  F{l}',"
        f"drawtext={common}:y=72:fontsize=10:text='G {gt}  L {lt}'")

def audio_peaks(source,frames):
    p=media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-i",str(source),"-map","0:a:0","-ac","1","-ar","48000","-f","s16le","-"],capture_output=True,check=True,timeout=3600)
    a=array.array("h");a.frombytes(p.stdout)
    import sys
    if sys.byteorder!="little":a.byteswap()
    return [max((abs(x) for x in a[i*SAMPLES:(i+1)*SAMPLES]),default=0) for i in range(frames)]

def timeline_waveform(root,aspect,inv):
    out={}
    for r in inv["scenes"]:
        if r["has_audio"]:
            src,sha,_=post.verify(root,r["path"],aspect,r["source_id"])
            out[r["source_id"]]=[round(v*1000/32768) for v in audio_peaks(src,r["frames"])]
            if media.file_sha256(src)!=sha:raise ValueError("Source changed during waveform extraction")
        else:out[r["source_id"]]=[0]*r["frames"]
    return out

def waveform_raw(source,path,frames):
    """Real PCM peak envelope, 60 frame bins around the current frame.
    Each output row is a raster, never synthetic audio observations.
    """
    from . import muse_post_progress as progress
    progress.stage("Đọc âm thanh gốc")
    peaks=audio_peaks(source,frames)
    progress.stage("Tạo sóng âm",frames,"frame")
    width,height=180,32
    # Precompute the exact same RGB cells; no change to waveform data or pixels.
    dark=b"\x10\x18\x20";green=b"\x78\xe1\xb3";yellow=b"\xff\xdc\x52"
    cells=[[((green if abs(y-16)<=v else dark)*2+dark) for v in range(16)] for y in range(height)]
    marker=yellow*2+dark
    with path.open("xb") as out:
        for n in range(frames):
            heights=[max(0,round(15*peaks[i]/32768)) if 0<=i<len(peaks) else 0 for i in range(n-30,n+30)]
            out.write(b"".join(b"".join(marker if i==30 else row[v] for i,v in enumerate(heights)) for row in cells))
            if n%15==0 or n==frames-1:progress.advance(n+1)
    return width,height

def embed(source,dest,w,h,f,frames):
    """source has clean main picture plus large HUD; add waveform and two half-second stills."""
    full=h+HUD
    tw,th=w//2,full//2
    wave=dest.with_suffix(".wave.raw")
    try:
        ww,wh=waveform_raw(source,wave,frames)
        label=f"fontfile='{f}':fontsize=18:fontcolor=yellow:x=4"
        fg=(f"[0:v]split=2[main][sample];[main]pad={w}:{full+WAVE+th+40}:0:0:color=0x101820[base];"
            f"[1:v]scale={w}:{WAVE}:flags=neighbor,setsar=1[wave];[base][wave]overlay=0:{full}:eof_action=repeat[b];"
            f"[sample]select='not(mod(n,15))',setpts=N/(2*TB),scale={tw}:{th},pad={tw}:{th+40}:0:0:color=0x101820,"
            f"drawtext={label}:y={th+2}:text='F%{{eif\:n*15\:d\:6}}',drawtext=fontfile='{f}':fontsize=12:fontcolor=white:x=4:y={th+23}:text='T %{{pts\:hms}}',"
            f"tile=2x1,setpts=N/TB[rail];[b][rail]overlay=0:{full+WAVE}:eof_action=repeat:shortest=0:repeatlast=1[out]")
        legacy._ff(["-i",source,"-f","rawvideo","-pixel_format","rgb24","-video_size",f"{ww}x{wh}","-framerate","30","-i",wave,"-filter_complex_threads","1","-filter_complex",fg,"-map","[out]","-map","0:a:0","-frames:v",str(frames),"-c:v","libx264","-threads","2","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",dest])
        info=media.probe_media(dest)
        if legacy._count_frames(dest)!=frames or (info["width"],info["height"])!=(w,full+WAVE+th+40) or not info["has_audio"]:raise ValueError("Frame HUD proxy verification failed")
        return info
    finally:wave.unlink(missing_ok=True)

def _interval(item,row):
    a,b=item.get("start_frame"),item.get("end_frame_exclusive")
    ga,gb=item.get("global_start_frame"),item.get("global_end_frame_exclusive")
    if any(type(x) is not int for x in (a,b,ga,gb)) or not 0<=a<b<=row["frames"] or ga!=row["global_start_frame"]+a or gb!=row["global_start_frame"]+b:
        raise ValueError(f'S{row["scene"]:03d}: invalid local/global frame interval')
    return a,b

def _keys(x,keys):
    if not isinstance(x,dict) or set(x)!=set(keys.split()):raise ValueError("Invalid V2 JSON fields")

def _text(x):
    if not isinstance(x,str) or len(x)>4000:raise ValueError("Invalid editorial note")

def complement(intervals,total):
    out=[];last=0
    for a,b in intervals:
        if a<last:raise ValueError("Overlapping or unordered frames")
        if a>last:out.append((last,a))
        last=b
    if last<total:out.append((last,total))
    return out

def stamp(row,a,b):
    return {"scene":row["scene"],"source_id":row["source_id"],"start_frame":a,"end_frame_exclusive":b,"global_start_frame":row["global_start_frame"]+a,"global_end_frame_exclusive":row["global_start_frame"]+b}

def parse(inv,plan):
    _keys(plan,"schema analysis_id source_info keep_segments discard_segments protected_dialogue qa_alerts")
    if plan["schema"]!=SCHEMA or plan["analysis_id"]!=inv["analysis_id"]:raise ValueError("Analysis ID/schema mismatch")
    _keys(plan["source_info"],"fps total_frames optimized_frames")
    info=plan["source_info"]
    if any(type(info[k]) is not int for k in info) or info["fps"]!=30 or info["total_frames"]!=inv["total_frames"]:raise ValueError("Source frame count mismatch")
    rows={r["scene"]:r for r in inv["scenes"]}
    seq="scene source_id start_frame end_frame_exclusive global_start_frame global_end_frame_exclusive"
    groups={}
    for key,extra in (("keep_segments",""),("discard_segments"," reason confidence"),("protected_dialogue"," dialogue"),("qa_alerts"," severity issue_type recommended_action detail")):
        items=plan[key]
        if not isinstance(items,list) or len(items)>800:raise ValueError("Invalid segment list")
        groups[key]={n:[] for n in rows}
        last=-1
        for it in items:
            _keys(it,seq+extra)
            row=rows.get(it["scene"]) if type(it["scene"]) is int else None
            if not row or it["source_id"]!=row["source_id"]:raise ValueError("Scene/source SHA mismatch")
            a,b=_interval(it,row)
            if key in ("keep_segments","discard_segments") and it["global_start_frame"]<last:raise ValueError("Segments not in source order")
            last=it["global_start_frame"]
            if key=="discard_segments":
                _text(it["reason"])
                if it["confidence"] not in CONFIDENCE:raise ValueError("Invalid cut confidence")
            elif key=="protected_dialogue":_text(it["dialogue"])
            elif key=="qa_alerts":
                _text(it["detail"])
                if it["severity"] not in SEVERITY or it["issue_type"] not in ISSUES or it["recommended_action"] not in ACTIONS:raise ValueError("Invalid QA alert")
            groups[key][row["scene"]].append(it)
    total=0
    for n,row in rows.items():
        keep=[_interval(x,row) for x in groups["keep_segments"][n]]
        discard=[_interval(x,row) for x in groups["discard_segments"][n]]
        if not keep or complement(keep,row["frames"])!=discard:raise ValueError(f"S{n:03d}: keep/discard must partition source exactly")
        total+=sum(b-a for a,b in keep)
    if total!=info["optimized_frames"]:raise ValueError("Optimized frame count mismatch")
    return groups

def v1_to_v2(inv,plan,result):
    rows={r["source_id"]:r for r in inv["scenes"]}
    keeps=[];discards=[];total=0
    for r in inv["scenes"]:
        intervals=[]
        for c in result["clips"]:
            if c["id"]!=r["source_id"]:continue
            a,b=round(c["in"]*30),round(c["out"]*30)
            intervals.append((a,b));keeps.append(stamp(r,a,b));total+=b-a
        for a,b in complement(intervals,r["frames"]):
            note=next((x["notes"] for x in result["notes"] if x["scene"]==r["scene"]),"Legacy cut")
            discards.append({**stamp(r,a,b),"reason":note,"confidence":"LOW"})
    return {"schema":SCHEMA,"analysis_id":inv["analysis_id"],"source_info":{"fps":30,"total_frames":inv["total_frames"],"optimized_frames":total},"keep_segments":keeps,"discard_segments":discards,"protected_dialogue":[],"qa_alerts":[]}

def validate(root,aspect,data):
    plan=data.get("plan")
    if not isinstance(plan,dict) or not isinstance(plan.get("analysis_id"),str):raise ValueError("Invalid Smart Cut plan")
    inv=legacy.resolve_inventory(root,aspect,data,plan["analysis_id"])
    if plan.get("schema")==legacy.SCHEMA:
        plan=v1_to_v2(inv,plan,legacy.validate(root,aspect,data))
    groups=parse(inv,plan)
    original=plan["discard_segments"]
    edits=data.get("edits")
    if edits is None:edits=[{"index":i,"enabled":c["confidence"]!="LOW","start_frame":c["start_frame"],"end_frame_exclusive":c["end_frame_exclusive"]} for i,c in enumerate(original)]
    if not isinstance(edits,list) or len(edits)!=len(original):raise ValueError("Edit list must match original proposal")
    by_scene={r["scene"]:[] for r in inv["scenes"]};rows={r["scene"]:r for r in inv["scenes"]};blocked=[]
    for i,(cut,e) in enumerate(zip(original,edits)):
        _keys(e,"index enabled start_frame end_frame_exclusive")
        if type(e["index"]) is not int or e["index"]!=i or type(e["enabled"]) is not bool:raise ValueError("Edit identity mismatch")
        row=rows[cut["scene"]];a,b=e["start_frame"],e["end_frame_exclusive"]
        if type(a) is not int or type(b) is not int or not 0<=a<b<=row["frames"]:raise ValueError("Invalid edited frame range")
        for protected in groups["protected_dialogue"][row["scene"]]:
            pa=max(0,protected["start_frame"]-5);pb=min(row["frames"],protected["end_frame_exclusive"]+5)
            if e["enabled"] and a<pb and b>pa:blocked.append({"index":i,"scene":row["scene"],"reason":"Overlaps protected dialogue/SFX + 5-frame margin"})
        if e["enabled"]:by_scene[row["scene"]].append((a,b))
    segments=[];removed=[];total=0
    for r in inv["scenes"]:
        cuts=sorted(by_scene[r["scene"]])
        keep=complement(cuts,r["frames"])
        if not keep:raise ValueError("Cannot remove an entire scene")
        for a,b in cuts:removed.append(stamp(r,a,b))
        for a,b in keep:segments.append(stamp(r,a,b));total+=b-a
    if len(segments)>400:raise ValueError("Too many retained segments")
    return {"state":"FRAME_PLAN_READY","analysis_id":inv["analysis_id"],"inventory":inv,"plan":plan,"edits":edits,"segments":segments,"removed":removed,"blocked":blocked,"total_frames":total,"duration_ms":round(total*1000/30),"qa_alerts":plan["qa_alerts"]}

def _audio_filter(a,b,fade_in,fade_out):
    samples=(b-a)*SAMPLES
    s=f"aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=start_sample={a*SAMPLES}:end_sample={b*SAMPLES},asetpts=PTS-STARTPTS"
    n=min(1440,samples//2)
    if n and fade_in:s+=f",afade=t=in:ss=0:ns={n}"
    if n and fade_out:s+=f",afade=t=out:ss={samples-n}:ns={n}"
    return s

def render_segments(root,aspect,validated,dest,preview=False,master=False):
    """Encode clean normalized source frames, then concatenate encoded segments.
    Audio is PCM until final AAC encode; no keyframe-seek cuts.
    """
    if validated["blocked"]:raise ValueError("Resolve protected audio overlaps before rendering")
    from . import muse_post_progress as progress
    inv=validated["inventory"];rows={r["scene"]:r for r in inv["scenes"]}
    w,h=((360,640) if aspect=="9:16" else (640,360)) if preview else post.ASPECTS[aspect]
    with tempfile.TemporaryDirectory(prefix="frame_render_",dir=dest.parent) as td:
        work=Path(td);parts=[];sources={}
        for n,s in enumerate(validated["segments"]):
            r=rows[s["scene"]];a,b=s["start_frame"],s["end_frame_exclusive"]
            if r["source_id"] not in sources:
                p,sha,info=post.verify(root,r["path"],aspect,r["source_id"]);sources[sha]=(p,info)
            p,info=sources[r["source_id"]]
            part=work/f"part_{n:04d}.mkv"
            args=["-i",p]
            if not info["has_audio"]:args+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
            vf=normalization(r["frames"])+f",trim=start_frame={a}:end_frame={b},setpts=PTS-STARTPTS,scale={w}:{h},setsar=1"
            # Fade only actual edited boundaries, not natural full-scene joins.
            af=_audio_filter(a,b,a>0,b<r["frames"])
            progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error",*args,"-map","0:v:0","-map","0:a:0" if info["has_audio"] else "1:a:0","-vf",vf,"-af",af,"-t",f"{(b-a)/30:.9f}","-c:v","libx264","-preset","veryfast","-crf","0","-pix_fmt","yuv420p","-threads","2","-c:a","pcm_s16le","-ar","48000","-ac","2",part],(b-a)/30,f"Mã hóa đoạn {n+1}/{len(validated['segments'])}")
            progress.stage(f"Kiểm tra đoạn {n+1}/{len(validated['segments'])}")
            if legacy._count_frames(part)!=b-a:raise ValueError("Segment frame count mismatch")
            parts.append((part,b-a))
        listing=work/"concat.txt";listing.write_text("".join(f"file '{p.name}'\nduration {n/30:.9f}\n" for p,n in parts),encoding="ascii")
        # Matroska timestamps are millisecond precision. Regenerate CFR video PTS
        # from concatenated decoded frames, preserving count without keyframe trims.
        progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error","-f","concat","-safe","1","-i",listing,"-vf","setpts=N/(30*TB)","-r","30","-fps_mode","cfr","-c:v","libx264","-preset","veryfast","-crf","0" if master else ("24" if preview else "18"),"-pix_fmt","yuv420p","-threads","2","-af",f"aresample=48000,apad,atrim=end_sample={validated['total_frames']*SAMPLES},asetpts=PTS-STARTPTS",*(["-c:a","pcm_s16le"] if master else ["-c:a","aac","-b:a","192k","-movflags","+faststart"]),dest],validated["total_frames"]/30,"Ghép các đoạn giữ lại")
        progress.stage("Xác minh SHA-256, số frame và thời lượng")
        if any(media.file_sha256(p)!=sha for sha,(p,_) in sources.items()):raise ValueError("Source changed during render")
        if legacy._count_frames(dest)!=validated["total_frames"]:raise ValueError("Final frame count mismatch")
        info=media.probe_media(dest)
        from fractions import Fraction
        if (info["width"],info["height"])!=(w,h) or Fraction(info["fps"])!=30 or abs(info["duration_seconds"]-validated["total_frames"]/30)>.08:raise ValueError("Output timing mismatch")
        return info

def output(root,aspect,data,validated,preview=False):
    if validated["blocked"]:raise ValueError("Protected dialogue overlap: disable or adjust proposed cuts")
    if not preview and data.get("review") is not True:raise ValueError("Explicit audiovisual review required")
    if not preview and any(a["severity"] in ("HIGH","CRITICAL") and a["recommended_action"]=="RERENDER_SCENE" for a in validated["qa_alerts"]) and data.get("qa_ack") is not True:raise ValueError("Acknowledge unresolved severe QA alerts")
    folder=root/(("FRAME_PREVIEW_" if preview else "EXPORT_")+uuid.uuid4().hex);folder.mkdir()
    dest=folder/("preview_360p.mp4" if preview else "picture_720p.mp4")
    info=render_segments(root,aspect,validated,dest,preview)
    # Reuse optional track/subtitle behavior without re-trimming video.
    if not preview:
        tracks=data.get("tracks",[])
        if not isinstance(tracks,list) or len(tracks)>12:raise ValueError("Invalid audio tracks")
        if tracks:
            args=["-i",dest];filters=[];labels=["[0:a]"];hashes={}
            for i,t in enumerate(tracks,1):
                p=post.inside(root,t["path"],{".wav",".mp3",".m4a",".aac",".flac"})
                delay,vol=float(t["offset"]),float(t["volume"])
                if not math.isfinite(delay+vol) or not 0<=delay<info["duration_seconds"] or not 0<=vol<=2:raise ValueError("Invalid track offset/volume")
                hashes[p]=media.file_sha256(p);args+=["-i",p];filters.append(f"[{i}:a]aresample=48000,volume={vol},adelay={round(delay*1000)}:all=1[a{i}]");labels.append(f"[a{i}]")
            filters.append("".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95[mix]")
            mix=folder/"mixed_720p.mp4"
            legacy._ff([*args,"-filter_complex",";".join(filters),"-map","0:v","-map","[mix]","-c:v","copy","-c:a","aac","-b:a","192k","-movflags","+faststart",mix])
            if any(media.file_sha256(p)!=h for p,h in hashes.items()):raise ValueError("Audio track changed")
            dest=mix
        if data.get("subtitle"):
            p=post.inside(root,data["subtitle"],{".srt"});sha=media.file_sha256(p)
            dest=Path(media.burn_subtitles(dest,p,data.get("subtitleLanguage","en")))
            if media.file_sha256(p)!=sha:raise ValueError("Subtitle changed")
        if legacy._count_frames(dest)!=validated["total_frames"]:raise ValueError("Post-processing frame count mismatch")
        info=media.probe_media(dest)
        media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(dest),"-map","0:v:0","-map","0:a?","-f","null","-"],capture_output=True,check=True,timeout=3600)
    receipt={**legacy.artifact(root,dest),"resolution":"360p" if preview else "720p","duration":info["duration_seconds"],"frames":validated["total_frames"],"fps":30,"sources":[r["source_id"] for r in validated["inventory"].get("source_scenes",validated["inventory"]["scenes"])],"episode":data["episode"],"upscale":"NONE","status":"PREVIEW_ONLY" if preview else "DRAFT_FINAL_REVIEW_REQUIRED","analysis_id":validated["analysis_id"]}
    (folder/"FRAME_EDIT_PLAN.json").write_text(json.dumps({"plan":validated.get("wire_plan",validated["plan"]),"edits":validated["edits"],"segments":validated["segments"],"preview_mode":data.get("mode") if preview else None,"episode":data["episode"],"video_sha256":receipt["sha256"]},indent=2,ensure_ascii=False),encoding="utf-8")
    if preview:return {"state":"FRAME_PREVIEW_READY","root":str(root),"export":receipt}
    d=post.state(root);d["exports"].append(receipt);post.save(root,d)
    return {"state":"DRAFT_RENDERED","root":str(root),"export":receipt}

def preview_variant(validated,mode,index=None):
    if mode=="after":return validated
    inv=validated["inventory"];rows={r["scene"]:r for r in inv["scenes"]}
    if mode=="before":
        segments=[stamp(r,0,r["frames"]) for r in inv["scenes"]]
    elif mode=="discard":
        if type(index) is not int or not 0<=index<len(validated["edits"]):raise ValueError("Invalid discard selection")
        e=validated["edits"][index];r=rows[validated["plan"]["discard_segments"][index]["scene"]]
        segments=[stamp(r,e["start_frame"],e["end_frame_exclusive"])]
    else:raise ValueError("Invalid preview mode")
    total=sum(s["end_frame_exclusive"]-s["start_frame"] for s in segments)
    return {**validated,"segments":segments,"total_frames":total,"blocked":[]}

def stills(root,aspect,validated,index):
    if type(index) is not int or not 0<=index<len(validated["edits"]):raise ValueError("Invalid cut selection")
    e=validated["edits"][index];cut=validated["plan"]["discard_segments"][index]
    r=next(r for r in validated["inventory"]["scenes"] if r["scene"]==cut["scene"])
    src,sha,_=post.verify(root,r["path"],aspect,r["source_id"])
    folder=root/("FRAME_STILLS_"+uuid.uuid4().hex);folder.mkdir()
    (folder/"PROJECT_ARTIFACT.json").write_text(json.dumps({"episode":validated["inventory"]["episode"],"analysis_id":validated["analysis_id"]}),encoding="utf-8")
    out=[]
    for label,n in (("LAST_KEEP_BEFORE",e["start_frame"]-1),("FIRST_DISCARD",e["start_frame"]),("LAST_DISCARD",e["end_frame_exclusive"]-1),("FIRST_KEEP_AFTER",e["end_frame_exclusive"])):
        if not 0<=n<r["frames"]:continue
        p=folder/(label+".png")
        legacy._ff(["-i",src,"-vf",normalization(r["frames"])+f",select='eq(n,{n})',scale=360:-2","-frames:v","1",p])
        out.append({**legacy.artifact(root,p),"label":label,"frame":n,"global_frame":r["global_start_frame"]+n})
    if media.file_sha256(src)!=sha:raise ValueError("Source changed while extracting frames")
    return {"state":"FRAME_STILLS_READY","stills":out}

def save_qa(root,episode,result):
    path=root/"FRAME_QA.json";d=load_qa(root)
    d[str(episode)]={"analysis_id":result["analysis_id"],"alerts":result["qa_alerts"]}
    tmp=root/("qa-"+uuid.uuid4().hex+".tmp")
    try:
        tmp.write_text(json.dumps(d,indent=2,ensure_ascii=False),encoding="utf-8");os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def load_qa(root):
    if not (root/"FRAME_QA.json").exists():return {}
    return json.loads(post.inside(root,"FRAME_QA.json",{".json"}).read_text(encoding="utf-8"))
