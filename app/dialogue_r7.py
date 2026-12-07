"""R7 dialogue contract, locked lines, local audio evidence and non-destructive repair.
No generative model is called here. ASR is optional and never auto-approves art.
"""
from __future__ import annotations
import json, math, re, unicodedata, uuid, difflib, os, subprocess, shutil, tempfile
from pathlib import Path
from .contracts import ContractError, make_zip, load_zip, get_json, utcnow, sha256, dump_json
from .media import file_sha256, probe_media, quiet_run

MODES={'rich':(70,80),'auto':(0,100),'normal':(40,60),'narration':(80,90),'silent':(0,0)}
LANGS={'vi-VN':(1.5,5.0),'en-US':(1.0,3.5)}
COVERAGE_ENGINE='TEXT_BUDGET_V1'
REFERENCE_RATE={'vi-VN':3.0,'en-US':2.0}
def require(ok,msg):
    if not ok: raise ContractError(msg)

def install(store):
    store.db.executescript('''CREATE TABLE IF NOT EXISTS r7_voice(project_id TEXT NOT NULL,character_id TEXT NOT NULL,profile TEXT NOT NULL,PRIMARY KEY(project_id,character_id));
    CREATE TABLE IF NOT EXISTS r7_policy(project_id TEXT PRIMARY KEY,mode TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS r7_coverage_policy(project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,min_percent INTEGER NOT NULL,max_percent INTEGER NOT NULL,allow_exception INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS r7_audio(project_id TEXT NOT NULL,shot_id TEXT NOT NULL,media_hash TEXT NOT NULL,prompt_hash TEXT NOT NULL,report TEXT NOT NULL,created_at TEXT NOT NULL,PRIMARY KEY(project_id,shot_id,media_hash,prompt_hash));
    CREATE TABLE IF NOT EXISTS r7_repairs(request_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,shot_id TEXT NOT NULL,revision INTEGER NOT NULL,old_prompt TEXT NOT NULL,old_media TEXT NOT NULL,old_hash TEXT NOT NULL,new_prompt TEXT NOT NULL,created_at TEXT NOT NULL);''')

def policy(store,pid):
    p=store.project(pid); row=store.one('SELECT mode FROM r7_policy WHERE project_id=?',(pid,))
    mode='silent' if p['language']=='none' else (row['mode'] if row else 'rich')
    custom=store.one('SELECT * FROM r7_coverage_policy WHERE project_id=?',(pid,))
    low,high=MODES[mode]
    allow=False
    if custom and mode not in ('silent','auto'):
        low,high=custom['min_percent'],custom['max_percent'];allow=bool(custom['allow_exception'])
    return {'mode':mode,'target_percent':[low,high],'language':p['language'],'subtitles':p['subtitles'],'quality_priority':True,'exact_dialogue':True,'speech_engine':'MUSE_NATIVE_VIDEO','tts_verified':False,'coverage_engine':COVERAGE_ENGINE,'allow_coverage_exception':allow}

def set_policy(store,pid,mode,minimum=None,maximum=None,allow_exception=False):
    p=store.project(pid)
    require(mode in MODES and p,'Chế độ thoại không hợp lệ')
    if p['language']=='none':mode='silent'
    if minimum is None and maximum is None:minimum,maximum=MODES[mode]
    require(type(minimum) is int and type(maximum) is int and 0<=minimum<=maximum<=100,'Tỷ lệ thoại phải từ 0 đến 100, min không lớn hơn max')
    require(type(allow_exception) is bool,'Cờ ngoại lệ không hợp lệ')
    if mode in ('silent','auto'):minimum,maximum=MODES[mode];allow_exception=False
    with store.transaction():
        store.db.execute('INSERT OR REPLACE INTO r7_policy VALUES(?,?)',(pid,mode))
        store.db.execute('INSERT OR REPLACE INTO r7_coverage_policy VALUES(?,?,?,?)',(pid,minimum,maximum,int(allow_exception)))
        store._bump(pid,'DIALOGUE_POLICY',f'{mode}: {minimum}–{maximum}%; exception={allow_exception}')

def tokens(s):
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)*",unicodedata.normalize('NFC',s).casefold().replace('’',"'"),flags=re.UNICODE)

