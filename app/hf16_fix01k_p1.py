"""P1: independent audio/visual gates, bounded semantic recovery and review notes.
The legacy QC_PASS DB state means eligible to assemble, not verified artistic QC.
No transport failure is retried with a fresh request; no source is overwritten.
"""
from pathlib import Path
import json, subprocess, tempfile, os, math, uuid
from . import dialogue_r7 as dr, hf16_fix01j as j, hf15_auto as a
from .media import file_sha256, probe_media, _tool
from .gpt_gateway_link import save, load

VERSION='FIX01K_P1_V1'
NOTE='PASS_WITH_NOTE'


def audio_local(lines, report, duration):
    from .postproduction import align_dialogues
    if report.get('asr_uncertain') or set(report.get('flags',[]))-{'SHORT_SPEECH_ESTIMATE','NO_AUDIO'}:
        return None
    if dr.tokens(report.get('observed',''))!=dr.tokens(' '.join(x['text'] for x in lines)):
        return None
    if lines and 'NO_AUDIO' in report.get('flags',[]):return None
    try:return align_dialogues(lines,{k:v for k,v in report.items() if k!='fix01j_review'},duration)
    except (ValueError,KeyError,TypeError,RuntimeError):return None


def extract_wav(path,folder,sha):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);dest=folder/'source.wav';ref=folder/'wav.json'
    if file_sha256(path)!=sha:raise ValueError('Source changed before WAV extraction')
    if ref.is_file() and dest.is_file():
        r=load(ref)
        if r.get('source_sha256')==sha and r.get('sha256')==file_sha256(dest):return dest,r['sha256']
    fd,tmp=tempfile.mkstemp(suffix='.wav',dir=folder);os.close(fd)
    try:
        subprocess.run([_tool('ffmpeg'),'-nostdin','-v','error','-y','-i',str(path),'-map','0:a:0','-vn','-c:a','pcm_s16le',tmp],check=True,timeout=120,capture_output=True)
        if file_sha256(path)!=sha:raise ValueError('Source changed during WAV extraction')
        os.replace(tmp,dest);digest=file_sha256(dest);save(ref,{'source_sha256':sha,'sha256':digest,'format':'PCM s16le; original sample rate and channels; decoded source, not separate stem'})
        return dest,digest
    finally:Path(tmp).unlink(missing_ok=True)


def context(store,pid,sh):
    from .hf16_direction import approved,context_for
    att=j.attachment(sh['media_path'],sh['id'],sh['media_hash']);lines=j.approved_lines(store,pid,sh)
    ctx=context_for(store,pid,sh)
    result={'shot_id':sh['id'],'duration_ms':att['duration_ms'],'locked_dialogue':lines,'direction':approved(store,pid,sh)[0], 'scene_script':ctx['scene_script'],'actors':ctx['actors'],'environment':ctx['environment'],'known_prop_registry':ctx['known_prop_registry']}
    from .film_skill_recipe import review_reference_for_project
    ref=review_reference_for_project(store,pid,'VIDEO_QC')
    if ref is not None:result['ufs_review_reference']=ref
    return att,lines,result


def audio_report(att,lines,obj,cfg,asr):
    # Use existing timing/meaning validator on the audio projection only. No fake visual finding is persisted.
    if obj.get('audio_status') not in ('PASS','REPAIR','UNCERTAIN'):raise ValueError('Invalid audio status')
    projection=dict(obj,visual_status='PASS',decision=obj['audio_status'])
    a.validate_shot(att,projection)
    if obj['audio_status']!='PASS':return None
    if obj.get('speech_evidence') not in ('OBSERVED_AUDIO','LOCAL_ASR_AGREEMENT','OBSERVED_AND_CORROBORATED'):return None
    try:
        rows=j.validate_review(att,lines,projection,cfg,asr)
        if obj['speech_evidence']!='OBSERVED_AUDIO':
            from .hf16_fix01k import corroborate
            corroborate(lines,projection,asr)
        # Audio-only attribution is not verified visual speaker identity. Video QC checks that independently.
        return rows
    except ValueError:return None


