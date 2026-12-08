"""360p timecoded analysis proxy and half-second editorial decision contract.
No AI API, no modification of original video. Source-local intervals are authoritative.
"""
import json, math, os, uuid, hashlib
from pathlib import Path
from . import media, muse_studio_post as post

SCHEMA="HUNGPV_SMART_CUT_V1"
FPS=30
GRID=500
PROMPT="""You are a professional film editor and continuity supervisor. Analyze the attached complete rough-cut analysis video with its original audio, the embedded thumbnail rail sampled every 0.5 seconds, and GEMINI_ANALYSIS_REQUEST.json. Separate contact sheets are optional supplementary evidence.

Your job is to remove unnecessary dead time, frozen or stiff poses, awkward waiting, redundant motion, weak reactions, repeated beats, unnatural AI movement and empty frames. Improve pacing, engagement and continuity without losing the story. Preserve every intelligible spoken line, meaningful action, intentional dramatic pause, sound cue and character identity. Never cut during a spoken word or essential action. Check the actual audio, not just the still thumbnails. The scene map includes the scripted dialogue as context; actual spoken audio takes priority. Do not remove lines simply because the generated performance differs from the script. If evidence is uncertain, keep the footage. Do not mistake intentional stillness for a defect.

The main moving picture is 360p; the analysis canvas is taller because it contains two embedded still thumbnails below the main video. For each global second N, the left thumbnail is the actual sampled frame at N.000 seconds and the right thumbnail is the actual sampled frame at N.500 seconds, when that sample exists. Both remain visible for that second and have their own GLOBAL time and zero-based 30fps frame number. The final missing half-second sample is blank, not footage. The still thumbnails intentionally do not move: never classify the rail as frozen footage. Assess motion ONLY in the main moving picture, using the rail to locate half-second boundaries. Read the thumbnail's own timestamp, not the main picture clock, when identifying a sample. The rail can show the next half-second within the same second; it is not the current frame. The proxy is for analysis only. The tool will edit the original 720p media. Burned-in GLOBAL frame numbers and time are navigation aids; the JSON scene map defines the exact source-local milliseconds. Each scene has a source_id, global_start_ms, global_end_ms and duration_ms. Use integer source-local start_ms and end_ms in multiples of 500; only the exact last endpoint duration_ms may be off-grid. Intervals are half-open [start_ms,end_ms). Keep at least one interval per scene, in original order, with no overlaps. Multiple intervals in one scene are allowed to remove an internal dead section. Do not cross scene boundaries, reorder, invent footage, change speed, add transitions or cut to satisfy a target at the expense of content. A target duration is a preference, not a requirement. If no safe cut is needed, keep the full scene. Verify every cut by watching the actual video and listening to adjacent audio. Timestamp accuracy is limited by the observed material; report uncertainty in notes, never fabricate frame observations.

Return only one valid JSON object, no Markdown, with exactly these top-level keys:
{"schema":"HUNGPV_SMART_CUT_V1","analysis_id":"COPY_FROM_REQUEST","scenes":[{"scene":1,"source_id":"COPY_FROM_REQUEST","keep":[{"start_ms":0,"end_ms":2500},{"start_ms":3500,"end_ms":10000}],"notes":"Brief evidence and reason, including any uncertainty."}]}
The example timings and IDs above are illustrative only. Include every scene exactly once, copy its actual scene number and source_id from the request, and use its real duration. Do not output a cut list in global time. JSON only.
"""

