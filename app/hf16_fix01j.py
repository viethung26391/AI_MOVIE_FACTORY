"""FIX01J P0: opt-in dialogue tolerance, local model routing, real Muse media review,
full-timeline edit decisions. No GPT, no destructive edits, no automatic resend.
"""
from __future__ import annotations
import json, re, math, unicodedata
from pathlib import Path
from . import dialogue_r7 as dr
from .media import file_sha256, probe_media
from .gpt_gateway_link import save, load

DEFAULT={'enabled':False,'vi':15,'en':10,'pace':4,'dialogue_density':70,'vi_model':'','en_model':'','cross_model':'','auto_muse_qc':True,'shot_expansion':True,'burn_subtitles':True,'qc_mode':'DOUBLE','unattended':True,'cp07_auto_music_preview':False}
KEEP={'SCRIPTED_SILENCE','DRAMATIC_PAUSE','ACTION','NATURAL_PAUSE','SPEECH','ESSENTIAL_VISUAL','UNCERTAIN'}
CUT={'EXCESS_SILENCE','UNSCRIPTED_DEAD_AIR','EXCESS_ACTION'}
ID=re.compile(r'[A-Za-z0-9_-]{1,120}\Z')
def root(home,pid):
    if not ID.fullmatch(pid):raise ValueError('Invalid project ID')
    return Path(home)/'fix01j'/pid

def settings(home,pid):
    p=root(home,pid)/'settings.json'; raw=load(p) if p.is_file() else {}
    if not isinstance(raw,dict):raise ValueError('Invalid FIX01J settings')
    out=DEFAULT|{k:v for k,v in raw.items() if k in DEFAULT}
    for k,lo,hi in [('vi',0,50),('en',0,50),('pace',1,5),('dialogue_density',0,100)]:
        if type(out[k]) is not int or not lo<=out[k]<=hi:raise ValueError('Invalid setting: '+k)
    for k in ('enabled','auto_muse_qc','shot_expansion','burn_subtitles','unattended','cp07_auto_music_preview'):
        if type(out[k]) is not bool:raise ValueError('Invalid setting: '+k)
    for k in ('vi_model','en_model','cross_model'):
        if not isinstance(out[k],str):raise ValueError('Invalid model path')
    if out['qc_mode'] not in ('DOUBLE','SMART'):raise ValueError('Invalid QC mode')
    return out

def configure(home,pid,values):
    p=root(home,pid)/'settings.json'; old=settings(home,pid); new=old|values
    # Validate before committing. No settings on locked screenplay are rewritten.
    for k,lo,hi in [('vi',0,50),('en',0,50),('pace',1,5),('dialogue_density',0,100)]:
        if type(new[k]) is not int or not lo<=new[k]<=hi:raise ValueError('Invalid setting: '+k)
    for k in ('vi_model','en_model','cross_model'):
        if not isinstance(new[k],str):raise ValueError('Invalid model path')
    for k in ('enabled','auto_muse_qc','shot_expansion','burn_subtitles','unattended','cp07_auto_music_preview'):
        if type(new[k]) is not bool:raise ValueError('Invalid setting: '+k)
    if new['qc_mode'] not in ('DOUBLE','SMART'):raise ValueError('Invalid QC mode')
    save(p,{k:new[k] for k in DEFAULT});return new

