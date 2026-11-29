"""FIX01L P0 evidence helpers. No remote generation, no voice identity claim.
Exact cross-ASR fragments can be rendered as draft captions; uncertain audio stays intact.
"""
from __future__ import annotations
import math
from . import dialogue_r7 as dr


def _words(report,duration_ms):
    if report.get('asr_uncertain') or set(report.get('flags',[]))-{'TRANSCRIPT_DIFF','SHORT_SPEECH_ESTIMATE'}:return []
    result=[];prev=0
    for seg in report.get('segments',[]):
        for w in seg.get('words',[]):
            try:
                tok=dr.tokens(w['word']);a=round(float(w['start'])*1000);b=round(float(w['end'])*1000);p=float(w.get('probability',0))
            except (KeyError,ValueError,TypeError,OverflowError):return []
            if not tok:continue
            if not math.isfinite(p) or not 0<=a<b<=duration_ms or a<prev:return []
            result.extend((x,a,b,p) for x in tok);prev=b
    return result


def partial_alignment(lines,report,duration):
    """Two different local ASR models, same current source, unique matching words.
    Returns draft captions only, never permission to cut, and never claims speaker ID.
    If one word timing disagrees, prefer longest unique contiguous phrase >=3 words.
    """
    models={}
    for r in report.get('asr_reports',[]):
        name=r.get('asr_model')
        if not name or r.get('media_hash')!=report.get('media_hash') or r.get('prompt_hash')!=report.get('prompt_hash'):continue
        words=_words(r,round(duration*1000))
        if words:models[name]=words
    if len(models)<2:return []
    sets=list(models.values());out=[];prev=0
    for line in lines:
        toks=dr.tokens(line['text']);n=len(toks);found=None
        for length in range(n,max(0,min(3,n))-1,-1):
            matches=[]
            for start in range(n-length+1):
                phrase=toks[start:start+length];chunks=[]
                for words in sets:
                    positions=[i for i in range(len(words)-length+1) if [w[0] for w in words[i:i+length]]==phrase]
                    if len(positions)!=1:break
                    i=positions[0];chunks.append(words[i:i+length])
                if len(chunks)!=len(sets):continue
                if any(w[3]<.65 for c in chunks for w in c):continue
                if any(max(c[i][k] for c in chunks)-min(c[i][k] for c in chunks)>400 for i in range(length) for k in (1,2)):continue
                a=min(c[0][1] for c in chunks);b=max(c[-1][2] for c in chunks)
                if a<prev:continue
                matches.append((start,length,a,b))
            if len(matches)==1:found=matches[0];break
        if found is None:continue
        start,length,a,b=found;full=start==0 and length==n
        row=dict(line,start_ms=a,end_ms=b,evidence='LOCAL_CROSS_ASR_DRAFT',partial_text=not full)
        if not full:
            # Use the original orthography for the matching substring, not guessed translation.
            import re
            spans=list(re.finditer(r"[^\W_]+(?:['’][^\W_]+)*",line['text']))
            if len(spans)!=n:continue
            fragment=line['text'][spans[start].start():spans[start+length-1].end()]
            row.update(text=fragment,subtitle_vi=fragment if line.get('language','').startswith('vi') else '',subtitle_en=fragment if line.get('language','').startswith('en') else '')
        out.append(row);prev=b
    return out


def voice_targets(store,pid,sh):
    profiles=dr.voice_profiles(store,pid);ids={x.get('speaker_char_id') for x in dr.locked(sh)}
    # Native locks sometimes omit speaker_char_id in the shot, so use the approved scene map.
    import json
    scene={x['dialogue_id']:x for x in json.loads(store.scene(pid,sh['scene_id'])['dialogues'])}
    ids|={scene.get(x['dialogue_id'],{}).get('speaker_char_id') for x in dr.locked(sh)}
    return {i:profiles[i] for i in sorted(x for x in ids if isinstance(x,str)) if i in profiles}