def request_inventory(root,aspect,data):
    from . import muse_auto_production as auto
    ids=data.get("ids");episode=data.get("episode")
    if type(episode) is not int or episode<1 or not isinstance(ids,list) or not 1<=len(ids)<=200 or any(not isinstance(k,str) for k in ids) or len(set(ids))!=len(ids):raise ValueError("Invalid scene inventory")
    registry=post.state(root)["sources"];latest=auto.latest_sources(root);rows=[];offset=0
    script={s["sceneNumber"]:s for e in data.get("project",{}).get("episodes",[]) if e["episodeNumber"]==episode for s in e["scenes"]}
    if data.get("whole_episode") is True:
        from . import muse_episode_planner as planner
        unit=planner.episode_unit(data["project"],episode,aspect)
        script={unit["sceneNumber"]:{**unit,"dialogue":unit["script_dialogue"]}}
    for k in ids:
        row=registry.get(k)
        if not row or not row.get("approved") or not row.get("shot") or row["shot"]["episode"]!=episode or not auto.current(root,row,latest):raise ValueError("Use current approved episode sources")
        if latest.get((episode,row["shot"]["scene"]),{}).get("id")!=k:raise ValueError("Source version changed")
        p,h,info=post.verify(root,row["path"],aspect,k)
        # Normalize proxy to complete 30fps frames; never use a time beyond original source.
        frames=math.floor(info["duration_seconds"]*FPS+1e-6)
        if frames<15:raise ValueError("Source shorter than 0.5 seconds")
        duration=round(frames*1000/FPS)
        rows.append({"scene":row["shot"]["scene"],"source_id":h,"path":row["path"],"duration_ms":duration,"frames":frames,"global_start_frame":offset,"global_start_ms":round(offset*1000/FPS),"global_end_ms":round((offset+frames)*1000/FPS),"has_audio":info["has_audio"]})
        scene=script.get(row["shot"]["scene"],{})
        rows[-1]["title"]=str(scene.get("title",""))[:300]
        rows[-1]["script_dialogue"]=str(scene.get("dialogue",""))[:10000]
        offset+=frames
    if [r["scene"] for r in rows]!=sorted(set(r["scene"] for r in rows)):raise ValueError("Sources must follow scene order")
    target=data.get("target_ms",0)
    if type(target) is not int or target<0:raise ValueError("Invalid target")
    total=round(offset*1000/FPS)
    if target>total:raise ValueError("Target exceeds footage")
    body={"schema":SCHEMA,"episode":episode,"aspect":aspect,"fps":FPS,"grid_ms":GRID,"target_ms":target or None,"total_ms":total,"total_frames":offset,"scenes":rows}
    body["analysis_id"]=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return body

def _ff(args):
    p=media.quiet_run([media._tool("ffmpeg"),"-nostdin","-v","error",*map(str,args)],capture_output=True,timeout=3600)
    if p.returncode:raise ValueError("FFmpeg analysis export failed: "+p.stderr.decode("utf-8","replace")[-500:])

def _count_frames(path):
    p=media.quiet_run([media._tool("ffprobe"),"-v","error","-select_streams","v:0","-count_frames","-show_entries","stream=nb_read_frames","-of","json",str(path)],capture_output=True,check=True,timeout=3600)
    return int(json.loads(p.stdout)["streams"][0]["nb_read_frames"])