def ask(muse,path,prompt,folder,unavailable=None):
    try:
        text,_=muse.run(str(path),prompt,'ANALYSIS',folder)
        return a.parse_json(text)
    except ValueError as ex:
        if unavailable is None or not str(ex).startswith(('Muse FAILED ','Muse UNKNOWN ','Job chưa xác định kết quả')):raise
        return dict(unavailable,origin='LOCAL_CHECK_NOT_COMPLETED',reason=str(ex)[:500],speech_status='UNCERTAIN',observations=[{'start_ms':0,'end_ms':unavailable['duration_ms'],'observation':'Remote analysis unavailable; no media observation claimed.','confidence':'low'}])


def unavailable_review(store,pid,sh,report,cfg,reason):
    """Assembly eligibility with explicit missing quality evidence. Not a verified PASS.
    Revalidate actual media/locked dialogue before fallback. Never send a request.
    """
    att=j.attachment(sh['media_path'],sh['id'],sh['media_hash']);lines=j.approved_lines(store,pid,sh)
    ph=dr.sha256(sh['prompt'].encode())
    if report.get('media_hash')!=att['sha256'] or report.get('prompt_hash')!=ph:raise ValueError('Local evidence identity mismatch')
    duration=att['duration_ms']/1000;aligned=audio_local(lines,report,duration)
    from .hf16_fix01l import partial_alignment
    partial=partial_alignment(lines,report,duration) if aligned is None else []
    issues=[str(reason)[:500]]
    if aligned is None and lines:issues.append('Lời thoại chưa xác minh đầy đủ; bảo toàn nguồn, chỉ phụ đề theo bằng chứng.')
    result={k:v for k,v in report.items() if k not in ('fix01j_review','fix01k_p1')}
    result['fix01k_p1']={'version':VERSION,'contract':'FIX01L_DEV2_LOCAL_FALLBACK','mode':cfg['qc_mode'],'decision':NOTE,'media_hash':att['sha256'],'prompt_hash':ph,'thresholds':{k:cfg[k] for k in ('vi','en')},'local_audio':'PASS' if aligned is not None else 'UNCERTAIN','audio_check':'UNCERTAIN','video_check':'UNCERTAIN','issues':issues,'duration_ms':att['duration_ms'],'aligned_dialogue':aligned,'partial_dialogue':partial,'user_decision':'PENDING'}
    result['status']='P1_'+NOTE
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during local fallback')
    return result


