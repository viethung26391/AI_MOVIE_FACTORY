"""CP04 scoped postproduction: evidence reuse, not a second QC or creative engine.
ASR-derived captions remain drafts; never promote uncertain speech to verified.
"""
from pathlib import Path
import math, wave, subprocess
from . import dialogue_r7 as dr, hf16_fix01l as l, hf16_fix01j as j, hf16_fix01k_p1 as p, hf15_auto as a
from .gpt_gateway_link import load,save
from .media import file_sha256
from .providers import ProviderError
from . import hf16_fix01l_editor as final_editor

CONTRACT='FIX01L_SMART_POST_V1'


def folder_for(store,pid,sh):
    return j.root(store.path.parent,pid)/'qc'/sh['id']/(sh['media_hash']+'_'+dr.sha256(sh['prompt'].encode())[:16])/'smart_post_v1'


def accepted_script(store,pid,sh,lines,write=False):
    """Explicit manual acceptance of content only, bound to exact source and script."""
    path=folder_for(store,pid,sh)/'user_content.json'
    identity={'media_hash':sh['media_hash'],'prompt_hash':dr.sha256(sh['prompt'].encode()),'lines_hash':a.hash_obj(lines),'decision':'USER_ACCEPTED_CONTENT_ONLY'}
    if file_sha256(sh['media_path'])!=identity['media_hash']:raise ValueError('Source changed')
    if write:
        path.parent.mkdir(parents=True,exist_ok=True);save(path,identity)
    return path.is_file() and load(path)==identity


def evidence(lines,report,duration_ms,accepted=False):
    """Strict positional mapping only when two independent model outputs agree token-for-token,
    and the locked sequence differs by substitutions only. All observed timing candidates
    (including low confidence alternatives) are protected; ambiguous caption timing is NOTE.
    No timing inference from planned screenplay. No deletion/insertion guessing.
    """
    models={}
    for rr in report.get('asr_reports',[]):
        name=rr.get('asr_model')
        if not name or not report.get('media_hash') or not report.get('prompt_hash') or rr.get('media_hash')!=report['media_hash'] or rr.get('prompt_hash')!=report['prompt_hash']:continue
        words=l._words(rr,duration_ms)
        if words and [x[0] for x in words]==dr.tokens(rr.get('observed','')):models[name]=words
    base={'model_words':{k:[{'text':t,'start_ms':s,'end_ms':e,'confidence':v} for t,s,e,v in ws] for k,ws in models.items()},'complete_timing_candidates':False,'protected_intervals':[],'caption_rows':[],'notes':[]}
    if len(models)<2 or not lines:return base
    seqs=list(models.values());actual=[w[0] for w in seqs[0]];expected=[t for line in lines for t in dr.tokens(line['text'])]
    if any([w[0] for w in ws]!=actual for ws in seqs) or len(actual)!=len(expected) or not actual:return base
    # Restrict substitutions: no arbitrary forced positional alignment on unrelated text.
    from difflib import SequenceMatcher
    if any(tag not in ('equal','replace') or (i2-i1)!=(j2-j1) for tag,i1,i2,j1,j2 in SequenceMatcher(None,expected,actual,autojunk=False).get_opcodes()):return base
    if sum(x!=y for x,y in zip(actual,expected))/len(actual)>.25:return base
    selected=[];uncertain=[]
    for i,t in enumerate(actual):
        candidates=[ws[i] for ws in seqs]
        starts=[w[1] for w in candidates];ends=[w[2] for w in candidates]
        if max(starts)-min(starts)<=400 and max(ends)-min(ends)<=400 and min(w[3] for w in candidates)>=.65:
            selected.append((min(starts),max(ends)))
        else:
            ranked=sorted(candidates,key=lambda w:w[3],reverse=True)
            # For conflicting timings, only select a clearly higher-confidence candidate for draft caption.
            # Both timings are still protected; no independent acoustic/speaker verification claimed.
            if ranked[0][3]<.8 or any(w[3]>.65 and (abs(w[1]-ranked[0][1])>400 or abs(w[2]-ranked[0][2])>400) for w in ranked[1:]):return base
            selected.append((ranked[0][1],ranked[0][2]));uncertain.append(t)
    if any(b>c for (_,b),(c,_) in zip(selected,selected[1:])):
        # Nearby models can overlap adjacent word boundaries, but not reverse time order.
        if any(c<a or d<b for (a,b),(c,d) in zip(selected,selected[1:])):return base
    pos=0;rows=[];prev=0
    for line in lines:
        toks=dr.tokens(line['text']);n=len(toks)
        if not n:return base
        start,end=selected[pos][0],selected[pos+n-1][1]
        if not prev<=start<end<=duration_ms:return base
        words=actual[pos:pos+n];same=words==toks;lang=line.get('language','').split('-')[0]
        row=dict(line,start_ms=start,end_ms=end,evidence='USER_ACCEPTED_CONTENT_LOCAL_TIMING_DRAFT' if accepted else 'LOCAL_CONSENSUS_TIMING_DRAFT',partial_text=False,observed_text=' '.join(words),timing_verified=False)
        if not same and not accepted:
            row.update(text=' '.join(words),subtitle_vi=' '.join(words) if lang=='vi' else '',subtitle_en=' '.join(words) if lang=='en' else '')
        rows.append(row);prev=end;pos+=n
    base.update(complete_timing_candidates=True,caption_rows=rows,protected_intervals=sorted({(w[1],w[2]) for ws in seqs for w in ws}),notes=['Timecode dự thảo từ ASR; không phải xác minh độc lập.']+(['Nội dung kịch bản do người dùng chấp nhận, không phải ASR xác minh.'] if accepted else ['Phụ đề dùng nội dung hai ASR đồng thuận, không tự sửa theo kịch bản.'] if actual!=expected else [])+(['Timecode mâu thuẫn: '+', '.join(uncertain)+'; bảo vệ mọi vùng ứng viên.'] if uncertain else []))
    return base


