"""Context-aware QC, no remote ASR installation, evidence-based dialogue tolerance.
Tool validates identity and evidence; the AI makes all artistic judgments.
"""
import time
from pathlib import Path
from . import dialogue_r7 as dr
from .gpt_gateway_link import load

VERSION='FIX01K_CONTEXT_V1'

def contextual_prompt(ctx):
    from .hf15_auto import canonical
    return (VERSION+'\nReview the actual attached video AGAINST the locked screenplay and approved direction. '
        'The independent local ASR reports are technical evidence, not authoritative screenplay. Do not install or download any model, access a website, or run ASR. '
        'Use the existing ASR alternatives and actual audio/visual evidence available to you; report uncertainty honestly. Never copy the screenplay and claim you heard it. '
        'A modern prop specifically locked in a historical/fantasy scene is intentional, not a defect. Respect approved prop positions, action, character identity and camera. '
        'Evaluate meaning, missing or extra speech, speaker, lip sync, acting, pacing and continuity. Do not treat scripted silence, natural breaths or silent action as excess. '
        'Tolerance applies per language across this shot; every locked utterance must survive with the correct speaker, preserved meaning and no missing material content. '
        'Return exactly one JSON object: shot_id, sha256, observations [{start_ms,end_ms,observation,confidence:low|medium|high}], speech_status VERIFIED|UNCERTAIN, visual_status PASS|REPAIR|UNCERTAIN, meaning_status PRESERVED|CHANGED|UNCERTAIN, decision PASS|REPAIR|UNCERTAIN, reason, speech_evidence LOCAL_ASR_AGREEMENT|OBSERVED_AND_CORROBORATED|UNCERTAIN, speech [{dialogue_id,speaker_id,text,start_ms,end_ms,text_status:EXACT|ACCEPTED_VARIANT|UNCERTAIN,subtitle_vi,subtitle_en,words:[{word,start_ms,end_ms}]}]. '
        'For VERIFIED with LOCAL_ASR_AGREEMENT, transcribe actual agreed ASR words and label the source honestly, not as independent hearing. '
        'PASS only if all material criteria are acceptable; mark uncertainty when evidence cannot support that conclusion. No attachment/file, no commands.\n'+canonical(ctx))

def corroborate(lines,obj,asr):
    """Never equate a high text match with verified hearing; require concrete supporting ASR."""
    if obj.get('speech_evidence') not in ('LOCAL_ASR_AGREEMENT','OBSERVED_AND_CORROBORATED'):raise ValueError('Unresolved speech evidence')
    actual=dr.tokens(' '.join(x['text'] for x in obj['speech']))
    if not lines:
        if actual or dr.tokens(asr.get('observed','')):raise ValueError('Unexpected speech')
        return
    reports=asr.get('asr_reports') or [asr];agree=set()
    for x in reports:
        if dr.tokens(x.get('observed',''))==actual and x.get('asr_model'):
            agree.add(x['asr_model'])
    if obj['speech_evidence']=='LOCAL_ASR_AGREEMENT':
        if len(agree)<2:raise ValueError('Two distinct ASR models must corroborate accepted speech')
    elif not agree:raise ValueError('Observed speech not corroborated by independent local ASR')

def live_status(home,pid,busy,stopping,now=None):
    if not pid:return 'Chưa chọn dự án'
    now=time.time() if now is None else now
    try:r=load(Path(home)/'r8'/pid/'run.json')
    except (OSError,ValueError,TypeError):r={}
    if not isinstance(r,dict):r={}
    a=r.get('activity') or {};stage=a.get('stage','');detail=a.get('detail','');target=a.get('target','')
    if busy:
        status='ĐANG DỪNG AN TOÀN' if stopping else 'WORKER CỤC BỘ ĐANG HOẠT ĐỘNG'
    else:status='ĐÃ DỪNG CỤC BỘ · Gateway có thể còn Job từ xa'
    if busy and r.get('status')=='RUNNING':
        age=max(0,int(now-r.get('updated_at',now)));elapsed=max(0,int(now-a.get('started_at',now)))
        return f'{status} | {stage} {target} | {detail} | Công đoạn {elapsed}s · checkpoint {age}s trước (không phải heartbeat thực)'
    return f'{status} | Checkpoint: {r.get("status","chưa có")} | {detail}'