def review(store,pid,sh,report,cfg,muse,notify=lambda x:None):
    att,lines,ctx=context(store,pid,sh);duration=att['duration_ms']/1000
    ph=dr.sha256(sh['prompt'].encode());folder=j.root(store.path.parent,pid)/'qc'/sh['id']/(att['sha256']+'_'+ph[:16])/'p1'
    if isinstance(muse,a.MuseTransport) and hasattr(muse.client,'fork') and ((folder/'fix01l_contract.json').is_file() or not any(folder.glob('*.json'))):
        from .hf16_fix01l import review_fresh
        return review_fresh(store,pid,sh,report,cfg,muse,notify,att,lines,ctx,folder)
    mode=cfg['qc_mode'];local=audio_local(lines,report,duration);has_audio=probe_media(att['path'])['has_audio'];issues=[];aligned=local;audio=None;audio_state='LOCAL_PASS' if local is not None else 'LOCAL_UNCERTAIN'
    if abs(duration-sh['duration_sec'])>max(.65,sh['duration_sec']*.12):issues.append('Thời lượng thực lệch thời lượng nguồn dự kiến; cần xem lại.')
    muse.notify=notify;muse.check()
    safe_asr={k:v for k,v in report.items() if k not in ('fix01j_review','fix01k_p1','asr_model_paths')}
    if has_audio and (mode=='DOUBLE' or local is None):
        wav,wh=extract_wav(att['path'],folder,att['sha256']);watt=dict(att,sha256=wh)
        ac={'shot_id':sh['id'],'sha256':wh,'source_video_sha256':att['sha256'],'duration_ms':att['duration_ms'],'asr_evidence':safe_asr,'locked_dialogue':lines,'tolerance':{k:cfg[k] for k in ('vi','en')},'direction':ctx['direction']}
        prompt=('FIX01K_P1_AUDIO_V1\nAnalyze the attached WAV itself; do not install models, download or access websites. Do not repeat script as observed audio. Assess actual speech, pronunciation, audible gaps, delivery, singing if required, voice continuity only if evidence supports it. If you cannot hear or inspect a criterion say UNCERTAIN. Audio-only speaker labels are hypotheses until video corroborates. Return JSON shot_id, sha256 (WAV identifier), audio_status PASS|REPAIR|UNCERTAIN, speech_status VERIFIED|UNCERTAIN, meaning_status PRESERVED|CHANGED|UNCERTAIN, speech_evidence OBSERVED_AUDIO|LOCAL_ASR_AGREEMENT|OBSERVED_AND_CORROBORATED|UNCERTAIN, reason, observations [{start_ms,end_ms,observation,confidence:low|medium|high}], speech [{dialogue_id,speaker_id,text,start_ms,end_ms,text_status:EXACT|ACCEPTED_VARIANT,subtitle_vi,subtitle_en}]. Preserve actual timings, do not force planned timings.\n'+a.canonical(ac))
        notify('MUSE AUDIO QC · WAV');audio=ask(muse,wav,prompt,folder,{'shot_id':sh['id'],'sha256':wh,'duration_ms':att['duration_ms'],'audio_status':'UNCERTAIN','speech':[]});save(folder/'audio.json',audio)
        aligned_remote=audio_report(watt,lines,audio,cfg,report)
        audio_state=audio['audio_status'] if aligned_remote is not None or audio['audio_status']!='PASS' else 'UNCERTAIN'
        if aligned_remote is not None:
            aligned=aligned_remote
            if audio.get('speech_evidence')!='OBSERVED_AUDIO':issues.append('Muse WAV dựa vào ASR local/corroboration; chưa xác minh nghe độc lập.')
            if local is None:issues.append('Check 1 không đạt/chưa chắc chắn; Check 2 WAV chấp nhận, cần xem lại.')
        else:
            issues.append('Muse WAV: '+audio_state+' · '+str(audio.get('reason',''))[:500])
            # Local exact alignment is still a usable draft timing, not an independently verified result.
        if cfg['qc_mode']=='DOUBLE' and audio.get('origin')!='LOCAL_CHECK_NOT_COMPLETED' and (aligned_remote is None or local is None):
            # One focused dispute pass, explicitly different instruction, only on a completed report.
            # No fresh submit on UNKNOWN or invalid transport. Remaining ambiguity becomes a note.
            dc=dict(ac,previous_audio_report=audio,local_pass=local is not None)
            dp=('FIX01K_P1_DISPUTE_V1\nRe-examine the WAV in the disputed intervals only. Distinguish ASR errors from genuinely missing or changed words. Use actual audio evidence, do not infer from the script; if no independent listening available mark UNCERTAIN. Same JSON contract as follows: '+prompt.split('Return JSON ',1)[1].split('\n',1)[0]+'\n'+a.canonical(dc))
            notify('MUSE AUDIO DISPUTE');second=ask(muse,wav,dp,folder,{'shot_id':sh['id'],'sha256':wh,'duration_ms':att['duration_ms'],'audio_status':'UNCERTAIN','speech':[]});save(folder/'audio_dispute.json',second)
            retry=audio_report(watt,lines,second,cfg,report)
            if retry is not None:aligned=retry;audio_state='PASS';issues.append('Đã kiểm định bổ sung vì hai nguồn không thống nhất.')
            else:issues.append('Kiểm định bổ sung chưa xác minh đầy đủ; giữ nguồn tốt nhất có sẵn.')
    elif not has_audio and lines:
        audio_state='REPAIR';aligned=None;issues.append('Video không có audio trong khi kịch bản có thoại.')
    elif not has_audio:
        audio_state='NO_AUDIO_EXPECTED'
    vc=dict(ctx,attachment_sha256=att['sha256'],audio_check=audio_state,audio_report=audio,aligned_dialogue=aligned or [],local_audio_evidence=safe_asr)
    prompt=('FIX01K_P1_VIDEO_V1\nInspect actual MP4 with audio, compare locked scene and direction. Audio transcript checks were performed separately; do not run/download ASR or redo text transcription. Check actor identity and speaking order, lip sync, acting, action, continuity, props, camera and pacing. Locked modern props are intentional. Planned dialogue timing is a target, not a mandatory observed time; prefer repair by editing over retake where feasible. Judge artistic suitability, not mechanical mismatch. Return JSON shot_id, sha256, visual_status PASS|REPAIR|UNCERTAIN, speech_status VERIFIED|UNCERTAIN (only actual audiovisual speaker/lipsync evidence, not script echo), observations [{start_ms,end_ms,observation,confidence:low|medium|high}], reason, repair_hint, timeline optional [{start_ms,end_ms,kind,reason}]. Do not claim unavailable observations.\n'+a.canonical(vc))
    notify('MUSE VIDEO QC · MP4');video=ask(muse,att['path'],prompt,folder,{'shot_id':sh['id'],'sha256':att['sha256'],'duration_ms':att['duration_ms'],'visual_status':'UNCERTAIN'});a.validate_shot(att,video);save(folder/'video.json',video)
    if video['visual_status']!='PASS' or (lines and video['speech_status']!='VERIFIED'):
        issues.append('Muse MP4: '+video['visual_status']+' / '+video['speech_status']+' · '+str(video.get('reason',''))[:500])
    if audio_state not in ('PASS','LOCAL_PASS','NO_AUDIO_EXPECTED'):issues.append('Âm thanh chưa đạt xác minh đầy đủ: '+audio_state)
    if aligned is None and lines:issues.append('Không xác minh được timecode lời thoại; giữ nguyên Shot, không tạo phụ đề đoán.')
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during P1 review')
    decision=NOTE if issues else 'PASS'
    # Record legacy assembly eligibility separately from a genuine QC verification result.
    result={k:v for k,v in report.items() if k not in ('fix01j_review','fix01k_p1')}
    result['fix01k_p1']={'version':VERSION,'mode':mode,'decision':decision,'media_hash':att['sha256'],'prompt_hash':ph,'thresholds':{k:cfg[k] for k in ('vi','en')},'local_audio':'PASS' if local is not None else 'UNCERTAIN','audio_check':audio_state,'video_check':video['visual_status'],'issues':issues,'duration_ms':att['duration_ms'],'aligned_dialogue':aligned,'audio_report':audio,'video_report':video,'user_decision':'PENDING' if issues else 'NONE'}
    result['status']='P1_'+decision
    save(folder/'decision.json',result['fix01k_p1']);return result