def pitch_evidence(path,rows,profiles):
    """Optional Praat F0. Interval attribution is tentative; not diarization.
    No automatic FAIL, no source mutation, no extra AI request.
    """
    try:
        import parselmouth
        import numpy as np
    except ImportError:return {'status':'UNAVAILABLE','reason':'praat-parselmouth not installed','rows':[]}
    try:
        sound=parselmouth.Sound(str(path));pitch=sound.to_pitch_ac(time_step=.01,pitch_floor=40,pitch_ceiling=800)
        times=pitch.xs();hz=pitch.selected_array['frequency'];out=[]
        try:formants=sound.to_formant_burg(time_step=.02,max_number_of_formants=5,maximum_formant=5500)
        except Exception:formants=None
        for row in rows:
            start,end=row['start_ms'],row['end_ms'];vals=hz[(times>=start/1000)&(times<=end/1000)&(hz>0)]
            if len(vals)<20:continue
            cid=row.get('speaker_char_id');profile=profiles.get(cid,{})
            median=round(float(np.median(vals)),1);bounds=profile.get('f0_range_hz')
            outside=bool(isinstance(bounds,list) and len(bounds)==2 and not bounds[0]<=median<=bounds[1])
            out.append({'dialogue_id':row['dialogue_id'],'speaker_char_id':cid,'attribution':'SCRIPT_ALIGNED_NOT_VERIFIED_IDENTITY','start_ms':start,'end_ms':end,'median_hz':median,'p10_hz':round(float(np.percentile(vals,10)),1),'p90_hz':round(float(np.percentile(vals,90)),1),'voiced_frames':len(vals),'target_hz':profile.get('f0_target_hz'),'target_range_hz':bounds,'outside_design_range':outside})
            if formants is not None:
                # Only estimate resonances on the voiced frames; not verified vowel/speaker labels.
                sample_times=times[(times>=start/1000)&(times<=end/1000)&(hz>0)][::2]
                result={}
                for i in (1,2,3):
                    vals_f=[formants.get_value_at_time(i,float(t)) for t in sample_times]
                    vals_f=[v for v in vals_f if math.isfinite(v) and v>0]
                    if len(vals_f)>=10:result['F'+str(i)]=round(float(np.median(vals_f)),1)
                out[-1]['formant_median_hz']=result;out[-1]['formant_basis']='VOICED_INTERVAL_ESTIMATE_NOT_IDENTITY'
        return {'status':'MEASURED' if out else 'UNCERTAIN','rows':out,'method':'Praat autocorrelation; overlapping sources and character identity not resolved'}
    except Exception as exc:return {'status':'UNCERTAIN','reason':type(exc).__name__,'rows':[]}