def _font():
    candidates=[Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"arial.ttf",Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    for p in candidates:
        if p.is_file():return str(p).replace("\\","/").replace(":","\\:")
    raise ValueError("Arial or DejaVu font required for timecode")

def _filters(row,w,h,font):
    # n is the zero-based 30fps proxy frame. Text includes local and global clocks.
    common=f"fontfile='{font}':fontsize=14:fontcolor=white:box=1:boxcolor=black@0.85:boxborderw=4:x=7"
    start=row["global_start_frame"]
    global_time=r"%{pts\:hms\:"+f"{start/FPS:.9f}"+"}"
    local_time=r"%{pts\:hms}"
    global_frame=r"%{eif\:n+"+str(start)+r"\:d}"
    local_frame=r"%{eif\:n\:d}"
    return (f"fps={FPS},scale={w}:{h},setsar=1,tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={row['frames']},setpts=PTS-STARTPTS,"
        f"drawtext={common}:y=7:text='S{row['scene']:03d} LOCAL {local_time} F {local_frame}',"
        f"drawtext={common}:y=29:text='GLOBAL {global_time} F {global_frame}'")

def rail_filter(w,h,font):
    """Two genuine 0.5s samples per second, held as a pair under the moving picture."""
    tw,th=w//2,h//2
    label=f"fontfile='{font}':fontsize=14:fontcolor=white:x=6"
    return (f"[0:v]split=2[main][sample];[main]pad={w}:{h+th+40}:0:0:color=0x101820[base];"
        f"[sample]select='not(mod(n,15))',setpts=N/(2*TB),scale={tw}:{th},pad={tw}:{th+40}:0:0:color=0x101820,"
        f"drawtext={label}:y={th+3}:text='T %{{pts\:hms}}',drawtext={label}:y={th+21}:text='FRAME %{{eif\:n*15\:d}}',"
        f"tile=2x1,setpts=N/TB[rail];[base][rail]overlay=0:{h}:eof_action=repeat:shortest=0:repeatlast=1[out]")

def embedded_proxy(source,dest,w,h,font,frames):
    _ff(["-i",source,"-filter_complex_threads","1","-filter_complex",rail_filter(w,h,font),"-map","[out]","-map","0:a:0","-frames:v",str(frames),"-c:v","libx264","-threads","2","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",dest])
    info=media.probe_media(dest)
    if (info["width"],info["height"])!=(w,h+h//2+40) or _count_frames(dest)!=frames or not info["has_audio"] or abs(info["duration_seconds"]-frames/FPS)>.12:
        raise ValueError("Embedded thumbnail proxy timing, size or audio mismatch")
    return info

def artifact(root,p):
    return {"path":p.relative_to(root).as_posix(),"sha256":media.file_sha256(p)}

def export(root,aspect,data):
    inv=request_inventory(root,aspect,data)
    v2=data.get("frame_v2") is True
    if v2:from . import muse_frame_editor as frame
    folder=root/("GEMINI_ANALYSIS_"+uuid.uuid4().hex);folder.mkdir()
    w,h=(360,640) if aspect=="9:16" else (640,360)
    font=frame.font() if v2 else _font();segments=[]
    for i,r in enumerate(inv["scenes"]):
        src=post.inside(root,r["path"],{".mp4",".mov",".mkv"})
        dest=folder/f"part_{i:04d}.mkv"
        args=["-i",src]
        if not r["has_audio"]:args+=["-f","lavfi","-i","anullsrc=r=48000:cl=stereo"]
        args+=["-map","0:v:0","-map","0:a:0" if r["has_audio"] else "1:a:0","-vf",frame.hud_filter(r,w,h,font) if v2 else _filters(r,w,h,font),"-af","aresample=48000,apad","-t",f"{r['frames']/FPS:.9f}","-c:v","libx264","-threads","2","-preset","veryfast","-crf","23","-pix_fmt","yuv420p","-c:a","pcm_s16le","-ar","48000","-ac","2",dest]
        _ff(args)
        if _count_frames(dest)!=r["frames"]:raise ValueError("Scene proxy frame count mismatch")
        segments.append(dest)
        if media.file_sha256(src)!=r["source_id"]:raise ValueError("Source changed during analysis")
    listing=folder/"concat.txt"
    listing.write_text("".join(f"file '{p.name}'\nduration {r['frames']/FPS:.9f}\n" for p,r in zip(segments,inv["scenes"])),encoding="ascii")
    proxy=folder/"analysis_main_tmp.mp4"
    _ff(["-f","concat","-safe","1","-i",listing,"-vf",f"fps={FPS}","-c:v","libx264","-threads","2","-preset","veryfast","-crf","24","-c:a","aac","-b:a","96k","-movflags","+faststart",proxy])
    info=media.probe_media(proxy)
    if _count_frames(proxy)!=inv["total_frames"] or (info["width"],info["height"])!=(w,h+frame.HUD if v2 else h) or abs(info["duration_seconds"]-inv["total_ms"]/1000)>.12:raise ValueError("Proxy timing or size mismatch")
    # 2 samples/sec for contact sheets; frame counter is already embedded in every thumbnail.
    tw,th=(270,480) if aspect=="9:16" else (480,270)
    if v2:th=2*round(tw*(h+frame.HUD)/w/2)
    _ff(["-i",proxy,"-vf",f"select='not(mod(n,15))',scale={tw}:{th},tile=4x3:padding=4:margin=4","-fps_mode","vfr","-q:v","3",folder/"THUMB_%03d.jpg"])
    thumbs=sorted(folder.glob("THUMB_*.jpg"))
    samples=math.ceil(inv["total_frames"]/15)
    if len(thumbs)!=math.ceil(samples/12):raise ValueError("Contact sheet coverage mismatch")
    combined=folder/"ANALYSIS_360P_THUMBNAILS.mp4"
    if v2:frame.embed(proxy,combined,w,h,font,inv["total_frames"])
    else:embedded_proxy(proxy,combined,w,h,font,inv["total_frames"])
    canvas_h=media.probe_media(combined)["height"]
    inv["proxy"]={**artifact(root,combined),"main_width":w,"main_height":h,"canvas_width":w,"canvas_height":canvas_h,"thumbnail_layout":"two_samples_per_global_second","sample_interval_ms":500,"frame_index_base":0}
    inv["thumbnails"]=[{**artifact(root,p),"first_sample_ms":i*6000,"sample_count":min(12,samples-i*12)} for i,p in enumerate(thumbs)]
    if v2:
        inv["output_schema"]=frame.SCHEMA
        inv["frame_contract"]={"fps":30,"index_base":0,"end_exclusive":True,"waveform":"actual PCM, centered 60-frame window","thumbnail_step_frames":15}
        schema_file=folder/"SMART_CUT_SCHEMA.json";schema_file.write_text(json.dumps(frame.schema(),indent=2),encoding="utf-8")
        (folder/"SCENE_MAP.json").write_text(json.dumps(inv,indent=2,ensure_ascii=False),encoding="utf-8")
    request=folder/"GEMINI_ANALYSIS_REQUEST.json";request.write_text(json.dumps(inv,indent=2,ensure_ascii=False),encoding="utf-8")
    prompt_text=frame.prompt(inv) if v2 else PROMPT.replace('"analysis_id":"COPY_FROM_REQUEST"','"analysis_id":"'+inv["analysis_id"]+'"')
    prompt=folder/"GEMINI_PROMPT.txt";prompt.write_text(prompt_text,encoding="utf-8")
    for p in segments:p.unlink()
    listing.unlink()
    proxy.unlink()
    return {"state":"GEMINI_PROXY_READY","analysis":inv,"request":artifact(root,request),"prompt":artifact(root,prompt),"prompt_text":prompt_text,"schema_document":frame.schema() if v2 else None,"root":str(root)}

def resolve_inventory(root,aspect,data,analysis_id):
    """Use the exact saved analysis contract, not an editable target preference."""
    inv=request_inventory(root,aspect,{**data,"target_ms":0})
    if inv["analysis_id"]==analysis_id:return inv
    # A previously exported request is trusted only after recomputing its
    # identity from current, approved, hash-verified source media.
    candidates=[]
    for folder in root.glob("GEMINI_ANALYSIS_*"):
        if not folder.is_dir() or folder.is_symlink() or folder.resolve()!=folder or getattr(folder.lstat(),"st_file_attributes",0)&1024:continue
        try:
            path=post.inside(root,folder.name+"/GEMINI_ANALYSIS_REQUEST.json",{".json"})
            if path.stat().st_size>4*1024*1024:continue
            saved=json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(saved,dict) or saved.get("schema")!=SCHEMA or saved.get("episode")!=data["episode"] or saved.get("aspect")!=aspect:continue
            target=saved.get("target_ms") or 0
            if type(target) is not int or target<0 or target>inv["total_ms"]:continue
            candidate={**inv,"target_ms":target or None}
            candidate.pop("analysis_id",None)
            candidate["analysis_id"]=hashlib.sha256(json.dumps(candidate,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            if any(saved.get(k)!=v for k,v in candidate.items()):continue
            candidates.append(candidate["analysis_id"])
            if candidate["analysis_id"]==analysis_id:return candidate
        except (OSError,ValueError,KeyError,TypeError):continue
    # Preserve compatibility with requests generated using the current target.
    target=data.get("target_ms",0)
    if target:
        current=request_inventory(root,aspect,data)
        if current["analysis_id"]==analysis_id:return current
    expected=", ".join(dict.fromkeys(candidates)) if candidates else inv["analysis_id"]
    raise ValueError("Analysis ID mismatch. Gemini returned: "+str(analysis_id)[:80]+". Matching source package ID(s): "+expected[:600]+". Copy exact ID from original request; no need to re-export if sources match.")

def validate(root,aspect,data):
    plan=data.get("plan")
    if not isinstance(plan,dict):raise ValueError("Gemini must return one JSON object")
    if set(plan)!={"schema","analysis_id","scenes"}:raise ValueError("JSON fields must be exactly schema, analysis_id, scenes")
    if plan["schema"]!=SCHEMA:raise ValueError("Invalid Smart Cut schema; expected "+SCHEMA)
    if not isinstance(plan["analysis_id"],str):raise ValueError("analysis_id must be copied from request")
    inv=resolve_inventory(root,aspect,data,plan["analysis_id"])
    rows=plan["scenes"]
    if not isinstance(rows,list) or len(rows)!=len(inv["scenes"]):raise ValueError("Every scene required")
    clips=[];notes=[]
    for s,r in zip(rows,inv["scenes"]):
        if not isinstance(s,dict) or set(s)!={"scene","source_id","keep","notes"} or type(s["scene"]) is not int or s["scene"]!=r["scene"] or s["source_id"]!=r["source_id"]:raise ValueError("Scene order or source mismatch")
        intervals=s["keep"];duration=r["duration_ms"];last=0
        if not isinstance(intervals,list) or not intervals or len(intervals)>100 or not isinstance(s["notes"],str) or len(s["notes"])>2000:raise ValueError("Invalid keep intervals or notes")
        for k in intervals:
            if not isinstance(k,dict) or set(k)!={"start_ms","end_ms"}:raise ValueError("Invalid interval")
            a,b=k["start_ms"],k["end_ms"]
            if type(a) is not int or type(b) is not int or not last<=a<b<=duration or a%GRID or (b%GRID and b!=duration) or b-a<min(GRID,duration-a):raise ValueError("Cuts must be ordered, in bounds and on 0.5s grid")
            clips.append({"id":r["source_id"],"in":a/1000,"out":b/1000});last=b
        notes.append({"scene":s["scene"],"notes":s["notes"]})
    if len(clips)>400:raise ValueError("Too many segments")
    return {"state":"GEMINI_SMART_VALIDATED","clips":clips,"notes":notes,"duration_ms":round(sum((v["out"]-v["in"])*1000 for v in clips))}
