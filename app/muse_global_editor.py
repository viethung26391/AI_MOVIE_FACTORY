"""V2.8 Global Frame Editor. Immutable clean master, Vietnamese review, no AI calls."""
import json, uuid, re, hashlib
from pathlib import Path
from . import muse_frame_editor as frame, muse_smart_cut as legacy, muse_studio_post as post, media

SCHEMA="HUNGPV_SMART_CUT_V3"
def schema():
    i=frame._i(); s=frame._s()
    interval={"start_frame":i,"end_frame_exclusive":i}
    return {"$schema":"https://json-schema.org/draft/2020-12/schema",**frame._obj({
        "schema":{"const":SCHEMA},"analysis_id":s,"master_sha256":s,
        "fps":{"const":30},"total_frames":i,
        "discard_segments":frame._arr(frame._obj({**interval,"reason":s,"confidence":frame._enum(frame.CONFIDENCE)})),
        "protected_dialogue":frame._arr(frame._obj({**interval,"dialogue":s})),
        "qa_alerts":frame._arr(frame._obj({**interval,"severity":frame._enum(frame.SEVERITY),"issue_type":frame._enum(frame.ISSUES),"recommended_action":frame._enum(frame.ACTIONS),"detail":s}))})}

def identity(source,master,nonce):
    return hashlib.sha256(json.dumps({"inventory":source,"master_sha256":master,"nonce":nonce},sort_keys=True,separators=(",",":")).encode()).hexdigest()

def prompt(inv):
    names=inv["filenames"]
    return f"""# HUNGPV CINEMATIC SMART CUT MASTER PRO V2.8
Work only on the three current attachments: {names['video']}, {names['map']}, {names['schema']}. Ignore all previous packages and files. The schema is a contract, NOT the result.
Analysis ID: {inv['analysis_id']}
Clean master SHA-256: {inv['master']['sha256']}
FPS: 30; total frames: {inv['total_frames']}; indices 0 through {inv['total_frames']-1}.
Genre and episode context: {json.dumps(inv['context'],ensure_ascii=False)}
Analyze the entire already assembled film, not isolated shots. Story, emotion and intelligibility outrank shortening. Never force a target duration. Use these five passes and forty rules:
1. Narrative: (1) continuity (2) strong opening hook (3) preserve essential information (4) escalation (5) satisfying emotional payoff.
2. Pacing: (6) adapt to genre (7) remove meaningless dead air (8) trim genuine trailing freezes (9) remove redundant motion (10) preserve natural reaction timing. Keep intentional stillness, comic beats, suspense, anticipation and dramatic pauses.
3. Motion: (11) cut on action where appropriate (12) match action phases (13) preserve screen direction and speed (14) realistic body mechanics (15) preserve preparation and follow-through. Never remove action merely because it is slow.
4. Cinematic continuity: (16) eye trace (17) eyeline (18) spatial orientation (19) camera composition (20) consistent light and color. Compare adjacent retained images, poses, object positions and movement before and after each proposed splice.
5. Audio: (21) protect all essential spoken lines (22) minimum five frames of padding on both sides, prefer 7-15 or more when natural (23) preserve lip-sync and breathing (24) preserve ambience (25) preserve meaningful music/SFX and decay. Listen to actual audio; script is context only. Report actual speech/SFX spans in protected_dialogue, not already expanded spans; tool adds 5F globally. Avoid interrupted syllables, chimes or abrupt ambience. If uncertain preserve.
6. AI QA: (26) visual artifacts (27) identity drift (28) style drift (29) props/environment (30) trim vs rerender. Trim only if story and splice remain intact. When an error affects essential action, preserve the draft footage and flag RERENDER_SCENE. Never regenerate, rewrite prompts or alter speed.
7. Frame decisions: (31) read the large burned-in GLOBAL FRAME on the actual moving image (32) integer half-open [start_frame,end_frame_exclusive) only (33) avoid accidental flash cuts, prefer retained segments at least 9F, shorter only if intentional and reviewed (34) exact partition computed by tool from discard intervals (35) global cuts may cross original scene boundaries if story, sound and motion remain intact.
8. Final review: (36) inspect up to 15 neighboring retained frames before each proposed cut (37) inspect up to 15 after (38) avoid distracting jumps/teleportation (39) review the full proposed sequence, including rhythm and ending (40) keep if uncertain.
The main picture is the actual film; the HUD is an overlay. Ignore HUD and waveform as footage. Timecode is a navigation aid, not an editing coordinate. Never assume every video frame is observable. Do not estimate from the player progress bar, round to 15-frame steps, or invent exact precision. If boundary evidence is insufficient, retain footage or assign LOW confidence for manual review. Identify exactly the first discarded frame and the first retained frame after it. Check the last retained frame before the cut and the first retained frame after. No overlap or out-of-range intervals. Return only discard proposals, in increasing global frame order; tool derives all keep segments and frame totals. No reordering, speed changes, generated footage or automatic transitions. Do not remove an entire essential scene. Do not invent speech or QA evidence. Use the allowed enum values from the supplied schema, including HIGH/MEDIUM/LOW confidence. Use natural VIETNAMESE for every reason and QA detail; preserve actual spoken dialogue verbatim, label sound effects in Vietnamese. Do not translate JSON keys, schema, IDs or enum values. Return a valid downloadable UTF-8 JSON file named {names['result']}, matching the attached schema exactly. Copy analysis_id and master_sha256 exactly. No schema definition, Markdown, example, or extra keys. If no safe cut, return an empty discard_segments array.
"""