def review_fresh(store,pid,sh,report,cfg,muse,notify,att,lines,ctx,folder,scoped=False):
    """New analysis contract. Each branch owns its HTTP session; DB stays on caller thread.
    No context transcript is sent to blind audio pass. Existing P1 receipts stay on legacy path.
    """
    import queue,re,threading
    from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
    from pathlib import Path
    from . import hf16_fix01k_p1 as p,hf15_auto as a
    from .media import file_sha256,probe_media
    from .gpt_gateway_link import save,load
    from .providers import ProviderError
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    stamp=folder/'fix01l_contract.json';identity={'shot_id':sh['id'],'sha256':att['sha256'],'prompt_hash':dr.sha256(sh['prompt'].encode()),'context_hash':a.hash_obj(ctx),'mode':cfg['qc_mode']}
    if scoped:identity['contract']='FIX01L_SCOPED_QC_V2'
    if stamp.exists():
        if load(stamp)!=identity:raise ValueError('QC context changed; preserve existing receipt, no resend')
    else:save(stamp,identity)
    local=p.audio_local(lines,report,att['duration_ms']/1000);has_audio=probe_media(att['path'])['has_audio'];issues=[]
    aligned=local;audio=None;wav=None;wh=None
    if has_audio:
        try:wav,wh=p.extract_wav(att['path'],folder,att['sha256'])
        except (OSError,RuntimeError,ValueError) as ex:
            if 'Source changed' in str(ex):raise
            issues.append('WAV QC unavailable: '+type(ex).__name__)
        except Exception as ex:issues.append('WAV QC unavailable: '+type(ex).__name__)
    audio_state='LOCAL_PASS' if local is not None else 'LOCAL_UNCERTAIN'
    vc=dict(ctx,attachment_sha256=att['sha256'])
    vp=('FIX01L_VIDEO_V1\nInspect the attached MP4 against the locked scene and direction. Assess actual acting, identity, props, continuity, camera, pacing and audiovisual lip sync. Never infer an observation from the plan. Timecodes are observed, not required to match planned timing. Locked modern props are intentional. Return JSON shot_id, sha256, visual_status PASS|REPAIR|UNCERTAIN, speech_status VERIFIED|UNCERTAIN, observations [{start_ms,end_ms,observation,confidence:low|medium|high}], reason, repair_hint. Mark unavailable evidence UNCERTAIN. No code, website access or downloads.\n'+a.canonical(vc))
    if scoped:
        # Same attachment, additional editorial task. No separate Muse EDL request.
        instruction=' In addition, classify the complete source timeline, contiguous integer ms intervals, as timeline [{start_ms,end_ms,kind:SCRIPTED_SILENCE|DRAMATIC_PAUSE|ACTION|NATURAL_PAUSE|SPEECH|ESSENTIAL_VISUAL|UNCERTAIN|EXCESS_SILENCE|UNSCRIPTED_DEAD_AIR|EXCESS_ACTION,reason}]. Keep meaningful actions, breathing, whispered dialogue and intentional pauses. Cut only observed excess, never infer from loudness or planned timecodes. Mark uncertainty as KEEP. '
        header,context=vp.rsplit('\n',1);vp=header+instruction+'\n'+context
    specs={'video':(att['path'],vp,{'shot_id':sh['id'],'sha256':att['sha256'],'duration_ms':att['duration_ms'],'visual_status':'UNCERTAIN'})}
    if wav and (cfg['qc_mode']=='DOUBLE' or local is None):
        ac={'shot_id':sh['id'],'sha256':wh,'duration_ms':att['duration_ms']}
        ap=('FIX01L_AUDIO_V1\nListen independently to the attached WAV. No expected script, ASR output or character identity is supplied. Transcribe only words and timings actually perceived. If audio cannot be heard, speech_status UNCERTAIN, speech_evidence UNCERTAIN, empty speech. Do not infer from metadata or use tools/web/downloads. Audio status describes audibility only, not correctness against a script; meaning_status UNCERTAIN. Return JSON shot_id, sha256, audio_status PASS|REPAIR|UNCERTAIN, speech_status VERIFIED|UNCERTAIN, meaning_status UNCERTAIN, speech_evidence OBSERVED_AUDIO|UNCERTAIN, observations [{start_ms,end_ms,observation,confidence:low|medium|high}], speech [{text,start_ms,end_ms}], reason.\n'+a.canonical(ac))
        if scoped:
            header,context=ap.rsplit('\n',1);ap=header+' Split independently observed speech at clear phrase boundaries and pauses. Preserve all words; report exact source-local timings or mark uncertain.\n'+context
        specs['audio']=(wav,ap,{'shot_id':sh['id'],'sha256':wh,'duration_ms':att['duration_ms'],'audio_status':'UNCERTAIN','speech':[],'meaning_status':'UNCERTAIN','speech_evidence':'UNCERTAIN'})
    messages=queue.Queue();results={}
    def run(name,spec):
        client=muse.client.fork();transport=a.MuseTransport(client,scope=muse.scope+('/FIX01L/SCOPED_QC_V2' if scoped else '/FIX01L'),notify=lambda x:messages.put(name+' · '+x),stop=muse.stop)
        try:
            transport.check();return p.ask(transport,*spec[:2],folder,spec[2])
        except ProviderError as ex:
            return dict(spec[2],origin='LOCAL_CHECK_NOT_COMPLETED',reason=str(ex)[:400],speech_status='UNCERTAIN',observations=[{'start_ms':0,'end_ms':att['duration_ms'],'observation':'Gateway unavailable; no media observation claimed.','confidence':'low'}])
        finally:client.session.close()
    # No SQLite or shared progress writer in child threads. Shared gateway pool still enforces its limit.
    with ThreadPoolExecutor(max_workers=2,thread_name_prefix='fix01l-qc') as pool:
        jobs={pool.submit(run,k,v):k for k,v in specs.items()};pending=set(jobs)
        while pending:
            done,pending=wait(pending,timeout=.2,return_when=FIRST_COMPLETED)
            while not messages.empty():notify(messages.get_nowait())
            for f in done:results[jobs[f]]=f.result()
    video=results['video'];a.validate_shot(att,video);save(folder/'video.json',video)
    if video['visual_status']!='PASS' or (lines and video['speech_status']!='VERIFIED'):issues.append('Muse MP4: '+video['visual_status']+' / '+video['speech_status']+' · '+str(video.get('reason',''))[:500])
    if 'audio' in results:
        audio=results['audio'];a.validate_shot(dict(att,sha256=wh),dict(audio,visual_status='PASS'));save(folder/'audio.json',audio)
        audio_state='UNCERTAIN'
        if audio.get('speech_evidence')=='OBSERVED_AUDIO' and audio.get('speech_status')=='VERIFIED' and audio.get('audio_status')=='PASS':
            # Compare independent observed text only now, locally. Do not treat claim as proven hearing.
            observed=audio.get('speech',[])
            if scoped:rows=observed_alignment(lines,observed,att['duration_ms'])
            else:
                synth={'observed':' '.join(x['text'] for x in observed),'segments':[{'text':x['text'],'start':x['start_ms']/1000,'end':x['end_ms']/1000} for x in observed],'flags':[]}
                rows=p.audio_local(lines,synth,att['duration_ms']/1000)
            if rows is not None:
                aligned=rows;audio_state='PASS'
                if local is None:issues.append('Local ASR không đạt; Muse báo transcript độc lập khớp, cần xem lại.')
        if audio_state!='PASS':issues.append('Muse WAV chưa xác minh độc lập lời thoại · '+str(audio.get('reason',''))[:500])
    elif not has_audio and lines:audio_state='REPAIR';issues.append('Video không có audio trong khi kịch bản có thoại.')
    elif not has_audio:audio_state='NO_AUDIO_EXPECTED'
    if aligned is None and lines:issues.append('Lời thoại chưa xác minh toàn bộ; giữ nguyên nguồn, dùng phụ đề một phần nếu hai ASR đồng thuận.')
    if abs(att['duration_ms']/1000-sh['duration_sec'])>max(.65,sh['duration_sec']*.12):issues.append('Thời lượng thực lệch thời lượng dự kiến.')
    partial=partial_alignment(lines,report,att['duration_ms']/1000) if aligned is None else []
    pitch=pitch_evidence(wav,aligned or partial,voice_targets(store,pid,sh)) if wav else {'status':'UNAVAILABLE','rows':[]}
    save(folder/'pitch.json',pitch)
    for r in pitch['rows']:
        if r['outside_design_range']:issues.append('F0 '+str(r['speaker_char_id'])+' '+str(r['start_ms'])+'–'+str(r['end_ms'])+'ms: '+str(r['median_hz'])+' Hz, ngoài khoảng thiết kế '+str(r['target_range_hz'])+'; cân nhắc cảm xúc và danh tính, không tự FAIL.')
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during QC')
    decision=p.NOTE if issues else 'PASS'
    result={k:v for k,v in report.items() if k not in ('fix01j_review','fix01k_p1')}
    result['fix01k_p1']={'version':p.VERSION,'contract':'FIX01L_SCOPED_QC_V2' if scoped else 'FIX01L_P0','mode':cfg['qc_mode'],'decision':decision,'media_hash':att['sha256'],'prompt_hash':identity['prompt_hash'],'thresholds':{k:cfg[k] for k in ('vi','en')},'local_audio':'PASS' if local is not None else 'UNCERTAIN','audio_check':audio_state,'video_check':video['visual_status'],'issues':issues,'duration_ms':att['duration_ms'],'aligned_dialogue':aligned,'partial_dialogue':partial,'pitch':pitch,'audio_report':audio,'video_report':video,'user_decision':'PENDING' if issues else 'NONE'}
    result['status']='P1_'+decision;save(folder/'decision.json',result['fix01k_p1']);return result