def validate_line(d,lang,duration,limits=None):
    text=d.get('text'); require(isinstance(text,str) and text.strip(),'Thoại trống')
    require(d.get('language')==lang and lang in LANGS,'Ngôn ngữ thoại không đúng VI/en-US')
    a,b=d.get('shot_start_ms'),d.get('shot_end_ms'); rate=d.get('units_per_second'); pause=d.get('pause_ms',0)
    require(type(a) is int and type(b) is int and 0<=a<b<=duration*1000,'Timecode thoại ngoài Shot')
    lo,hi=LANGS[lang]
    require(type(rate) in (int,float) and math.isfinite(rate) and lo<=rate<=hi,'Tốc độ thoại ngoài khoảng lập kế hoạch')
    require(type(pause) is int and 0<=pause<b-a,'Khoảng nghỉ sai')
    from .hf16_adaptive import timing
    estimate=timing(len(tokens(text)),rate,pause,b-a,limits)
    require(estimate['status'] in ('PASS','WARNING'), 'DIALOGUE_TIME_OVERFLOW '+json.dumps(dict(estimate,dialogue_id=d.get('dialogue_id')),ensure_ascii=False))
    require(d.get('delivery') and isinstance(d['delivery'],str),'Thiếu chỉ đạo ngữ điệu')
    require(d.get('start_ms') is None and d.get('end_ms') is None,'Không được giả timecode subtitle đã nghiệm thu')
    return a,b

def estimated_ms(line):
    # A deliberately slow declared delivery cannot inflate budget credit.
    # This is a conservative planning estimate, not measured speech or a word-count quota.
    available=line['shot_end_ms']-line['shot_start_ms']-line.get('pause_ms',0)
    rate=max(float(line['units_per_second']),REFERENCE_RATE[line['language']])
    return min(available,len(tokens(line['text']))*1000/rate)

def percentage(spoken,total):return round(spoken/total*100,2) if total else 0.0

def coverage_stats(plan,lines):
    scenes={s['key']:s for s in plan['scenes']};episodes={};scene_stats={};shots=[]
    for sh in plan['shots']:
        scene=scenes[sh['scene_key']];ep=scene['episode_id'];duration=sh['estimated_seconds']*1000
        ds=[lines[i] for i in sh['audio'].get('dialogue_ids',[])]
        estimate=sum(estimated_ms(d) for d in ds);declared=sum(d['shot_end_ms']-d['shot_start_ms']-d.get('pause_ms',0) for d in ds)
        for group,key in ((episodes,ep),(scene_stats,scene['key'])):
            row=group.setdefault(key,{'duration_ms':0,'estimated_ms':0,'declared_ms':0})
            row['duration_ms']+=duration;row['estimated_ms']+=estimate;row['declared_ms']+=declared
        shots.append({'shot_key':sh['key'],'scene_key':scene['key'],'episode_id':ep,'duration_ms':duration,'estimated_ms':estimate,'declared_ms':declared,'units':sum(len(tokens(d['text'])) for d in ds),'warnings':(['SLOT_LONGER_THAN_TEXT'] if declared-estimate>1000 else [])})
    return episodes,scene_stats,shots