def export(root,aspect,data):
    from . import muse_post_progress as progress
    progress.stage("Kiểm tra nguồn phim")
    source=legacy.request_inventory(root,aspect,{**data,"target_ms":0})
    n=source["total_frames"]; nonce=uuid.uuid4().hex
    folder=root/("GEMINI_ANALYSIS_"+nonce);folder.mkdir()
    master=folder/"CLEAN_MASTER_720P.mkv"
    frame.render_segments(root,aspect,{"inventory":source,"segments":[frame.stamp(r,0,r["frames"]) for r in source["scenes"]],"blocked":[],"total_frames":n},master,master=True)
    m=legacy.artifact(root,master)
    aid=identity(source,m["sha256"],nonce)
    prefix=f"EP{source['episode']:03d}_{aid[:16]}"
    names={k:prefix+v for k,v in {"video":"_ANALYSIS.mp4","map":"_SCENE_MAP.json","schema":"_SMART_CUT_SCHEMA.json","prompt":"_PROMPT.txt","result":"_SMART_CUT_RESULT.json"}.items()}
    w,h=(360,640) if aspect=="9:16" else (640,360)
    main=folder/"hud_tmp.mp4"; dest=folder/names["video"]
    row={"scene":0,"frames":n,"global_start_frame":0}
    # Same actual master feeds the moving picture and every cut. No thumbnail grid.
    vf=frame.hud_filter(row,w,h,frame.font()).replace("SCENE S000  30 FPS","CLEAN MASTER  30 FPS")
    progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error","-i",master,"-vf",vf,"-af",f"aresample=48000,apad,atrim=end_sample={n*1600}","-frames:v",str(n),"-c:v","libx264","-threads","2","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-c:a","aac","-b:a","128k",main],n/30,"Tạo video phân tích · số frame")
    wave=folder/"wave.raw"
    try:
        ww,wh=frame.waveform_raw(main,wave,n)
        full=h+frame.HUD
        graph=f"[0:v]pad={w}:{full+frame.WAVE}:0:0:color=0x101820[base];[1:v]scale={w}:{frame.WAVE}:flags=neighbor,setsar=1[wave];[base][wave]overlay=0:{full}:shortest=1[out]"
        progress.ffmpeg([media._tool("ffmpeg"),"-nostdin","-v","error","-i",main,"-f","rawvideo","-pixel_format","rgb24","-video_size",f"{ww}x{wh}","-framerate","30","-i",wave,"-filter_complex_threads","1","-filter_complex",graph,"-map","[out]","-map","0:a:0","-frames:v",str(n),"-c:v","libx264","-threads","2","-preset","veryfast","-crf","19","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",dest],n/30,"Ghép sóng âm vào video phân tích")
    finally:
        wave.unlink(missing_ok=True);main.unlink(missing_ok=True)
    progress.stage("Xác minh gói Gemini và xuất prompt")
    if legacy._count_frames(dest)!=n or not media.probe_media(dest)["has_audio"] or media.file_sha256(master)!=m["sha256"]:raise ValueError("Video phân tích không khớp phim gốc")
    project=data.get("project",{})
    context={k:project[k] for k in ("title","name","genre","style","filmGenre","language") if isinstance(project.get(k),(str,int,list))}
    inv={"schema":SCHEMA,"output_schema":SCHEMA,"analysis_id":aid,"nonce":nonce,"episode":source["episode"],"fps":30,"aspect":aspect,"total_frames":n,"total_ms":source["total_ms"],"master":m,"source_inventory":source,"scenes":source["scenes"],"context":context,"filenames":names,"proxy":legacy.artifact(root,dest),"thumbnails":[]}
    for p,value in [(folder/names["map"],inv),(folder/names["schema"],schema())]:
        p.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8")
    prompt_text=prompt(inv); pp=folder/names["prompt"];pp.write_text(prompt_text,encoding="utf-8")
    (folder/"GLOBAL_ANALYSIS.json").write_text(json.dumps(inv,ensure_ascii=False,indent=2),encoding="utf-8")
    return {"state":"GEMINI_PROXY_READY","analysis":inv,"schema_document":schema(),"prompt_text":prompt_text,"prompt":legacy.artifact(root,pp),"root":str(root)}