def current_notes(store,pid):
    rows=[]
    for sh in store.shots(pid):
        if not sh.get('media_path'):continue
        report=dr.report_for(store,pid,sh) or {};r=report.get('fix01k_p1',{})
        if r.get('decision')!=NOTE or r.get('media_hash')!=sh.get('media_hash'):continue
        ep=store.scene(pid,sh['scene_id'])['episode_id'];times=[]
        ref=j.root(store.path.parent,pid)/'edit'/ep/str(store.project(pid)['revision'])/'draft_ref.json'
        if ref.is_file():
            try:
                film=load(ref);offset=0
                for c in film['plan']['clips']:
                    length=c['out_ms']-c['in_ms']
                    if c['shot_id']==sh['id'] and c['sha256']==sh['media_hash']:times.append([offset,offset+length])
                    offset+=length
            except (ValueError,KeyError,TypeError,OSError):times=[]
        rows.append({'shot_id':sh['id'],'scene_id':sh['scene_id'],'episode':ep,'path':sh['media_path'],'sha256':sh['media_hash'],'issues':r['issues'],'duration_ms':r['duration_ms'],'film_ranges_ms_edl':times,'user_decision':r.get('user_decision','PENDING')})
    return rows


def accept_note(store,pid,sid,sha):
    sh=store.shot(pid,sid);r=dr.report_for(store,pid,sh)
    if sh['media_hash']!=sha or not r or r.get('fix01k_p1',{}).get('decision')!=NOTE:raise ValueError('QC note stale')
    r['fix01k_p1']['user_decision']='USER_ACCEPTED';dr.record(store,pid,sid,r)


def accept_notes(store,pid,rows):
    pending=[]
    for n in rows:
        sh=store.shot(pid,n['shot_id']);r=dr.report_for(store,pid,sh)
        if sh['media_hash']!=n['sha256'] or not r or r.get('fix01k_p1',{}).get('decision')!=NOTE:raise ValueError('QC note stale: '+n['shot_id'])
        pending.append(n)
    for n in pending:accept_note(store,pid,n['shot_id'],n['sha256'])