def validate_plan(plan,pol):
    require(plan.get('workflow_version')=='7.0','REQUEST V7 cần kết quả workflow_version=7.0')
    require(plan.get('dialogue_policy')==pol,'Chính sách thoại khác REQUEST')
    lang=pol['language']; require(lang in (*LANGS,'none'),'V7 strict hỗ trợ VI/en-US/none; dùng V6 legacy cho ngôn ngữ khác')
    lines={d['dialogue_id']:d for s in plan['scenes'] for d in s.get('dialogues',[])}
    for c in plan['characters']:
        v=c.get('voice_profile',{}); require(isinstance(v,dict),'Voice profile sai')
        if any(d['speaker_key']==c['key'] for d in lines.values()):
            require(v.get('language')==lang and all(isinstance(v.get(k),str) and v[k].strip() for k in ('accent','tone','pace','personality')),'Thiếu Voice Bible cho '+c['key'])
    total=sum(s['estimated_seconds'] for s in plan['shots']);spoken=0
    for s in plan['shots']:
        ids=s['audio'].get('dialogue_ids',[]); end=0
        for i in ids:
            d=lines[i]; a,b=validate_line(d,lang,s['estimated_seconds'],pol.get('estimate_tolerance_percent'))
            require(a>=end,'Thoại chồng hoặc sai thứ tự');end=b;spoken+=b-a-d.get('pause_ms',0)
            require(d['text'] in s['prompt'],'Prompt thiếu thoại nguyên văn: '+i)
        # Capability uncertainty is advisory; exact speaker mapping/order/timecodes remain mandatory.
        require(len(ids)==len(set(ids)),'Dialogue ID lặp trong Shot')
        require(all(lines[i]['speaker_key'] in s.get('character_keys',[]) for i in ids),'Speaker không có trong Shot')
        s['dialogue_lock']=[{k:lines[i][k] for k in ('dialogue_id','text','language','shot_start_ms','shot_end_ms','units_per_second','delivery')}|{'pause_ms':lines[i].get('pause_ms',0),'speaker_key':lines[i]['speaker_key']} for i in ids]
        s['r7_strict']=True
    require(not lines if pol['mode']=='silent' else True,'Dự án không lời thoại nhưng có thoại')
    require(lang!='none' or not lines,'Dự án không lời thoại')
    review=plan.get('dialogue_review');require(isinstance(review,dict),'dialogue_review: expected object')
    for k in ('story_function','character_voice','naturalness','audience_hook','revision_notes'):
        require(isinstance(review.get(k),str) and review[k].strip(),f'dialogue_review.{k}: expected nonempty string; received {type(review.get(k)).__name__}')
    coverage=percentage(spoken,total*1000)
    if pol.get('coverage_engine')==COVERAGE_ENGINE:
        require(all(tokens(d['text']) for d in lines.values()),'Lời thoại không có đơn vị phát âm')
        episodes,scenes,stats=coverage_stats(plan,lines)
        low,high=pol['target_percent'];errors=[]
        for ep,row in episodes.items():
            actual=row['estimated_ms']/row['duration_ms']*100
            if actual<low-1e-7 or actual>high+1e-7:
                reasons=review.get('coverage_exceptions',{})
                reason=reasons.get(ep,'') if isinstance(reasons,dict) else ''
                if not (pol.get('allow_coverage_exception') is True and isinstance(reason,str) and reason.strip()):
                    gap=max(0,low*row['duration_ms']/100-row['estimated_ms'])/1000
                    errors.append(f'{ep}: {actual:.2f}% (mục tiêu {low}–{high}%, '+f'khai báo {percentage(row["declared_ms"],row["duration_ms"]):.2f}%, thiếu {gap:.2f}s nếu dưới min)')
        require(not errors,'SMART DIALOGUE — sửa kịch bản, không kéo timecode: '+'; '.join(errors))
        coverage=percentage(sum(x['estimated_ms'] for x in episodes.values()),total*1000)
        for sh,stat in zip(plan['shots'],stats):
            sh['coverage_engine']=COVERAGE_ENGINE
            sh['speech_budget']=stat|{'target_percent':[low,high],'estimated_percent':percentage(stat['estimated_ms'],stat['duration_ms']),'declared_percent':percentage(stat['declared_ms'],stat['duration_ms'])}
    else:
        # Outstanding legacy requests keep their original contract. Do not reinterpret locked plans.
        if coverage<pol['target_percent'][0]:require(isinstance(review.get('coverage_exception'),str) and review['coverage_exception'].strip(),'Tỷ lệ thoại thấp; cần giải thích nghệ thuật, không nhồi câu')
        for sh in plan['shots']:
            sh.pop('coverage_engine',None);sh.pop('speech_budget',None)
    plan['planned_speech_percent']=coverage
    return plan

