"""Exact-source Master ANALYSIS contract repair. Stage only unless explicitly applied."""
import hashlib,json,os,re,sys
from pathlib import Path
BASE={'hf15_media.py':'a09a0f9b354d21c0ec385b40296f73e9727d2f7eb3637d4ad80d2fbf30cfa607','hf15_response.py':'378540784f23bf47f5108e7dea195f88e3c1fdee600a5ba4425464d3cf24cece'}
CANDIDATE={'hf15_media.py':'906dd824a164eb3141d5eea1991ca2aaac3833923e5585681dcaae9372e3ad00','hf15_response.py':'47ef89c37735d88248fc34c725037cad9788be80a8007f3a03d43dea57d40df1'}
VERSION='MASTER_QC_RECEIVER_V2'
def sha(b):return hashlib.sha256(b).hexdigest()
def replace(s,a,b):
    if s.count(a)!=1:raise ValueError('MASTER_QC_PATCH_ANCHOR: '+a[:100])
    return s.replace(a,b,1)
CONTRACT=r'''
def master_expected(prompt,mode):
    # This is the Studio-authored contract, NOT a hash guessed from AI prose
    # or from the comparison attachment (which can differ from candidate hash).
    anchor='if evidence insufficient. Do not claim human approval.\n'
    if mode!='ANALYSIS' or 'Return JSON only: candidate_sha256 (echo supplied candidate ID), decision USE, REPAIR or UNCERTAIN,' not in prompt or prompt.count(anchor)!=1:return None
    try:ctx=strict_json(prompt.split(anchor,1)[1].split('\n',1)[0])
    except (ValueError,TypeError):return None
    if not all(isinstance(ctx.get(k),str) and ctx[k] for k in ('project_id','slot_id','role')) or not isinstance(ctx.get('parent_asset_ids'),dict) or not isinstance(ctx.get('candidate_sha256'),str) or not re.fullmatch('[a-f0-9]{64}',ctx['candidate_sha256']):return None
    return {'mode':'ANALYSIS','kind':'master','sha':ctx['candidate_sha256'],'shot':None,'duration':None}

def master_valid(obj,exp):
    return (isinstance(obj,dict) and set(obj)=={'candidate_sha256','decision','reason'} and obj['candidate_sha256']==exp['sha'] and obj['decision'] in ('USE','REPAIR','UNCERTAIN') and isinstance(obj['reason'],str) and 0<len(obj['reason'].strip())<=2000)

def master_blocked(text):
    # Conservative no-send latch. Never click or grant any approval, even if
    # the surrounding prose also asks to return a report.
    return bool(re.search(r"\b(?:i (?:cannot|can't|can not|won't|will not|am unable to)|access denied|permission required|policy violation|not allowed|safety policy|approve access|grant access|authorize|log in|sign in|captcha|payment|paywall|purchase|credit limit|quota exceeded)\b|không thể|từ chối|cấp quyền|đăng nhập|thanh toán|无法|不能|拒绝|不允许|授权|访问权限|登录|付费|额度不足",text,re.I))

def master_can_continue(text):
    # Only a report-format clarification or already-requested report delivery.
    return bool(re.search(r'\b(?:json|report|candidate_sha256)\b|báo cáo|报告|报表',text,re.I)) and bool(re.search(r'\?|？|confirm|confirmation|return|provide|complete|format|xác nhận|trả về|hoàn thiện|确认|返回|提供|完整|格式',text,re.I))

def collect_master(engine,exp,marker,user_before,progress,timeout,clock,sleep,allow_correction,*,expected_thread='',prior_corrections=0,prior_claims=()):
    import hashlib
    if type(prior_corrections) is not int or not 0<=prior_corrections<=2:raise RuntimeError('MASTER_TURN_COUNT')
    claims=list(prior_claims)
    if len(claims)>prior_corrections or any(not isinstance(c,dict) or not re.fullmatch('[a-f0-9]{64}',str(c.get('response_sha256',''))) or not re.fullmatch(r'MASTER_FOLLOWUP_[a-f0-9]{32}',str(c.get('marker',''))) for c in claims):raise RuntimeError('MASTER_TURN_RECEIPT')
    turns=prior_corrections;deadline=clock()+timeout;last=None;stable=clock();docs={};next_progress=0
    bound=expected_thread;current_marker=claims[-1]['marker'] if claims else marker
    while clock()<deadline:
        sleep(.5)
        try:s=snapshot(engine)
        except Exception:continue
        url=s.get('thread','')
        if not isinstance(url,str) or not re.fullmatch(r'https://muse\.ai/thread/[A-Za-z0-9-]{10,100}',url):continue
        if bound and url!=bound:continue
        if type(s.get('users')) is not int or s['users']<=user_before or marker not in s.get('lastUser','') or current_marker not in s['lastUser']:continue
        bound=url
        texts=s.get('texts',[]);links=s.get('links',[]);stop=bool(s.get('stop'));approval=s.get('approval','')
        if not isinstance(texts,list) or not all(isinstance(t,str) for t in texts) or not isinstance(links,list):continue
        body='\n'.join(texts)
        for src in links[:8]:
            if src in docs:continue
            try:
                res=fetch(engine,src,MAX_JSON)
                if res:
                    obj=strict_json(res[0].decode('utf-8-sig'))
                    if valid(obj,exp):docs[src]=(obj,res[0])
            except Exception:continue
        parsed={}
        for t in texts+([body] if len(texts)>1 else []):
            for obj in candidates(t,exp):parsed[json.dumps(obj,sort_keys=True,ensure_ascii=False)]=obj
        files={json.dumps(o,sort_keys=True,ensure_ascii=False):(o,b) for o,b in docs.values()}
        options=set(parsed)|set(files);key=next(iter(options)) if len(options)==1 else None
        sig=(s['users'],tuple(texts),tuple(links),stop,tuple(sorted(options)),bool(approval))
        if sig!=last:last=sig;stable=clock()
        age=clock()-stable
        if clock()>=next_progress:
            progress(stage='WAITING_USER_APPROVAL' if approval else 'CONFLICTING_REPORTS' if len(options)>1 else 'RESPONSE_RECEIVED' if texts or links else 'WAITING_RESPONSE',thread_url=bound,approval_domain=approval,assistant_bubbles=len(texts),json_links=len(links),valid_json=bool(key),stop_visible=stop,correction_count=turns,master_turn_claims=claims[:]);next_progress=clock()+2
        if key and not approval and not stop and age>=8:
            obj=parsed.get(key) or files[key][0];b=files[key][1] if key in files else json.dumps(obj,ensure_ascii=False,indent=2).encode()
            progress(stage='VALIDATING_RESULT',response_source='FILE' if key in files else 'CHAT_JSON',correction_count=turns,master_turn_claims=claims[:])
            return json.dumps(obj,ensure_ascii=False),[(b,'application/json')]
        if age<25 or stop or approval or options or not body:continue
        if master_blocked(body):raise RuntimeError('MASTER_REFUSAL_OR_PERMISSION_REVIEW')
        if not allow_correction or turns>=2 or not master_can_continue(body):continue
        # Repeat only the report request, never reupload, regenerate, approve,
        # bypass a provider refusal, or answer a creative choice on its behalf.
        response_sha=hashlib.sha256(body.encode()).hexdigest()
        if any(c['response_sha256']==response_sha for c in claims):continue
        again=snapshot(engine)
        if again!=s or engine._composer_unsent():continue
        turn_marker='MASTER_FOLLOWUP_'+hashlib.sha256((marker+str(turns+1)+response_sha).encode()).hexdigest()[:32]
        follow=('Return the complete matching JSON report now using the existing attached image and your analysis. No new analysis or media generation, no permission grant, no file or link. Exactly candidate_sha256, decision (USE, REPAIR or UNCERTAIN), reason. Candidate ID: '+exp['sha']+'. If evidence is insufficient, use UNCERTAIN. Request marker: '+marker+' '+turn_marker)
        claim={'response_sha256':response_sha,'marker':turn_marker,'prompt_sha256':hashlib.sha256(follow.encode()).hexdigest()}
        claims.append(claim);turns+=1
        # Durable callback BEFORE the only send. Interrupted claim is never replayed.
        progress(stage='CORRECTING_JSON',correction_count=turns,master_turn_claims=claims[:],thread_url=bound)
        engine._send(follow,single_attempt=True)
        user_before=s['users'];current_marker=turn_marker;last=None;docs={};stable=clock()
    if last and last[-1]:raise RuntimeError('USER_APPROVAL_TIMEOUT')
    if last and len(last[4])>1:raise RuntimeError('CONFLICTING_REPORTS')
    raise RuntimeError('ANALYSIS_RESPONSE_TIMEOUT')
'''
def patch(raws):
    if {k:sha(v) for k,v in raws.items()}!=BASE:raise ValueError('MASTER_QC_BASE_SHA_MISMATCH')
    r=raws['hf15_response.py'].decode('utf-8');m=raws['hf15_media.py'].decode('utf-8')
    r=replace(r,'def expected(prompt,mode):',CONTRACT+'\n\ndef expected(prompt,mode):\n    master=master_expected(prompt,mode)\n    if master is not None:return master')
    r=replace(r,'def valid(obj,exp):','def valid(obj,exp):\n    if exp.get("kind")=="master":return master_valid(obj,exp)')
    r=replace(r,'allow_correction=True):\n    exp=expected(prompt,mode);deadline=', 'allow_correction=True,*,expected_thread="",prior_corrections=0,prior_claims=()):\n    exp=expected(prompt,mode)\n    if exp.get("kind")=="master":return collect_master(engine,exp,marker,user_before,progress,timeout,clock,sleep,allow_correction,expected_thread=expected_thread,prior_corrections=prior_corrections,prior_claims=prior_claims)\n    deadline=')
    m=replace(m,"'read_only_recovery':True}","'read_only_recovery':True,'master_qc_receiver':'MASTER_QC_RECEIVER_V2'}")
    m=replace(m,'        engine._send(collector.instructions(prompt,mode,marker))','        if collector.master_expected(prompt,mode):engine._send(collector.instructions(prompt,mode,marker),single_attempt=True)\n        else:engine._send(collector.instructions(prompt,mode,marker))')
    m=replace(m,"            if rec.get('recovery_attempts',0)>=1:raise HTTPException(409,'RECOVERY_ALREADY_ATTEMPTED')\n",'')
    m=replace(m,"            rec.update(state='QUEUED',stage='RECOVERY_QUEUED',recovery_attempts=1,updated_at=time.time());save(f,rec)",'''            master=collector.master_expected(meta['prompt'],meta['mode'])
            # One explicit migration of the exhausted legacy read-only receiver.
            # It first reads the existing turn using the corrected schema.
            prior=rec.get('recovery_attempts',0)
            if master and rec.get('error') in ('USER_APPROVAL_TIMEOUT','CONFLICTING_REPORTS','MASTER_REFUSAL_OR_PERMISSION_REVIEW'):raise HTTPException(409,'MASTER_REVIEW_REQUIRED')
            upgrade=bool(master and prior==1 and not rec.get('master_recovery_v2') and rec.get('error')=='ANALYSIS_RESPONSE_TIMEOUT' and rec.get('stage')=='RECOVERY_INCOMPLETE')
            if prior>=1 and not upgrade:raise HTTPException(409,'RECOVERY_ALREADY_ATTEMPTED')
            if master:
                rec['master_recovery_v2']=True
                rec['previous_error']=rec.get('error')
            rec.update(state='QUEUED',stage='RECOVERY_QUEUED',recovery_attempts=prior+1,updated_at=time.time());save(f,rec)''')
    m=replace(m,"                text,media=collector.collect(engine,meta['prompt'],meta['mode'],marker,rec.get('user_before',0),progress,timeout=180,allow_correction=False)",'''                if master:
                    # Old recovery reset correction_count to zero: reserve one
                    # legacy correction conservatively, even when count was lost.
                    n=max(1 if upgrade else 0,rec.get('correction_count',0))
                    text,media=collector.collect(engine,meta['prompt'],meta['mode'],marker,rec.get('user_before',0),progress,timeout=300,allow_correction=True,expected_thread=url,prior_corrections=n,prior_claims=rec.get('master_turn_claims',[]))
                else:text,media=collector.collect(engine,meta['prompt'],meta['mode'],marker,rec.get('user_before',0),progress,timeout=180,allow_correction=False)''')
    m=replace(m,"'stage':'COMPLETED','account_id':aid,'text':text,","'stage':'COMPLETED','account_id':aid,'error':None,'text':text,")
    out={'hf15_media.py':m.encode(),'hf15_response.py':r.encode()}
    for k,b in out.items():compile(b,k,'exec')
    if {k:sha(v) for k,v in out.items()}!=CANDIDATE:raise ValueError('MASTER_QC_CANDIDATE_SHA_MISMATCH')
    return out

def stage(source,out):
    source=Path(source).resolve();out=Path(out).resolve()
    if out.exists() or source in out.parents or out in source.parents:raise ValueError('MASTER_QC_STAGE_SCOPE')
    raw={k:(source/k).read_bytes() for k in BASE if (source/k).is_file() and not (source/k).is_symlink() and (source/k).resolve()==source/k}
    result=raw if {k:sha(v) for k,v in raw.items()}==CANDIDATE else patch(raw)
    out.mkdir(parents=True)
    for k,b in result.items():(out/k).write_bytes(b)
    manifest={'schema':VERSION,'base':BASE,'candidate':{k:sha(v) for k,v in result.items()}}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return manifest
if __name__=='__main__':
    print(json.dumps(stage(*sys.argv[1:]),indent=2))