def observed_alignment(lines,speech,duration_ms):
    """Map independently observed whole segments to exact locked dialogue turns.
    Allows multiple segments in a turn (e.g. 'Khoan!' + next clause), never splits
    an observed segment at a guessed timestamp. A missing/extra word stays NOTE.
    """
    if not isinstance(speech,list):return None
    groups=[];prev=0
    for x in speech:
        if not isinstance(x,dict) or not isinstance(x.get('text'),str):return None
        a,b=x.get('start_ms'),x.get('end_ms');tokens=dr.tokens(x['text'])
        if type(a) is not int or type(b) is not int or not prev<=a<b<=duration_ms or not tokens:return None
        groups.append((tokens,a,b));prev=b
    out=[];i=0
    for line in lines:
        target=dr.tokens(line['text']);got=[];spans=[]
        while i<len(groups) and len(got)<len(target):
            t,a,b=groups[i];got.extend(t);spans.append((a,b));i+=1
        if not spans or got!=target:return None
        # Each observed whole phrase is protected. Gaps are only cut if Muse
        # separately marks them expendable in the video timeline.
        row=dict(line,start_ms=spans[0][0],end_ms=spans[-1][1],evidence='MUSE_OBSERVED_EXACT_DRAFT')
        if len(spans)>1:row['protected_words']=[{'start_ms':a,'end_ms':b} for a,b in spans]
        out.append(row)
    return out if i==len(groups) else None