def locked(shot):return json.loads(shot.get('production_json') or '{}').get('dialogue_lock',[])
def strict(shot):return bool(json.loads(shot.get('production_json') or '{}').get('r7_strict'))
def prompt_for(shot):
    prompt=shot['prompt']; lines=locked(shot)
    if not strict(shot):return prompt
    require(all(d['text'] in prompt for d in lines),'Prompt đã mất câu thoại khóa')
    if not lines:return prompt+'\nDIALOGUE LOCK: No spoken dialogue. No improvised speech.'
    if json.loads(shot.get('production_json') or '{}').get('coverage_engine')==COVERAGE_ENGINE:
        prompt+='\nSpeak naturally within the assigned time windows, beginning promptly. Do not stretch vowels, add filler, repeat words or delay speech merely to fill a time window.'
    return prompt+'\n\nDIALOGUE LOCK — speak each of these exact lines ONCE, no extra speech, no translation, no shortening. Act while speaking naturally; preserve listener reactions and intentional silence. Only the assigned speaker moves their lips for each turn; exact assigned speech overrides prior silent-role descriptions; never swap voices. Clear foreground speech; lip sync to the designated speaker.\n'+'\n'.join(f"{d['speaker_key']} | {d['language']} | {d['shot_start_ms']/1000:.2f}–{d['shot_end_ms']/1000:.2f}s | {d['delivery']} | {json.dumps(d['text'],ensure_ascii=False)}" for d in lines)

def compare(lines,segments,duration,language=None,coverage_engine=None):
    expected=' '.join(d['text'] for d in lines); observed=' '.join(x['text'] for x in segments)
    a,b=tokens(expected),tokens(observed); ratio=round(difflib.SequenceMatcher(None,a,b,autojunk=False).ratio(),3)
    # Merge intervals to avoid counting overlapping segments twice; ASR spans approximate speech.
    intervals=[]
    for x in segments:
        st,en=float(x['start']),float(x['end'])
        if tokens(x['text']) and math.isfinite(st) and math.isfinite(en) and 0<=st<duration and st<en<=duration+0.25:intervals.append((st,min(en,duration)))
    merged=[]
    for st,en in sorted(intervals):
        if merged and st<=merged[-1][1]:merged[-1]=(merged[-1][0],max(en,merged[-1][1]))
        else:merged.append((st,en))
    seconds=round(sum(en-st for st,en in merged),3)
    target=(sum(estimated_ms(d) for d in lines)/1000 if coverage_engine==COVERAGE_ENGINE else sum((d['shot_end_ms']-d['shot_start_ms']-d.get('pause_ms',0))/1000 for d in lines))
    wanted=lines[0]['language'].split('-')[0] if lines else None
    flags=[]
    if a!=b:flags.append('TRANSCRIPT_DIFF')
    if lines and language!=wanted:flags.append('LANGUAGE_UNCERTAIN_OR_WRONG')
    if lines and seconds<target*.8:flags.append('SHORT_SPEECH_ESTIMATE')
    if not lines and b:flags.append('UNEXPECTED_SPEECH')
    return {'expected':expected,'observed':observed,'language_detected':language,'text_similarity':ratio,'target_seconds':round(target,3),'speech_span_seconds':seconds,'duration_seconds':duration,'speech_percent_estimate':percentage(seconds,duration),'coverage_engine':coverage_engine,'segments':segments,'flags':flags,'status':'NEEDS_REVIEW' if flags else 'TEXT_MATCH_REVIEW_REQUIRED','method':'ASR segment spans (estimate, not exact VAD); human review required','speaker_lipsync_naturalness':'MANUAL_REQUIRED'}

import threading
_asr_local=threading.local()