def full_clip(sh,reason):return {'shot_id':sh['shot_id'],'sha256':sh['sha256'],'in_ms':0,'out_ms':sh['duration_ms'],'reason':reason}


def stage_dir(store,pid,sh):
    # Source identity is immutable: a staged take can never silently replace a newer source.
    return j.root(store.path.parent,pid)/'p1_retake'/sh['id']/sh['media_hash']


def stage_state(store,pid,sh):
    p=stage_dir(store,pid,sh)/'receipt.json';return load(p) if p.is_file() else {}


def rank_ready_takes(candidates,source_hash=None,prompt_hash=None):
    """Rank hash-bound READY takes using technical QC evidence only.

    This is an inspection result, not an artistic decision: it never changes the
    active pointer, selects a take, renders, or submits a provider request.
    """
    ranked=[];rejected=[]
    for candidate in candidates or []:
        if not isinstance(candidate,dict):
            rejected.append({'reason':'invalid candidate'});continue
        ident=candidate.get('identity') or {};qc=candidate.get('qc') or {}
        if candidate.get('state')!='READY':
            rejected.append({'key':candidate.get('key',''),'reason':'state is not READY'});continue
        if source_hash is not None and ident.get('source_sha256')!=source_hash:
            rejected.append({'key':candidate.get('key',''),'reason':'source hash mismatch'});continue
        if prompt_hash is not None and ident.get('prompt_hash')!=prompt_hash:
            rejected.append({'key':candidate.get('key',''),'reason':'prompt hash mismatch'});continue
        path=candidate.get('path');digest=candidate.get('sha256')
        try:
            if not path or not digest or file_sha256(path)!=digest:
                raise ValueError('media hash mismatch')
        except (OSError,ValueError):
            rejected.append({'key':candidate.get('key',''),'reason':'media hash mismatch'});continue
        decision=qc.get('decision');video=qc.get('video_check');audio=qc.get('audio_check')
        decision_penalty={'PASS':0,'PASS_WITH_NOTE':1}.get(decision,2)
        video_penalty={'PASS':0,'REPAIR':1,'UNCERTAIN':2}.get(video,2)
        audio_penalty={'PASS':0,'LOCAL_PASS':0,'NO_AUDIO_EXPECTED':0,'UNCERTAIN':1,'REPAIR':2}.get(audio,2)
        issues=qc.get('issues') if isinstance(qc.get('issues'),list) else []
        score=(decision_penalty,video_penalty,audio_penalty,len(issues),str(candidate.get('key','')))
        ranked.append({'key':candidate.get('key',''),'sha256':digest,'path':path,'score':score,'decision':decision,'video_check':video,'audio_check':audio,'issue_count':len(issues),'selection_eligible':True})
    ranked.sort(key=lambda x:x['score'])
    for i,row in enumerate(ranked,1):row['rank']=i
    return {'candidates':ranked,'rejected':rejected,'selection':'USER_DECISION_REQUIRED','note':'Technical QC ranking only; no artistic best-take claim.'}


def best_take_candidates(store,pid,sid):
    """Return a read-only ranking for current-source staged takes."""
    sh=store.shot(pid,sid);source=sh['media_hash'];prompt=dr.sha256(sh['prompt'].encode())
    root=j.root(store.path.parent,pid)/'p1_retake'/sid
    candidates=[]
    for receipt in sorted(root.glob('*/receipt.json')):
        try:candidates.append(load(receipt))
        except (OSError,ValueError):continue
    return rank_ready_takes(candidates,source,prompt)