def distance(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):nxt.append(min(row[j]+1,nxt[-1]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]

def metrics(expected,observed):
    a,b=dr.tokens(expected),dr.tokens(observed)
    # Vietnamese whitespace units are syllables/word-like units, not linguistic word segmentation.
    chars=lambda t:''.join(dr.tokens(unicodedata.normalize('NFC',t)))
    ca,cb=chars(expected),chars(observed)
    return {'reference_units':len(a),'edits':distance(a,b),'wer_percent':100*distance(a,b)/max(1,len(a)), 'cer_percent':100*distance(ca,cb)/max(1,len(ca))}

def select_models(sh,base,config):
    lines=dr.locked(sh);lang=lines[0]['language'].split('-')[0] if lines else ''
    models=Path(__file__).resolve().parents[1]/'models'
    preferred=models/('phowhisper-large-ct2' if lang=='vi' else 'faster-whisper-large-v3')
    primary=config.get(lang+'_model') or (str(preferred) if lang in ('vi','en') and (preferred/'model.bin').is_file() else base)
    other=models/('faster-whisper-large-v3' if lang=='vi' else 'phowhisper-large-ct2')
    cross=config.get('cross_model') or (str(other) if lang=='vi' and (other/'model.bin').is_file() else base)
    def checked(p):
        if not p or not (Path(p)/'model.bin').is_file():raise ValueError('ASR model CT2 chưa cài: '+str(p))
        return str(Path(p).resolve())
    primary=checked(primary);cross=checked(cross) if cross and Path(cross).resolve()!=Path(primary).resolve() else ''
    return primary,cross

def recognize(sh,base,config,run):
    if not probe_media(sh['media_path'])['has_audio']:
        return dict(run(sh,base),fix01j_asr=True,asr_model_paths=[],asr_reports=[],metrics=metrics(' '.join(x['text'] for x in dr.locked(sh)),''))
    primary,cross=select_models(sh,base,config)
    a=run(sh,primary);a=dict(a,asr_model=Path(primary).name,fix01j_asr=True)
    reports=[a.copy()]
    if cross and (a.get('flags') or a.get('asr_uncertain')):
        b=dict(run(sh,cross),asr_model=Path(cross).name,fix01j_asr=True);reports.append(b.copy())
        # Exact evidence outranks a difference; do not choose by blindly maximizing similarity.
        if not b.get('flags') and not b.get('asr_uncertain'):a=b
        elif dr.tokens(a['observed'])!=dr.tokens(b['observed']):a['asr_uncertain']=True
    a['asr_reports']=reports;a['asr_model_paths']=[primary,cross];a['metrics']=metrics(a['expected'],a['observed']);return a

def attachment(path,shot_id,expected_hash=None):
    p=Path(path);h=file_sha256(p)
    if expected_hash and h!=expected_hash:raise ValueError('Media hash changed')
    ms=round(probe_media(p)['duration_seconds']*1000)
    if ms<=0 or not ID.fullmatch(shot_id):raise ValueError('Invalid media identity')
    return {'shot_id':shot_id,'sha256':h,'duration_ms':ms,'path':str(p)}

def analyze_attachment(muse,path,folder,shot_id='LAB_MP4',expected_hash=None,notify=lambda _:None):
    from . import hf15_auto as a
    sh=attachment(path,shot_id,expected_hash);inv={'project_id':'LAB','revision':0}
    muse.notify=notify;muse.check();text,_=muse.run(sh['path'],a.shot_prompt(inv,sh,sh['sha256']),'ANALYSIS',folder)
    obj=a.parse_json(text);a.validate_shot(sh,obj)
    if not isinstance(obj.get('speech'),list):raise ValueError('Missing observed speech')
    for x in obj['speech']:
        if not isinstance(x,dict) or not isinstance(x.get('text'),str) or type(x.get('start_ms')) is not int or type(x.get('end_ms')) is not int or not 0<=x['start_ms']<x['end_ms']<=sh['duration_ms']:raise ValueError('Invalid observed speech')
    save(Path(folder)/'independent.json',obj);return obj

def approved_lines(store,pid,sh):
    sc=store.scene(pid,sh['scene_id']); ds={d['dialogue_id']:d for d in json.loads(sc['dialogues'])}
    result=[]
    for d in dr.locked(sh):
        x=ds[d['dialogue_id']]
        if x['text']!=d['text'] or not x.get('speaker_char_id'):raise ValueError('Dialogue identity mismatch')
        result.append(dict(x))
    return result

def validate_review(sh,lines,obj,config,asr):
    """Gate AI findings against media/line identity and measured tolerance; never infer artistic correctness."""
    from .hf15_auto import validate_shot
    validate_shot(sh,obj)
    if obj['visual_status']!='PASS' or obj['speech_status']!='VERIFIED' or obj.get('meaning_status')!='PRESERVED' or obj.get('decision')!='PASS':raise ValueError('MUSE_REVIEW_REQUIRED: '+str(obj.get('decision','UNCERTAIN')))
    observed=obj.get('speech');out=[];prev=0;totals={}
    if not isinstance(observed,list) or len(observed)!=len(lines):raise ValueError('Missing or extra dialogue turn')
    for line,row in zip(lines,observed):
        if not isinstance(row,dict) or row.get('dialogue_id')!=line['dialogue_id'] or row.get('speaker_id')!=line['speaker_char_id']:raise ValueError('Dialogue/speaker mismatch')
        a,b=row.get('start_ms'),row.get('end_ms');text=row.get('text');status=row.get('text_status')
        if type(a) is not int or type(b) is not int or not prev<=a<b<=sh['duration_ms'] or not isinstance(text,str) or not dr.tokens(text):raise ValueError('Invalid speech timing/text')
        if status not in ('EXACT','ACCEPTED_VARIANT'):raise ValueError('Unresolved speech')
        m=metrics(line['text'],text);lang=line['language'].split('-')[0]
        if status=='EXACT' and m['edits']!=0:raise ValueError('EXACT but transcript differs')
        units,edits=totals.get(lang,(0,0));totals[lang]=(units+m['reference_units'],edits+m['edits'])
        # A short line's single-word mismatch is not a hard veto by itself. AI must
        # attest preserved meaning AND retain every locked speaker/turn.
        if status=='ACCEPTED_VARIANT' and not dr.tokens(text):raise ValueError('Missing dialogue')
        result=dict(line,start_ms=a,end_ms=b)
        words=row.get('words')
        if isinstance(words,list) and words and all(isinstance(w,dict) and isinstance(w.get('word'),str) and type(w.get('start_ms')) is int and type(w.get('end_ms')) is int and a<=w['start_ms']<w['end_ms']<=b for w in words):
            if dr.tokens(' '.join(w['word'] for w in words))==dr.tokens(text) and all(x['end_ms']<=y['start_ms'] for x,y in zip(words,words[1:])):
                # Optional word timestamps only become usable if independently corroborated
                # by ASR below; otherwise protect the whole utterance.
                result['muse_words']=words
        if status=='ACCEPTED_VARIANT':
            # Use the actual spoken words, never silently rewrite the original locked screenplay.
            result['text']=text;result['subtitle_'+lang]=text
            other='en' if lang=='vi' else 'vi';translation=row.get('subtitle_'+other)
            if not isinstance(translation,str) or not translation.strip():result.pop('subtitle_'+other,None)
            else:result['subtitle_'+other]=translation
        out.append(result);prev=b
    for lang,(units,edits) in totals.items():
        if 100*edits/max(1,units)>config[lang]+1e-9:raise ValueError('Confirmed shot variant exceeds tolerance '+lang)
    # If the model claims silence although ASR found speech, or no audio for locked words, don't bypass the conflict.
    if (not lines and dr.tokens(asr.get('observed',''))) or 'NO_AUDIO' in asr.get('flags',[]) and lines:raise ValueError('Audio evidence conflict')
    return out

def review_shot(store,pid,sh,asr,config,muse,notify=lambda _:None):
    from . import hf15_auto as a
    from .hf16_direction import approved,context_for
    att=attachment(sh['media_path'],sh['id'],sh['media_hash']);lines=approved_lines(store,pid,sh)
    ph=dr.sha256(sh['prompt'].encode());folder=root(store.path.parent,pid)/'qc'/sh['id']/(att['sha256']+'_'+ph[:16]);folder.mkdir(parents=True,exist_ok=True)
    # FIX01K: local ASR is independent of the script. Do not ask the remote agent
    # to install or run a second ASR by default. The contextual request is a NEW
    # task, not a replay of the legacy blind observation (which may be UNKNOWN).
    from .hf16_fix01k import contextual_prompt,corroborate
    asr={k:v for k,v in asr.items() if k!='fix01j_review'}
    safe_asr={k:v for k,v in asr.items() if k!='asr_model_paths'}
    ctx={'attachment_sha256':att['sha256'],'shot':{k:att[k] for k in ('shot_id','duration_ms')},'locked_dialogue':lines,'asr':safe_asr,'tolerance':{k:config[k] for k in ('vi','en')},'script':store.scene(pid,sh['scene_id'])['script'],'planned_prompt':sh['prompt']}
    try:
        ctx['approved_direction']=approved(store,pid,sh)[0]
        original=context_for(store,pid,sh)
        ctx['locked_context']={k:original[k] for k in ('actors','environment','scene_title','original_direction','previous_planned') if k in original}
    except (ValueError,KeyError):raise ValueError('FIX01K requires approved direction for contextual QC') from None
    prior=folder/'independent.json'
    if prior.is_file():
        first=load(prior);a.validate_shot(att,first);ctx['prior_observation_only']=first
    prompt=contextual_prompt(ctx)
    muse.notify=notify;muse.check();text,_=muse.run(att['path'],prompt,'ANALYSIS',folder);obj=a.parse_json(text);save(folder/'review.json',obj)
    aligned=validate_review(att,lines,obj,config,asr)
    corroborate(lines,obj,asr)
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during review')
    # Word-level protection requires agreement with local observed word timestamps.
    for line in aligned:
        words=line.pop('muse_words',None)
        if words:
            aw=[w for seg in asr.get('segments',[]) for w in seg.get('words',[]) if round(w['start']*1000)>=line['start_ms']-200 and round(w['end']*1000)<=line['end_ms']+200]
            if len(aw)==len(words) and all(dr.tokens(x['word'])==dr.tokens(y['word']) and abs(round(x['start']*1000)-y['start_ms'])<=150 and abs(round(x['end']*1000)-y['end_ms'])<=150 for x,y in zip(aw,words)):
                spans=[{'start_ms':max(line['start_ms'],min(round(x['start']*1000),y['start_ms'])),'end_ms':min(line['end_ms'],max(round(x['end']*1000),y['end_ms']))} for x,y in zip(aw,words)]
                if all(x['start_ms']<x['end_ms'] for x in spans) and all(x['end_ms']<=y['start_ms'] for x,y in zip(spans,spans[1:])):line['protected_words']=spans
    return dict(asr,fix01j_review={'status':'PASS','review_version':'FIX01K_CONTEXT_V1','media_hash':att['sha256'],'prompt_hash':ph,'thresholds':{k:config[k] for k in ('vi','en')},'reason':obj.get('reason',''),'aligned_dialogues':aligned,'muse_speech':obj['speech']},flags=asr.get('flags',[]),status='MUSE_REVIEW_PASS')

def review_alignment(lines,report,duration):
    p1=report.get('fix01k_p1') if report else None
    if p1 and p1.get('media_hash')==report.get('media_hash') and p1.get('prompt_hash')==report.get('prompt_hash'):
        if p1.get('aligned_dialogue') is None:raise ValueError('P1: timing chưa xác minh')
        rev={'status':'PASS','media_hash':p1['media_hash'],'prompt_hash':p1['prompt_hash'],'aligned_dialogues':p1['aligned_dialogue']}
    else:rev=report.get('fix01j_review') if report else None
    if not rev or rev.get('status')!='PASS' or rev.get('media_hash')!=report.get('media_hash') or rev.get('prompt_hash')!=report.get('prompt_hash'):return None
    rows=rev.get('aligned_dialogues');prev=0
    if not isinstance(rows,list) or len(rows)!=len(lines):raise ValueError('Invalid reviewed subtitle list')
    for d,x in zip(lines,rows):
        if d['dialogue_id']!=x.get('dialogue_id') or type(x.get('start_ms')) is not int or type(x.get('end_ms')) is not int or not prev<=x['start_ms']<x['end_ms']<=round(duration*1000):raise ValueError('Invalid reviewed subtitle timing')
        prev=x['end_ms']
    return rows

def partition(sh,obj):
    """Muse classifies every interval. Tool only validates structure and protected audio overlap."""
    if obj.get('shot_id')!=sh['shot_id'] or obj.get('sha256')!=sh['sha256']:raise ValueError('Edit source mismatch')
    rows=obj.get('timeline');prev=0;clips=[]
    if not isinstance(rows,list) or not 1<=len(rows)<=100:raise ValueError('Missing full timeline')
    for r in rows:
        a,b,k=r.get('start_ms'),r.get('end_ms'),r.get('kind')
        if type(a) is not int or type(b) is not int or a!=prev or not a<b<=sh['duration_ms'] or k not in KEEP|CUT or not isinstance(r.get('reason'),str) or not r['reason'].strip():raise ValueError('Invalid timeline interval')
        if k in KEEP:
            if clips and clips[-1]['out_ms']==a:clips[-1]['out_ms']=b;clips[-1]['reason']+='; '+r['reason']
            else:clips.append({'shot_id':sh['shot_id'],'sha256':sh['sha256'],'in_ms':a,'out_ms':b,'reason':r['reason']})
        prev=b
    if prev!=sh['duration_ms'] or not clips:raise ValueError('Timeline incomplete or empty')
    return clips

def speech_intervals(line):
    a,b=line['start_ms'],line['end_ms'];words=line.get('protected_words')
    if not words:return [(a,b)]
    spans=[(x['start_ms'],x['end_ms']) for x in words]
    if any(type(x) is not int or type(y) is not int or not a<=x<y<=b for x,y in spans) or any(x[1]>y[0] for x,y in zip(spans,spans[1:])):raise ValueError('Invalid protected words')
    return spans

def editorial_spans(sh):
    """CP04 protection is evidence, not a verified speech result. Reject malformed intervals."""
    ev=sh.get('editorial_protection')
    if not ev:return []
    if ev.get('contract')!='FIX01L_SMART_POST_V1' or ev.get('sha256')!=sh['sha256']:raise ValueError('Editorial protection identity mismatch')
    spans=ev.get('protected_intervals')
    if not isinstance(spans,list) or not spans or len(spans)>10000:raise ValueError('Missing protected timing candidates')
    out=[]
    for x in spans:
        if not isinstance(x,(tuple,list)) or len(x)!=2 or any(type(v) is not int for v in x) or not 0<=x[0]<x[1]<=sh['duration_ms']:raise ValueError('Invalid protected timing candidate')
        out.append(tuple(x))
    return out

def validate_edit(inv,plan,frame_offsets=None):
    for k in ('schema','project_id','episode','revision'):
        if plan.get(k)!=inv[k]:raise ValueError('Edit identity mismatch '+k)
    shots=inv['shots'];by={s['shot_id']:s for s in shots};order={s['shot_id']:i for i,s in enumerate(shots)};last=-1;last_end=0;used={};total=0;subs=[];result=[]
    if not isinstance(plan.get('clips'),list) or not 1<=len(plan['clips'])<=20000:raise ValueError('EDL: tối đa 20000 đoạn; chia tập nếu vượt')
    for ix,c in enumerate(plan['clips']):
        sid=c.get('shot_id');s=by.get(sid)
        if not s or c.get('sha256')!=s['sha256']:raise ValueError('Clip identity mismatch')
        a,b=c.get('in_ms'),c.get('out_ms');i=order[sid]
        if type(a) is not int or type(b) is not int or not 0<=a<b<=s['duration_ms'] or i<last or (i==last and a<last_end) or not str(c.get('reason','')).strip():raise ValueError('Invalid multi-segment EDL')
        if s['uncertain_audio'] and (a!=0 or b!=s['duration_ms']) and not (inv.get('p1_best_effort') and editorial_spans(s)):raise ValueError('Uncertain speech: cannot cut '+sid)
        offset=frame_offsets[ix] if frame_offsets is not None else total
        used.setdefault(sid,[]).append((a,b,offset));last=i;last_end=b
        total+=b-a;result.append({'path':s['path'],'in':a/1000,'out':b/1000,'sha256':s['sha256']})
    for s in shots:
        ranges=used.get(s['shot_id'],[])
        if not ranges:raise ValueError('Cannot omit entire source shot in P0')
        for x,y in editorial_spans(s):
            if not any(a<=max(0,x-120) and b>=min(s['duration_ms'],y+120) for a,b,_ in ranges):raise ValueError('Cut touches protected ASR timing candidate')
        if s['locked_dialogue'] and len(s['aligned_dialogue'])!=len(s['locked_dialogue']):
            if not (inv.get('p1_best_effort') and s['uncertain_audio'] and all(x.get('evidence')=='LOCAL_CROSS_ASR_DRAFT' for x in s['aligned_dialogue'])):raise ValueError('Subtitle/speech alignment unresolved')
        for line in s['aligned_dialogue']:
            mapped=[]
            for x,y in speech_intervals(line):
                match=next(((a,b,o) for a,b,o in ranges if a<=max(0,x-120) and b>=min(s['duration_ms'],y+120)),None)
                if match is None:raise ValueError('Cut touches protected dialogue')
                a,b,o=match;mapped.append((o+x-a,o+y-a))
            subs.append(dict(line,start_ms=mapped[0][0],end_ms=mapped[-1][1]))
    from .cp07_smart_duration import enforce_edit
    if 'smart_duration_policy' in inv:enforce_edit(inv,total)
    elif not inv.get('p1_best_effort') and not inv['target_ms']<=total<=inv['target_ms']*2:raise ValueError(f'Duration {total}ms outside final range; revise EDL or produce additional footage')
    if inv.get('part_targets'):raise ValueError('Legacy locked part budgets require existing editor')
    return result,subs,total

def auto_edit(store,pid,ep,muse,notify=lambda _:None,*,unified=False,shot_reviews=None,post_endpoint=None):
    from . import hf12_director as d,hf15_auto as a,hf15_render as fr
    if post_endpoint is not None:
        from .cp07_cp06_review import check_endpoint
        check_endpoint(post_endpoint,store.path.parent,pid)
        if not unified:raise ValueError('CP07_POST_REQUIRES_SCRIPT_FIRST')
    inv=d.inventory(store,pid,ep,editorial=unified);cfg=settings(store.path.parent,pid);best=cfg['enabled'] and cfg['unattended'];warnings=[];folder=root(store.path.parent,pid)/'edit'/ep/str(inv['revision']);folder.mkdir(parents=True,exist_ok=True);muse.notify=notify;clips=[]
    from .providers import ProviderError
    # Capture before render/review. The binding is advisory metadata only;
    # a failed capture never interrupts the existing production workflow.
    episode_capture=None
    if unified:
        from .cp07_episode_binding import capture
        try:episode_capture=capture(store.path,pid,ep,inv['revision'])
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            pass
    qc_available=True
    try:muse.check()
    except ProviderError as ex:
        if not best:raise
        qc_available=False;warnings.append('Muse unavailable; preserve source and render with NOTE: '+str(ex)[:250])
    if unified:
        from .hf16_fix01l_preview import scoped_plan
        from .hf16_fix01l_editor import POLICY
        inv['p1_best_effort']=True
        reports={s['shot_id']:dr.report_for(store,pid,store.shot(pid,s['shot_id'])) or {} for s in inv['shots']}
        for sid,report in list(reports.items()):
            if report.get('fix01k_p1',{}).get('editor_policy')!=POLICY or report.get('scoped_qc_note'):
                reports[sid]={}
        unified_plan,unified_notes=scoped_plan(inv,reports);clips=unified_plan['clips'];warnings.extend(unified_notes)
    for sh in ([] if unified else inv['shots']):
        if file_sha256(sh['path'])!=sh['sha256']:raise ValueError('Source changed')
        if not qc_available:
            from .hf16_fix01k_p1 import full_clip
            clips.append(full_clip(sh,'Gateway unavailable; retain source'));continue
        if sh['uncertain_audio']:
            if not best:raise ValueError('Unresolved audio: '+sh['shot_id'])
            from .hf16_fix01k_p1 import full_clip
            clips.append(full_clip(sh,'Uncertain audio: preserve whole source'));warnings.append(sh['shot_id']+' — giữ nguyên nguồn, phụ đề chưa xác minh');continue
        ctx={'attachment_sha256':sh['sha256'],'shot':{k:v for k,v in sh.items() if k!='path'},'pace':cfg['pace'],'dialogue_density':cfg['dialogue_density']}
        from .hf16_direction import approved
        ctx['approved_direction']=approved(store,pid,store.shot(pid,sh['shot_id']))[0]
        prompt=('FIX01K_CONTEXT_V1\nWatch actual video. Use provided verified dialogue and timing as evidence; do not install or run ASR or access external websites. Compare screenplay and actual performance. Classify the ENTIRE timeline in chronological contiguous integer ms intervals, including internal gaps. Even if the source has a camera/acting defect, assess usable cuts independently; visual REPAIR alone does not mean the footage cannot be edited. Keep ALL scripted silence, natural breaths, whispered speech, intended silent actions and essential story. Cut only verified excess; do not infer from loudness alone. If uncertain, keep. Return JSON shot_id, sha256, speech_status VERIFIED|UNCERTAIN, visual_status PASS|REPAIR|UNCERTAIN, observations [{start_ms,end_ms,observation,confidence:low|medium|high}], speech [{start_ms,end_ms,text}], timeline [{start_ms,end_ms,kind:SCRIPTED_SILENCE|DRAMATIC_PAUSE|ACTION|NATURAL_PAUSE|SPEECH|ESSENTIAL_VISUAL|UNCERTAIN|EXCESS_SILENCE|UNSCRIPTED_DEAD_AIR|EXCESS_ACTION,reason}]. No commands.\n'+a.canonical(ctx))
        try:
            text,_=muse.run(sh['path'],prompt,'ANALYSIS',folder);obj=a.parse_json(text);a.validate_shot(sh,obj);save(folder/(sh['shot_id']+'_timeline.json'),obj)
        except (ValueError,ProviderError) as ex:
            if not best or not (isinstance(ex,ProviderError) or str(ex).startswith(('Muse FAILED ','Muse UNKNOWN ','Job chưa xác định kết quả'))):raise
            from .hf16_fix01k_p1 import full_clip
            clips.append(full_clip(sh,'Edit analysis unavailable; retain entire source'));warnings.append(sh['shot_id']+' — chưa có chỉ đạo cắt, giữ nguồn');continue
        if obj['speech_status']!='VERIFIED' or (obj['visual_status']!='PASS' and not best):
            if not best:raise ValueError('Muse flagged source: '+sh['shot_id'])
            from .hf16_fix01k_p1 import full_clip
            clips.append(full_clip(sh,'Muse flagged source; retain entire source'));warnings.append(sh['shot_id']+' — Muse flagged edit; giữ nguồn');continue
        if best and obj['visual_status']!='PASS':warnings.append(sh['shot_id']+' — Muse có ghi chú hình ảnh; kiểm tra EDL riêng')
        try:
            proposed=partition(sh,obj)
            if best:
                one=dict(inv,shots=[sh],p1_best_effort=True,part_targets={});one.pop('smart_duration_policy',None)
                validate_edit(one,{k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':proposed})
            clips.extend(proposed)
        except ValueError:
            if not best:raise
            from .hf16_fix01k_p1 import full_clip
            clips.append(full_clip(sh,'Invalid AI cut partition; retain source'));warnings.append(sh['shot_id']+' — EDL chưa hợp lệ')
    plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':clips}
    if best and (warnings or 'smart_duration_policy' in inv):inv['p1_best_effort']=True
    try:validate_edit(inv,plan)
    except ValueError:
        if not best:raise
        from .hf16_fix01k_p1 import full_clip
        inv['p1_best_effort']=True;plan['clips']=[full_clip(sh,'Conservative fallback; preserve source') for sh in inv['shots']];validate_edit(inv,plan);warnings.append('EDL không đạt ràng buộc; giữ nguồn đầy đủ, có thể lệch mục tiêu thời lượng')
    save(folder/'edl.json',plan)
    if d.inventory(store,pid,ep,editorial=unified)!={k:v for k,v in inv.items() if k!='p1_best_effort'}:raise ValueError('Project changed')
    ref=folder/'draft_ref.json';rec=load(ref) if ref.is_file() else None
    caption_hash=a.hash_obj([{'shot_id':x['shot_id'],'aligned':x['aligned_dialogue']} for x in inv['shots']])
    from .hf16_cp07 import valid_draft
    from .cp07_smart_duration import record_measured
    if not valid_draft(rec) or rec.get('requested_plan_hash')!=a.hash_obj(plan) or rec.get('caption_evidence_hash')!=caption_hash or (rec.get('smart_duration_report') or {}).get('policy')!=inv.get('smart_duration_policy'):
        rec=fr.render(store,inv,plan,mode='RANGE');rec['requested_plan_hash']=a.hash_obj(plan);rec['caption_evidence_hash']=caption_hash;save(ref,rec)
    duration_report=record_measured(inv,rec)
    if duration_report and duration_report['status']=='OUTSIDE_RANGE':
        warnings.append('SMART DURATION: ngoài khoảng thành phẩm đã đặt; giữ bản dựng và NOTE, không tự kéo dài.')
    # Draft is never promoted to approved by this P0 path. Review actual draft via Muse.
    att=attachment(rec['picture'],'FINAL_DRAFT',rec['sha256']);ctx={'attachment_sha256':att['sha256'],'duration_ms':att['duration_ms'],'expected_dialogue':[x for s in inv['shots'] for x in s['locked_dialogue']]}
    prompt=('FIX01K_CONTEXT_V1\nInspect actual rendered film. Do not download or install ASR; use provided dialogue and actual video evidence. for cut seams, protected pauses, speech, story continuity, camera and pacing. Return JSON sha256, status PASS|REPAIR|UNCERTAIN, issues [{start_ms,end_ms,observation}]. No guess.\n'+a.canonical(ctx))
    try:
        if not qc_available:raise ProviderError('Gateway unavailable at edit start')
        if Path(att['path']).stat().st_size>40*1024*1024:
            from .hf16_fix01l_final import segmented_review
            obj=segmented_review(att,muse,folder,notify)
            warnings.append('Final QC theo phân đoạn proxy; chưa xác minh độc lập toàn bộ phim.')
        else:
            text,_=muse.run(att['path'],prompt,'ANALYSIS',folder);obj=a.parse_json(text)
        from .hf16_fix01l_final import validate_report
        validate_report(att,obj)
    except (ValueError,ProviderError) as ex:
        if not best or (getattr(muse,'stop',None) is not None and muse.stop.is_set()) or file_sha256(att['path'])!=att['sha256']:raise
        warnings.append('Muse final QC không hoàn tất: '+str(ex)[:250]);obj={'sha256':att['sha256'],'status':'UNCERTAIN','issues':[],'origin':'LOCAL_QC_NOT_COMPLETED'}
    if obj.get('sha256')!=att['sha256'] or obj.get('status') not in ('PASS','REPAIR','UNCERTAIN') or not isinstance(obj.get('issues'),list):raise ValueError('Invalid final Muse review')
    for x in obj['issues']:
        if type(x.get('start_ms')) is not int or type(x.get('end_ms')) is not int or not 0<=x['start_ms']<x['end_ms']<=att['duration_ms'] or not isinstance(x.get('observation'),str):raise ValueError('Invalid final issue')
    if obj['issues']:
        warnings.append('Muse final QC ghi nhận vấn đề theo timecode; giữ NOTE kể cả khi status=PASS.')
    save(folder/'final_review.json',obj);rec['muse_review']=obj
    if post_endpoint is not None:
        from .cp07_cp06_review import review_existing
        rec['cp07_post_review']=review_existing(post_endpoint,rec,obj,inv,notify,stop=getattr(muse,'stop',None))
        if rec['cp07_post_review']['status']!='REVIEW_PASS':
            warnings.append('CP07 POST QC: '+rec['cp07_post_review']['status']+'; xem NOTE theo Shot/timecode.')
    if unified:
        rec['editorial_engine']='SCRIPT_FIRST_FINAL_EDITOR_V1';rec['shot_editor_reviews']=dict(shot_reviews or {})
        for sh in inv['shots']:
            status=rec['shot_editor_reviews'].get(sh['shot_id'],{}).get('status','REVIEW_NOT_COMPLETED')
            if status!='AI_ACCEPT':warnings.append(sh['shot_id']+' — '+status+'; xem NOTE/QC từng Shot.')
        if 'smart_duration_policy' not in inv and rec['duration_ms']<inv['target_ms']:warnings.append('Thời lượng dưới mục tiêu; cần AI chỉ đạo bổ sung nếu cần, không kéo dài tự động.')
        rec['warnings']=list(dict.fromkeys(rec.get('warnings',[])+warnings))
    if (obj['status']=='PASS' or best) and cfg['burn_subtitles']:
        from .media import burn_subtitles
        rec.setdefault('burned_subtitles',{})
        for lang,v in rec.get('subtitles',{}).items():
            previous=rec['burned_subtitles'].get(lang,{})
            if previous.get('subtitle_sha256')==v['sha256'] and Path(previous.get('path','')).is_file() and file_sha256(previous['path'])==previous.get('sha256'):continue
            if file_sha256(v['path'])!=v['sha256']:raise ValueError('Subtitle source changed')
            dst=burn_subtitles(rec['picture'],v['path'],lang);rec['burned_subtitles'][lang]={'path':str(dst),'sha256':file_sha256(dst),'subtitle_sha256':v['sha256']}
    if any(s['locked_dialogue'] for s in inv['shots']):
        for lang in ('vi','en'):
            if lang.upper() in inv['subtitles'] and lang not in rec.get('subtitles',{}):
                if not best:raise ValueError('Thiếu phụ đề bắt buộc '+lang)
                warnings.append('Thiếu phụ đề '+lang+' chưa xác minh')
    if best:
        from .hf16_fix01k_p1 import current_notes
        rec['p1_notes']=[n for n in current_notes(store,pid) if n['episode']==ep];rec['warnings']=list(dict.fromkeys(rec.get('warnings',[])+warnings));rec['completion']='COMPLETE_WITH_NOTES' if rec['p1_notes'] or warnings or obj['status']!='PASS' else 'DRAFT_REVIEWED'
    if unified:
        from .cp07_episode_binding import finish_binding
        rec.pop('episode_evidence_binding',None)
        rec.pop('episode_evidence_binding_status',None)
        try:
            rec['episode_evidence_binding']=finish_binding(store.path,pid,ep,inv['revision'],episode_capture,rec)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            rec['episode_evidence_binding_status']='UNAVAILABLE'
    save(ref,rec);save(Path(rec['picture']).parent/'draft.json',rec);return rec