def resolve(root,aspect,data,aid):
    if not isinstance(aid,str) or not re.fullmatch("[0-9a-f]{64}",aid):raise ValueError("Mã phân tích không hợp lệ")
    source=legacy.request_inventory(root,aspect,{**data,"target_ms":0})
    for folder in root.glob("GEMINI_ANALYSIS_*"):
        try:
            if not (folder/"GLOBAL_ANALYSIS.json").is_file():continue
            p=post.inside(root,folder.name+"/GLOBAL_ANALYSIS.json",{".json"})
            if p.stat().st_size>4*1024*1024:continue
            x=json.loads(p.read_text(encoding="utf-8"))
            if x.get("analysis_id")!=aid:continue
            if x["source_inventory"]!=source or folder.name!="GEMINI_ANALYSIS_"+x["nonce"] or identity(source,x["master"]["sha256"],x["nonce"])!=aid:raise ValueError("Nguồn phim đã thay đổi. Xuất gói mới.")
            master,sha,info=post.verify(root,x["master"]["path"],aspect,x["master"]["sha256"])
            if master.parent!=folder or legacy._count_frames(master)!=source["total_frames"] or not info["has_audio"]:raise ValueError("Phim gốc không hợp lệ")
            return x
        except (OSError,KeyError,TypeError,json.JSONDecodeError):continue
    raise ValueError("Không tìm thấy gói phân tích V3 tương ứng. Hãy gửi đúng gói hiện tại.")