def activity(wav):
    """Actual 100ms PCM RMS/peak; activity only, never a speech detector."""
    try:
        import numpy as np
        with wave.open(str(wav),'rb') as f:
            if f.getsampwidth()!=2 or f.getnframes()>f.getframerate()*120:return []
            rate=f.getframerate();ch=f.getnchannels();data=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype('float64').reshape(-1,ch)/32768
        step=max(1,rate//10);out=[]
        for i in range(0,len(data),step):
            block=data[i:i+step];rms=float(np.sqrt(np.mean(block**2)));peak=float(np.max(np.abs(block)))
            out.append({'start_ms':round(i*1000/rate),'end_ms':round(min(i+step,len(data))*1000/rate),'rms_dbfs':round(20*math.log10(max(rms,1e-8)),1),'peak_dbfs':round(20*math.log10(max(peak,1e-8)),1)})
        return out
    except (OSError,ValueError,ImportError,wave.Error,EOFError):return []


def reuse(store,pid,sh,report,cfg,muse,notify,att,lines,ctx,base):
    """Only for a prior completed CP03 review with matching context/source. One new editorial
    request; reuse existing WAV/MP4 reports. Cached request identity is stable across reruns.
    """
    old=base/'scoped_v2';stamp=old/'fix01l_contract.json';decision=old/'decision.json'
    if not stamp.is_file() or not decision.is_file():return None
    ident=load(stamp);prior=load(decision);ph=dr.sha256(sh['prompt'].encode())
    expected={'shot_id':sh['id'],'sha256':att['sha256'],'prompt_hash':ph,'context_hash':a.hash_obj(ctx),'mode':cfg['qc_mode'],'contract':'FIX01L_SCOPED_QC_V2'}
    if ident!=expected or prior.get('media_hash')!=att['sha256'] or prior.get('prompt_hash')!=ph:return None
    video=prior.get('video_report') or {};audio=prior.get('audio_report') or {}
    if video.get('origin')=='LOCAL_CHECK_NOT_COMPLETED' or not (old/'video.json').is_file() or load(old/'video.json')!=video:return None
    a.validate_shot(att,video)
    # No fresh paid analysis if a prior receipt is active, unknown, restricted or conflicting.
    import re
    for f in old.glob('*.json'):
        if not re.fullmatch('[a-f0-9]{64}',f.stem):continue
        receipt=load(f)
        if receipt.get('id')!=f.stem or receipt.get('state')!='COMPLETED':raise ProviderError('Scoped QC receipt not completed; preserve source, no new editorial request')
    folder=folder_for(store,pid,sh);folder.mkdir(parents=True,exist_ok=True)
    accepted=accepted_script(store,pid,sh,lines)
    ev=evidence(lines,report,att['duration_ms'],accepted)
    if not lines and not j.probe_media(att['path'])['has_audio']:
        ev['verified_no_audio_stream']=True
    wav=None;wh=None
    try:wav,wh=p.extract_wav(att['path'],old,att['sha256'])
    except Exception as ex:
        if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed') from ex
    if audio and ((wh is not None and audio.get('sha256')!=wh) or not (old/'audio.json').is_file() or load(old/'audio.json')!=audio):raise ProviderError('Stored WAV report identity mismatch; retain prior source, no new analysis')
    local=prior.get('aligned_dialogue');rows=local if local is not None else ev['caption_rows'] or prior.get('partial_dialogue',[])
    pitch=l.pitch_evidence(wav,rows,l.voice_targets(store,pid,sh)) if wav else {'status':'UNAVAILABLE','rows':[]}
    save(folder/'pitch.json',pitch)
    # Keep remote context deterministic, excluding optional installed pitch version and user caption approval.
    # User approval changes subtitles, not editorial evidence or request identity.
    editor_ev={k:v for k,v in ev.items() if k not in ('caption_rows','notes')}
    payload=dict(ctx,attachment_sha256=att['sha256'],prior_video_qc=video,prior_audio_qc=audio,local_actual_timing=editor_ev,audio_activity_100ms=activity(wav) if wav else [])
    from .film_skill_recipe import review_reference_for_project
    ref=review_reference_for_project(store,pid,'EVIDENCE_EDITOR')
    if ref is not None:payload['ufs_editor_reference']=ref
    # New policy identity forces a fresh editorial decision, never reuses CP05 EDL.
    try:tech=final_editor.technical(att,ev,local if local is not None else rows)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError,subprocess.SubprocessError) as ex:raise ProviderError("Frame evidence unavailable; retain source: "+str(ex)[:200]) from ex
    key=a.hash_obj({'contract':CONTRACT,'policy':final_editor.POLICY,'rules':final_editor.RULES,'schema':final_editor.SCHEMA,'payload':payload,'technical':tech});result_file=folder/(key+'_editor.json')
    previous=folder/'evidence.json'
    if previous.is_file() and load(previous).get('request_key')!=key:
        for receipt_path in folder.glob('*.json'):
            if re.fullmatch('[a-f0-9]{64}',receipt_path.stem) and load(receipt_path).get('state')!='COMPLETED':raise ProviderError('Prior editorial job unresolved; no new request')
    request_journal={'state':'EDITOR_REQUEST_PENDING','contract':CONTRACT,'policy_version':final_editor.POLICY,'request_key':key,'source_sha256':att['sha256'],'prompt_hash':ph,'payload_hash':a.hash_obj(payload)}
    save(folder/'editor_request.json',request_journal)
    save(folder/'evidence.json',{'contract':CONTRACT,'request_key':key,'evidence':ev,'source_sha256':att['sha256'],'prompt_hash':ph,'audio_activity_100ms':payload['audio_activity_100ms'],'technical':tech,'policy_version':final_editor.POLICY})
    issues=list(prior.get('issues',[]))+ev['notes'];editor=None
    try:
        # Revalidate cached rounds through the same policy. No legacy JSON promoted.
        editor=final_editor.decide(att,payload,folder,muse,notify,tech,key,rows)
        editor=dict(editor,editor_request_key=key,source_sha256=att['sha256'],prompt_hash=ph)
        save(result_file,editor)
        save(folder/'editor_request.json',dict(request_journal,state='EDITOR_RESULT_WRITTEN',result_file=str(result_file)))
        issues.extend(editor.get('notes',[]))
        if not any(x['kind'] in j.CUT for x in editor['timeline']):issues.append('Muse không chỉ định vùng dư; giữ nguồn, không ép rút thời lượng.')
    except (ProviderError,ValueError,KeyError,TypeError) as ex:
        if getattr(muse,'stop',None) is not None and muse.stop.is_set():raise
        editor=None;issues.append('Chỉ đạo hậu kỳ chưa hợp lệ/khả dụng; giữ nguồn: '+str(ex)[:250])
    if pitch['status']!='MEASURED':issues.append('Hz chưa đo được: '+str(pitch.get('reason',pitch['status'])))
    for x in pitch['rows']:
        if x.get('outside_design_range'):issues.append('F0 '+str(x.get('speaker_char_id'))+' '+str(x['median_hz'])+' Hz ngoài khoảng thiết kế; NOTE, không FAIL.')
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during postproduction')
    qc=dict(prior,decision=p.NOTE,issues=list(dict.fromkeys(issues)),contract=CONTRACT,editor_policy=final_editor.POLICY,editor_report=editor,editor_evidence=ev,editor_request_key=key,pitch=pitch,user_decision='PENDING')
    # Keep original independent QC and its alignment untouched. Draft captions separately.
    result=dict(report,fix01k_p1=qc,status='P1_'+p.NOTE);result.pop('scoped_qc_note',None);save(folder/'decision.json',qc);return result