def retake(store,pid,sid,client,base_model,notify=lambda x:None):
    """Explicit user-selected shot; keep DB and existing movie untouched. Recover by key only."""
    import time
    from . import native
    from .hf16_direction import approved,context_for
    from .hf16_shot_scope import verify_shot_gate
    from .canvas_direct import Plan
    from .providers import verify_response_job
    sh=store.shot(pid,sid);notes=next((n for n in current_notes(store,pid) if n['shot_id']==sid),None)
    if not notes:raise ValueError('Shot không có NOTE hiện hành')
    if dr.unresolved(store,pid,sid):raise ValueError('Job nguồn chưa đối soát; không gửi Take mới')
    if file_sha256(sh['media_path'])!=sh['media_hash']:raise ValueError('Source changed')
    cfg=j.settings(store.path.parent,pid);folder=stage_dir(store,pid,sh);folder.mkdir(parents=True,exist_ok=True);receipt=folder/'receipt.json'
    refs=verify_shot_gate(store,pid,Plan(store,pid),sh,False);planned=approved(store,pid,sh);ctx=context_for(store,pid,sh)
    for ref in refs:
        if file_sha256(ref['local_path'])!=ref['sha256']:raise ValueError('Reference changed')
    identity={'project_id':pid,'shot_id':sid,'source_sha256':sh['media_hash'],'prompt_hash':dr.sha256(sh['prompt'].encode()),'direction_hash':ctx['input_sha256'],'refs':[x['sha256'] for x in refs]}
    old=load(receipt) if receipt.is_file() else None
    if old is not None and old.get('identity')!=identity:raise ValueError('Retake identity changed; no resend')
    if old and old.get('state')=='READY':
        if file_sha256(old['path'])!=old['sha256']:raise ValueError('Staged media changed')
        return old
    if old and old.get('state')=='FAILED':raise ValueError('Take đã báo lỗi xác định; chưa tự gửi Take khác')
    if old is None:
        key='J_'+uuid.uuid4().hex[:12].upper();old={'identity':identity,'key':key,'state':'SUBMIT_PENDING'};save(receipt,old)
        prompt=dr.prompt_for(sh)+'\n\nApproved direction:\n'+planned[1]+'\n\nRetake instruction: address these documented QC issues while preserving all locked dialogue, actors, props and narrative. Do not invent new story.\n'+a.canonical(notes['issues'])
        notify('Gửi Take mới riêng '+sid+' · '+key)
        remote=client.video(prompt,references=[x['local_path'] for x in refs],duration=sh['duration_sec'],size=store.project(pid)['aspect'],allow_unverified_references=True,idempotency_key=key)
    elif old.get('state')=='MEDIA_READY':remote=None
    elif old.get('provider_id'):remote=client.job(old['provider_id'],'video')
    else:remote=client.job_by_key(old['key'],'video')
    if remote is not None:
        provider_id=verify_response_job(remote)
        if old.get('provider_id') not in (None,provider_id):raise ValueError('Retake provider identity mismatch')
        old.update(provider_id=provider_id,state='POLLING');save(receipt,old)
        deadline=time.monotonic()+1500
        while remote['status']=='started':
            if time.monotonic()>=deadline:raise ValueError('Retake chưa có kết quả; bấm Làm lại để đối soát, không gửi trùng')
            notify('Retake '+sid+' · '+provider_id+' · đang chờ Muse');time.sleep(3);remote=client.job(provider_id,'video')
            if verify_response_job(remote)!=provider_id:raise ValueError('Retake provider identity mismatch')
        if remote['status']!='completed':
            old['state']='FAILED' if remote['status']=='failed' else 'UNKNOWN';save(receipt,old);raise ValueError('Retake '+old['state']+'; giữ phim gốc, không gửi trùng')
        asset=next((x['assetId'] for x in remote['result']['assets'] if x['type']=='video'),None)
        if not asset:raise ValueError('Retake thiếu media')
        path=folder/(old['key']+'.mp4');client.download(asset,path,'video');meta=probe_media(path)
        if meta['duration_seconds']<=0:raise ValueError('Invalid retake media')
        old.update(state='MEDIA_READY',path=str(path),sha256=file_sha256(path));save(receipt,old)
    if file_sha256(old['path'])!=old['sha256']:raise ValueError('Staged media changed')
    candidate=dict(sh,media_path=old['path'],media_hash=old['sha256']);notify('ASR local Take mới '+sid)
    local=j.recognize(candidate,base_model,cfg,lambda shot,model:dr.analyze_video(shot,model))
    result=review(store,pid,candidate,local,cfg,a.MuseTransport(client,scope=pid+'/P1_RETAKE/'+old['key']),notify)
    if file_sha256(sh['media_path'])!=sh['media_hash']:raise ValueError('Original source changed')
    old.update(state='READY',qc=result['fix01k_p1']);save(receipt,old);return old


def active_sync(store,pid,ep):
    if not j.ID.fullmatch(ep):raise ValueError('Invalid episode ID')
    p=j.root(store.path.parent,pid)/'p1_sync'/ep/'active.json'
    return load(p) if p.is_file() else None