def parse(x,p,edits=None):
    if isinstance(p,dict) and "$schema" in p:raise ValueError("Đây là file Schema, không phải kết quả phân tích Gemini.")
    frame._keys(p,"schema analysis_id master_sha256 fps total_frames discard_segments protected_dialogue qa_alerts")
    n=x["total_frames"]; sha=x["master"]["sha256"]
    if p["schema"]!=SCHEMA or p["analysis_id"]!=x["analysis_id"] or p["master_sha256"]!=sha:raise ValueError("Sai mã phân tích hoặc SHA-256 phim gốc")
    if type(p["fps"]) is not int or p["fps"]!=30 or type(p["total_frames"]) is not int or p["total_frames"]!=n:raise ValueError("Sai FPS hoặc tổng số frame nguồn")
    row={"scene":0,"source_id":sha,"frames":n,"global_start_frame":0,"path":x["master"]["path"],"has_audio":True,"duration_ms":round(n*1000/30)}
    normalized={}
    for key,extra in (("discard_segments"," reason confidence"),("protected_dialogue"," dialogue"),("qa_alerts"," severity issue_type recommended_action detail")):
        items=p[key]
        if not isinstance(items,list) or len(items)>800:raise ValueError("Danh sách khoảng frame không hợp lệ")
        normalized[key]=[]
        for it in items:
            frame._keys(it,"start_frame end_frame_exclusive"+extra)
            a,b=it["start_frame"],it["end_frame_exclusive"]
            if type(a) is not int or type(b) is not int or not 0<=a<b<=n:raise ValueError("Khoảng Global Frame không hợp lệ")
            for field in ("reason","dialogue","detail"):
                if field in it:frame._text(it[field])
            if key=="discard_segments" and it["confidence"] not in frame.CONFIDENCE:raise ValueError("Độ tin cậy không hợp lệ")
            if key=="qa_alerts" and (it["severity"] not in frame.SEVERITY or it["issue_type"] not in frame.ISSUES or it["recommended_action"] not in frame.ACTIONS):raise ValueError("Mã QA không hợp lệ")
            normalized[key].append({**it,**frame.stamp(row,a,b)})
    original=normalized["discard_segments"]
    # Check raw proposal too, even when disabled.
    raw_keep=frame.complement([(c["start_frame"],c["end_frame_exclusive"]) for c in original],n)
    if not raw_keep:raise ValueError("Không được cắt toàn bộ phim")
    if edits is None:edits=[{"index":i,"enabled":c["confidence"]!="LOW","start_frame":c["start_frame"],"end_frame_exclusive":c["end_frame_exclusive"]} for i,c in enumerate(original)]
    if not isinstance(edits,list) or len(edits)!=len(original):raise ValueError("Danh sách chỉnh sửa không khớp")
    cuts=[];blocked=[]
    for i,e in enumerate(edits):
        frame._keys(e,"index enabled start_frame end_frame_exclusive")
        a,b=e["start_frame"],e["end_frame_exclusive"]
        if type(e["index"]) is not int or e["index"]!=i or type(e["enabled"]) is not bool or type(a) is not int or type(b) is not int or not 0<=a<b<=n:raise ValueError("Điểm cắt chỉnh sửa không hợp lệ")
        if not e["enabled"]:continue
        cuts.append((a,b))
        for q in normalized["protected_dialogue"]:
            if a<min(n,q["end_frame_exclusive"]+5) and b>max(0,q["start_frame"]-5):
                blocked.append({"index":i,"scene":0,"reason":"Chồng lấn thoại/SFX và đệm 5 frame"})
    keep=frame.complement(sorted(cuts),n)
    if not keep:raise ValueError("Không được cắt toàn bộ phim")
    if len(keep)>400:raise ValueError("Quá nhiều đoạn giữ")
    segments=[frame.stamp(row,a,b) for a,b in keep]
    total=sum(b-a for a,b in keep)
    warnings=[f"Đoạn giữ F{a}–F{b} chỉ {b-a} frame; kiểm tra chớp hình." for a,b in keep if b-a<9]
    # QA attached to original shots for the shot review screen; global proposal stays intact.
    qa=[]
    for q in normalized["qa_alerts"]:
        for r in x["scenes"]:
            offset=r["global_start_frame"]
            a=max(q["start_frame"],offset); b=min(q["end_frame_exclusive"],offset+r["frames"])
            if a<b:qa.append({**q,**frame.stamp(r,a-offset,b-offset)})
    inv={"schema":SCHEMA,"analysis_id":x["analysis_id"],"episode":x["episode"],"aspect":x["aspect"],"total_frames":n,"total_ms":x["total_ms"],"scenes":[row],"source_scenes":x["scenes"],"master":x["master"]}
    ui_plan={"schema":SCHEMA,"analysis_id":x["analysis_id"],"source_info":{"fps":30,"total_frames":n,"optimized_frames":sum(b-a for a,b in raw_keep)},"keep_segments":[frame.stamp(row,a,b) for a,b in raw_keep],**normalized,"qa_alerts":qa}
    return {"state":"FRAME_PLAN_READY","analysis_id":x["analysis_id"],"inventory":inv,"wire_plan":p,"plan":ui_plan,"edits":edits,"segments":segments,"removed":[frame.stamp(row,a,b) for a,b in sorted(cuts)],"blocked":blocked,"warnings":warnings,"total_frames":total,"duration_ms":round(total*1000/30),"qa_alerts":qa}

def validate(root,aspect,data):
    p=data.get("plan")
    if not isinstance(p,dict):raise ValueError("JSON không hợp lệ")
    if "$schema" in p:raise ValueError("Đây là file Schema; hãy nhập file kết quả Gemini.")
    if p.get("schema")!=SCHEMA:raise ValueError("Gói cũ V1/V2. Hãy tạo gói phim tổng V3 và gửi Gemini lại.")
    x=resolve(root,aspect,data,p.get("analysis_id"))
    return parse(x,p,data.get("edits"))

def check_preview(root,data,v):
    if v["warnings"] and data.get("short_ack") is not True:raise ValueError("Xác nhận các đoạn giữ dưới 9 frame trước khi xuất")
    path=data.get("preview_path")
    if not isinstance(path,str):raise ValueError("Hãy xem thử bản sau cắt trước khi xuất phim")
    p=post.inside(root,path,{".mp4"})
    if not p.parent.name.startswith("FRAME_PREVIEW_") or p.name!="preview_360p.mp4":raise ValueError("Bản xem thử không hợp lệ")
    receipt=post.inside(root,p.parent.name+"/FRAME_EDIT_PLAN.json",{".json"})
    x=json.loads(receipt.read_text(encoding="utf-8"))
    if x.get("preview_mode")!="after" or x.get("plan")!=v["wire_plan"] or x.get("edits")!=v["edits"] or x.get("segments")!=v["segments"] or x.get("video_sha256")!=media.file_sha256(p):raise ValueError("Điểm cắt đã thay đổi. Tạo lại bản xem thử sau cắt.")