def analyze_video(shot,model_path):
    """Explicit local model path: no automatic model download; no OpenAI API."""
    path=Path(shot['media_path']);meta=probe_media(path); digest=file_sha256(path)
    engine=json.loads(shot.get('production_json') or '{}').get('coverage_engine')
    if not meta['has_audio']:
        r=compare(locked(shot),[],meta['duration_seconds'],coverage_engine=engine);r['flags'].append('NO_AUDIO');r['status']='NEEDS_REVIEW'
    else:
        require(bool(model_path) and Path(model_path).is_dir(),'Chưa cài model faster-whisper local trong Tab 10')
        try:from faster_whisper import WhisperModel
        except ImportError as ex:raise RuntimeError('Chạy INSTALL_AUDIO_QC_WINDOWS.bat trước') from ex
        key=str(Path(model_path).resolve())
        if getattr(_asr_local,'key',None)!=key:
            _asr_local.model=WhisperModel(str(model_path),device='cpu',compute_type='int8',cpu_threads=4,num_workers=1,local_files_only=True);_asr_local.key=key
        model=_asr_local.model
        def recognize(beam,vad):
            it,info=model.transcribe(str(path),beam_size=beam,vad_filter=vad,condition_on_previous_text=False,word_timestamps=True)
            seg=[{'start':float(s.start),'end':float(s.end),'text':s.text.strip(),'words':[{'word':w.word,'start':float(w.start),'end':float(w.end),'probability':float(w.probability) if getattr(w,'probability',None) is not None else None} for w in (s.words or []) if w.start is not None and w.end is not None]} for s in it]
            r=compare(locked(shot),seg,meta['duration_seconds'],info.language,coverage_engine=engine)
            r['language_probability']=float(info.language_probability);r['vad_filter']=vad
            return r
        r=recognize(3,True)
        if r['flags']:
            second=recognize(5,False)
            # Disagreement is not proof of bad video. Preserve strict PASS and don't spend Muse blindly.
            if not second['flags']:r=second
            else:
                r['asr_uncertain']=tokens(r['observed'])!=tokens(second['observed']) or r['language_probability']<.8 or second['language_probability']<.8
                r['second_pass']={'flags':second['flags'],'observed':second['observed'],'language_probability':second['language_probability'],'segments':second['segments'],'text_similarity':second['text_similarity']}
            r['asr_passes']=2
    require(file_sha256(path)==digest,'Media thay đổi trong lúc phân tích')
    return r|{'media_hash':digest,'prompt_hash':sha256(shot['prompt'].encode()),'created_at':utcnow()}

def record(store,pid,sid,r):
    sh=store.shot(pid,sid);require(sh and sh.get('media_hash')==r['media_hash'] and file_sha256(sh['media_path'])==r['media_hash'] and sha256(sh['prompt'].encode())==r['prompt_hash'],'Kết quả QC cũ hoặc media đã đổi')
    with store.transaction():
        store.db.execute('INSERT OR REPLACE INTO r7_audio VALUES(?,?,?,?,?,?)',(pid,sid,r['media_hash'],r['prompt_hash'],json.dumps(r,ensure_ascii=False),utcnow()))
        store._event(pid,'R7_AUDIO_QC',sid+' '+str(r['flags']))

def report_for(store,pid,sh):
    if not sh.get('media_path') or not Path(sh['media_path']).is_file():return None
    r=store.one('SELECT report FROM r7_audio WHERE project_id=? AND shot_id=? AND media_hash=? AND prompt_hash=?',(pid,sh['id'],file_sha256(sh['media_path']),sha256(sh['prompt'].encode())))
    return json.loads(r['report']) if r else None