def sync_journal(store,pid,ep):
    if not j.ID.fullmatch(ep):raise ValueError('Invalid episode ID')
    p=j.root(store.path.parent,pid)/'p1_sync'/ep/'transaction.json'
    return load(p) if p.is_file() else None


def sync_status(store,pid,ep):
    """Read-only UI status for explicit Batch Sync recovery."""
    journal=sync_journal(store,pid,ep);active=active_sync(store,pid,ep)
    if not journal:
        return {'state':'NONE','action':'READY_FOR_EXPLICIT_SYNC','has_active':bool(active)}
    state=journal.get('state')
    if state=='COMMITTED':
        return {'state':'COMMITTED','action':'OPEN_ACTIVE_VERSION','transaction_id':journal.get('transaction_id'),'film_sha256':journal.get('film_sha256')}
    if state=='RENDERED':
        return {'state':'RENDERED','action':'RECOVER_RENDERED_TRANSACTION','transaction_id':journal.get('transaction_id'),'film_sha256':journal.get('film_sha256')}
    if state=='PREPARED':
        return {'state':'PREPARED','action':'REVIEW_INCOMPLETE_TRANSACTION','transaction_id':journal.get('transaction_id')}
    return {'state':str(state or 'UNKNOWN'),'action':'REVIEW_TRANSACTION','transaction_id':journal.get('transaction_id')}


def recover_sync(store,pid,ep):
    """Promote a rendered-but-uncommitted sync after identity/hash checks.

    This is local recovery only: it never renders, mutates shot rows, or submits AI work.
    """
    from . import hf12_director as d
    journal=sync_journal(store,pid,ep)
    if not journal or journal.get('state')!='RENDERED':
        raise ValueError('Không có transaction RENDERED để phục hồi')
    inv=d.inventory(store,pid,ep)
    if journal.get('unified_editorial'):
        inv=d.inventory(store,pid,ep,editorial=True)
    if a.hash_obj(inv)!=journal.get('base_inventory_sha256'):
        raise ValueError('Phim nguồn thay đổi; không phục hồi transaction cũ')
    record=journal.get('record')
    film=(record or {}).get('film') if isinstance(record,dict) else None
    if not isinstance(record,dict) or not isinstance(film,dict):
        raise ValueError('Transaction thiếu bản dựng để phục hồi')
    path=film.get('picture');sha=film.get('sha256')
    if not isinstance(path,str) or not isinstance(sha,str) or not Path(path).is_file() or file_sha256(path)!=sha:
        raise ValueError('Bản dựng transaction thiếu hoặc đổi hash')
    folder=j.root(store.path.parent,pid)/'p1_sync'/ep
    current=active_sync(store,pid,ep)
    if current and current.get('film',{}).get('sha256')!=sha:
        save(folder/('archive_recovery_'+uuid.uuid4().hex+'.json'),current)
    save(Path(path).parent/'draft.json',film)
    save(folder/'active.json',record)
    save(folder/'transaction.json',dict(journal,state='COMMITTED',recovered=True))
    return record