def scoped_review(store,pid,sh,report,cfg,muse,notify):
    """One explicit new QC contract, distinct from old P1 retries. Preserve old receipts.
    Refuse a new media submission if the old P1 receipt is still active or unclear.
    The caller retains the old video and falls back to NOTE on an unavailable review.
    """
    from . import hf16_fix01k_p1 as p,hf16_fix01j as j
    from .gpt_gateway_link import load,save
    from .providers import ProviderError
    import re
    att,lines,ctx=p.context(store,pid,sh)
    ph=dr.sha256(sh['prompt'].encode());base=j.root(store.path.parent,pid)/'qc'/sh['id']/(att['sha256']+'_'+ph[:16]);folder=base/'scoped_v2'
    if report.get('media_hash')!=att['sha256'] or report.get('prompt_hash')!=ph:raise ValueError('Local evidence identity mismatch')
    for f in (base/'p1').glob('*.json'):
        if not re.fullmatch('[a-f0-9]{64}',f.stem):continue
        old=load(f)
        if old.get('id')!=f.stem:raise ProviderError('Old QC receipt identity mismatch; no new request')
        state=muse.client._request('GET','/v1/hf15/tasks/'+f.stem)
        if state.get('id')!=f.stem or state.get('input_sha256')!=old.get('input_sha256') or state.get('mode')!=old.get('mode'):raise ProviderError('Old QC receipt identity mismatch; no new request')
        save(f,state)
        # UNKNOWN with exhausted recovery and no active response can be superseded
        # only by this explicitly requested different analysis contract, never resend.
        if state.get('state')=='UNKNOWN':
            if not state.get('recovery_attempts') or state.get('stop_visible') is not False or state.get('error')!='ANALYSIS_RESPONSE_TIMEOUT':
                raise ProviderError('Old Muse QC not reconciled; retain old evidence, no new media request')
        elif state.get('state') not in ('COMPLETED','FAILED'):
            raise ProviderError('Old Muse QC still active; no new media request')
        if any(word in str(state.get('error','')).upper() for word in ('REFUS','POLICY','LIMIT','QUOTA','AUTH','APPROVAL')):
            raise ProviderError('Old Muse QC refused or restricted; no new media request')
    from .hf16_fix01l_post import reuse
    reused=reuse(store,pid,sh,report,cfg,muse,notify,att,lines,ctx,base)
    if reused is not None:return reused
    if report.get('fix01k_p1',{}).get('contract') in ('FIX01L_SCOPED_QC_V2','FIX01L_SMART_POST_V1'):
        raise ProviderError('Stored scoped QC cannot be reused safely; preserve source and prior report, no new WAV/MP4 QC request')
    # Preserve the original DB report on disk before saving new QC evidence.
    folder.mkdir(parents=True,exist_ok=True)
    previous=folder/'previous_audio_report.json'
    if not previous.exists():save(previous,report)
    return review_fresh(store,pid,sh,report,cfg,muse,notify,att,lines,ctx,folder,scoped=True)