def project_coverage(scenes,shots,reports):
    """Read-only snapshot; call in worker because verifying current media hashes may be slow.
    Measured coverage never treats missing/stale ASR reports as zero speech.
    """
    scene_map={s['id']:s for s in scenes};out={}
    indexed={(r['shot_id'],r['media_hash'],r['prompt_hash']):r['report'] for r in reports}
    for sh in shots:
        sc=scene_map.get(sh['scene_id'])
        if not sc:continue
        ep=sc['episode_id'];row=out.setdefault(ep,{'episode_id':ep,'shots':0,'planned_known':0,'planned_duration':0,'estimated':0.,'declared':0.,'qc_count':0,'qc_duration':0.,'qc_speech':0.,'short_shots':[],'scene_totals':{},'target_ranges':[]})
        row['shots']+=1
        if not strict(sh):continue
        budget=json.loads(sh.get('production_json') or '{}').get('speech_budget',{})
        target=budget.get('target_percent') if isinstance(budget,dict) else None
        if isinstance(target,list) and len(target)==2 and target not in row['target_ranges']:row['target_ranges'].append(target)
        ds=locked(sh);dur=sh['duration_sec'];est=sum(estimated_ms(d) for d in ds)/1000;decl=sum(d['shot_end_ms']-d['shot_start_ms']-d.get('pause_ms',0) for d in ds)/1000
        row['planned_known']+=1;row['planned_duration']+=dur;row['estimated']+=est;row['declared']+=decl
        st=row['scene_totals'].setdefault(sc['id'],[0.,0.]);st[0]+=est;st[1]+=dur
        if decl-est>1:row['short_shots'].append(sh['id'])
        media=sh.get('media_path');h=sh.get('media_hash');ph=sha256(sh['prompt'].encode())
        raw=indexed.get((sh['id'],h,ph))
        if not (raw and media and Path(media).is_file()):continue
        try:
            if file_sha256(media)!=h:continue
            r=json.loads(raw);duration=float(r['duration_seconds']);speech=float(r['speech_span_seconds'])
            if not (math.isfinite(duration) and math.isfinite(speech) and duration>0 and 0<=speech<=duration+0.001):continue
        except (OSError,ValueError,TypeError,KeyError):continue
        row['qc_count']+=1;row['qc_duration']+=duration;row['qc_speech']+=min(speech,duration)
    for row in out.values():
        row['estimated_percent']=percentage(row['estimated'],row['planned_duration']) if row['planned_known'] else None
        row['declared_percent']=percentage(row['declared'],row['planned_duration']) if row['planned_known'] else None
        row['asr_percent']=percentage(row['qc_speech'],row['qc_duration']) if row['qc_count'] else None
        row['scene_percent']={k:percentage(v[0],v[1]) for k,v in row.pop('scene_totals').items()}
    return [out[k] for k in sorted(out)]

def voice_profiles(store,pid):
    return {r['character_id']:json.loads(r['profile']) for r in store.many('SELECT character_id,profile FROM r7_voice WHERE project_id=?',(pid,))}

def experience(store,pid):
    out=[]
    for r in store.many('SELECT shot_id,report FROM r7_audio WHERE project_id=? ORDER BY created_at DESC LIMIT 50',(pid,)):
        x=json.loads(r['report']);out.append({'shot_id':r['shot_id'],**x})
    return out

def unresolved(store,pid,sid):
    return store.one("SELECT id FROM muse_jobs WHERE project_id=? AND shot_id=? AND LOWER(status) NOT IN ('downloaded','failed','error','cancelled','archived_repair')",(pid,sid))

def export_repair(store,pid,sid,path,guide):
    sh=store.shot(pid,sid);require(sh and strict(sh),'Repair V7 chỉ hỗ trợ Shot V7 có khóa thoại')
    require(sh['status']=='QC_FAIL','Đánh dấu QC FAIL trước khi xuất sửa Shot')
    require(not unresolved(store,pid,sid),'Shot còn job chưa giải quyết')
    require(store.one('SELECT count(*) n FROM r7_repairs WHERE project_id=? AND shot_id=?',(pid,sid))['n']<3,'Đã tới giới hạn 3 lần sửa prompt; cần duyệt thủ công')
    rid='REPAIR_'+uuid.uuid4().hex[:14].upper(); p=store.project(pid); sc=store.scene(pid,sh['scene_id'])
    ctx={k:sh[k] for k in ('id','scene_id','prompt','duration_sec','character_ids','environment_id','qc_note','production_json')}
    task={'project_id':pid,'request_id':rid,'base_revision':p['revision'],'task_type':'REPAIR_SHOT','shot_id':sid,'old_prompt_hash':sha256(sh['prompt'].encode()),'old_media_hash':file_sha256(sh['media_path'])}
    files={'START_HERE.md':guide,'task.json':task,'context/shot.json':ctx,'context/scene.json':{k:sc[k] for k in ('title','script','dialogues')},'context/audio_qc.json':report_for(store,pid,sh) or {'status':'NOT_RUN'},'context/project.json':p}
    # Include actual sampled frames, never credentials or absolute local paths.
    if shutil.which('ffmpeg'):
        from .workspace_paths import runtime_directory
        with tempfile.TemporaryDirectory(dir=runtime_directory()) as tmp:
            dur=probe_media(sh['media_path'])['duration_seconds']
            for ix,t in enumerate([0,max(0,dur/2),max(0,dur-.3)]):
                f=Path(tmp)/f'{ix}.jpg';p1=quiet_run(['ffmpeg','-v','error','-ss',str(t),'-i',sh['media_path'],'-frames:v','1','-vf','scale=640:-2','-y',str(f)],capture_output=True,timeout=30)
                if p1.returncode==0 and f.is_file():files[f'references/frame_{ix}.jpg']=f.read_bytes()
    make_zip(Path(path),task|{'package_type':'REPAIR_REQUEST'},files);store.create_package(pid,rid,'REPAIR_SHOT',task['base_revision'],path);return rid