def sync_ready(store,pid,ep,notify=lambda x:None):
    """Only explicit UI action calls this. Render immutable movie version; do not mutate original DB."""
    from . import hf12_director as d,hf15_render as fr
    from .media import burn_subtitles
    inv=d.inventory(store,pid,ep);prior=active_sync(store,pid,ep);journal=sync_journal(store,pid,ep)
    if journal and journal.get('state') in ('PREPARED','RENDERED'):
        raise ValueError('Đồng bộ trước chưa hoàn tất; giữ bản dựng và journal để đối soát, không render lại')
    base_ref=j.root(store.path.parent,pid)/'edit'/ep/str(inv['revision'])/'draft_ref.json'
    base_draft=load(base_ref) if base_ref.is_file() else {}
    unified=bool(prior.get('unified_editorial',False) if prior else base_draft.get('editorial_engine')=='SCRIPT_FIRST_FINAL_EDITOR_V1')
    if unified:inv=d.inventory(store,pid,ep,editorial=True)
    base_hash=a.hash_obj(inv)
    if prior and prior.get('base_inventory_sha256')!=base_hash:raise ValueError('Phim nguồn thay đổi; không đồng bộ nhầm revision')
    previous=prior.get('replacements',{}).copy() if prior else {};selected={};base_rows={x['shot_id']:x for x in inv['shots']}
    for sid,base in base_rows.items():
        sh=store.shot(pid,sid);st=stage_state(store,pid,sh)
        if st.get('state')=='READY' and previous.get(sid,{}).get('key')!=st.get('key'):selected[sid]=st
    if not selected:raise ValueError('Không có Shot mới sẵn sàng để đồng bộ')
    replacements=previous|selected
    for sid,st in replacements.items():
        sh=store.shot(pid,sid)
        if st['identity']['source_sha256']!=sh['media_hash'] or st['identity']['prompt_hash']!=dr.sha256(sh['prompt'].encode()) or file_sha256(st['path'])!=st['sha256']:raise ValueError('Staged identity changed '+sid)
        row=base_rows[sid];row.pop('editorial_protection',None);qc=st['qc'];aligned=qc['aligned_dialogue'];row.update(path=st['path'],sha256=st['sha256'],duration_ms=round(probe_media(st['path'])['duration_seconds']*1000),aligned_dialogue=aligned or [],uncertain_audio=aligned is None)
    # Keep all original EDL intervals for untouched shots. Replacement takes use full source
    # rather than assuming old timecodes apply. Preserve source audio; music mixes are not reused blindly.
    old_plan=None
    if prior:old_plan=prior['film']['plan']
    elif base_ref.is_file():
        x=load(base_ref)
        if x.get('revision')==inv['revision'] and file_sha256(x['picture'])==x['sha256']:old_plan=x['plan']
    clips=[]
    for row in inv['shots']:
        sid=row['shot_id']
        if sid not in selected and old_plan:
            old=[c for c in old_plan['clips'] if c['shot_id']==sid and c['sha256']==row['sha256']]
            if old:clips+=old;continue
        clips.append(full_clip(row,'Explicit replacement/full-source safe edit'))
    inv['p1_best_effort']=True;plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':clips};j.validate_edit(inv,plan)
    import uuid
    tx='SYNC_'+uuid.uuid4().hex[:16].upper();folder=j.root(store.path.parent,pid)/'p1_sync'/ep
    journal={'transaction_id':tx,'state':'PREPARED','project_id':pid,'episode':ep,'revision':inv['revision'],'base_inventory_sha256':base_hash,'selected_keys':sorted(x['key'] for x in selected.values()),'replacements':replacements}
    save(folder/'transaction.json',journal)
    notify('Đồng bộ '+str(len(selected))+' Shot trong một lượt dựng');film=fr.render(store,inv,plan,mode='RANGE')
    if a.hash_obj(d.inventory(store,pid,ep,editorial=True) if unified else d.inventory(store,pid,ep))!=base_hash:raise ValueError('Original inventory changed during sync; new export not promoted')
    film['completion']='COMPLETE_WITH_NOTES';film['warnings']+=['Bản đồng bộ giữ audio nguồn; nhạc nền/Foley phối rời cần phối lại. Chưa Muse QC bản ghép.','Take mới dùng toàn bộ nguồn nếu chưa có EDL riêng; kiểm tra nhịp phim và điểm nối.']
    if any(x['uncertain_audio'] for x in inv['shots']):film['warnings'].append('Có lời thoại chưa xác minh; phụ đề có thể chưa đầy đủ')
    film['burned_subtitles']={}
    if j.settings(store.path.parent,pid)['burn_subtitles']:
        for lang,v in film['subtitles'].items():
            path=burn_subtitles(film['picture'],v['path'],lang);film['burned_subtitles'][lang]={'path':str(path),'sha256':file_sha256(path),'subtitle_sha256':v['sha256']}
    record={'base_inventory_sha256':base_hash,'unified_editorial':unified,'replacements':replacements,'film':film,'applied_keys':[x['key'] for x in replacements.values()]}
    journal.update(state='RENDERED',film_sha256=film['sha256'],film_path=film['picture'],record=record)
    save(folder/'transaction.json',journal)
    if prior:save(folder/('archive_'+uuid.uuid4().hex+'.json'),prior)
    save(Path(film['picture']).parent/'draft.json',film);save(folder/'active.json',record)
    save(folder/'transaction.json',dict(journal,state='COMMITTED'))
    return record