def inspect_repair(store,pid,path):
    m,f=load_zip(Path(path),'REPAIR_RESULT');require(set(f)=={'manifest.json','repair.json'},'Gói sửa chỉ nhận repair.json')
    d=get_json(f,'repair.json');require(isinstance(d,dict),'repair.json sai')
    for k in ('project_id','request_id','base_revision','task_type','shot_id','old_prompt_hash','old_media_hash'):require(m.get(k)==d.get(k),'Manifest khác repair: '+k)
    require(d.get('project_id')==pid and d.get('task_type')=='REPAIR_SHOT','Sai dự án hoặc nhiệm vụ')
    req=store.one('SELECT * FROM package_requests WHERE request_id=?',(d['request_id'],));require(req and req['project_id']==pid and req['task_type']=='REPAIR_SHOT' and req['status']=='EXPORTED','Request sai hoặc đã sử dụng')
    original,of=load_zip(Path(req['path']),'REPAIR_REQUEST');ot=get_json(of,'task.json')
    for k in ('project_id','request_id','base_revision','task_type','shot_id','old_prompt_hash','old_media_hash'):require(d.get(k)==ot.get(k),'Repair đổi định danh gốc')
    sh=store.shot(pid,d['shot_id']);require(sh and strict(sh) and sh['status']=='QC_FAIL','Shot không còn trạng thái cần sửa')
    require(store.project(pid)['revision']==req['base_revision']==d['base_revision'],'Revision đã đổi')
    require(sha256(sh['prompt'].encode())==d['old_prompt_hash'] and file_sha256(sh['media_path'])==d['old_media_hash'],'Prompt/media đã đổi')
    require(not unresolved(store,pid,sh['id']),'Shot còn job')
    require(store.one('SELECT count(*) n FROM r7_repairs WHERE project_id=? AND shot_id=?',(pid,sh['id']))['n']<3,'Đã tới giới hạn sửa')
    prompt=d.get('new_prompt');require(isinstance(prompt,str) and 0<len(prompt.strip())<=5000 and prompt!=sh['prompt'],'Prompt sửa rỗng/trùng/quá dài')
    require(all(x['text'] in prompt for x in locked(sh)),'Không được sửa hoặc bỏ lời thoại khóa')
    require(isinstance(d.get('reason'),str) and d['reason'].strip(),'Thiếu lý do sửa')
    return d,sh

def apply_repair(store,pid,path):
    d,sh=inspect_repair(store,pid,path)
    with store.transaction():
        store.db.execute('INSERT INTO r7_repairs VALUES(?,?,?,?,?,?,?,?,?)',(d['request_id'],pid,sh['id'],d['base_revision'],sh['prompt'],sh['media_path'],sh['media_hash'],d['new_prompt'],utcnow()))
        store.db.execute("UPDATE shots SET prompt=?,status='PLANNED',media_path='',media_hash='',qc_note='' WHERE project_id=? AND id=?",(d['new_prompt'],pid,sh['id']))
        store.db.execute("UPDATE muse_jobs SET status='ARCHIVED_REPAIR' WHERE project_id=? AND shot_id=? AND LOWER(status)='downloaded'",(pid,sh['id']))
        store.db.execute("UPDATE scenes SET board_rev=board_rev+1,video_rev=video_rev+1,b_rev=NULL,c_rev=NULL,scene_video='' WHERE project_id=? AND id=?",(pid,sh['scene_id']))
        store.db.execute("UPDATE package_requests SET status='APPLIED' WHERE request_id=?",(d['request_id'],));store._bump(pid,'R7_REPAIR',sh['id'])
    return sh['id']
