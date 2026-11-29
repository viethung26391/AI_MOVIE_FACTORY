"""Explicit pre-production revision candidates. No append/duplicate shots, no paid media.
A candidate is a separate immutable receipt. Only same-topology, unapproved, unused
native plans can be applied by an explicit local transaction; historical proposal stays.
"""
import copy,datetime,difflib,json,uuid,zipfile
from pathlib import Path
from . import hf16_screenplay_review as review, hf16_dynamic as dynamic, native, dialogue_r7 as dialogue, hf14_policy as policy, gpt_gateway_link as link, hf16_research as research
from .production import package_zip,inspect_production_zip
from .hf16_p323 import digest

SCHEMA='HF16_CREATIVE_REVISION_V86'
SCENE_EDIT={'title','script','dialogues'}
SHOT_EDIT={'prompt','camera','action','lighting','audio','continuity_in','continuity_out','negative_prompt'}
DERIVED={'dialogue_lock','r7_strict','coverage_engine','speech_budget'}

def require(ok,msg):
    if not ok:raise ValueError(msg)

def original_docs(store,pid,prop):
    row=store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(pid,prop));require(row,'Proposal missing')
    src=json.loads(row['data']).get('_production_source',{});root=Path(src.get('staging_dir','')).resolve();allowed=(store.path.parent/'packages'/'incoming'/pid).resolve()
    require(allowed in root.parents,'Wrong screenplay source')
    docs={}
    for name in native.DOCS:
        p=(root/name).resolve();require(root in p.parents and p.is_file() and p.stat().st_size<=3_000_000,'Missing source document: '+name);docs[name]=p.read_bytes().decode('utf-8')
    return docs

def ensure_available(store,snap):
    ident=snap['identity'];pid=ident['project_id'];prop=ident.get('proposal_id');rows=store.proposals(pid)
    require(ident['proposal_state']=='APPLIED' and rows and rows[0]['id']==prop and all(r['status']=='APPLIED' for r in rows),'Only newest applied pre-production proposal; resolve other drafts first')
    require(store.project(pid)['revision']==ident['current_revision'] and review.digest(review.snapshot(store,pid,prop))==review.digest(snap),'Revision changed')
    require(not policy.script_approval(store,pid) and not (store.path.parent/'hf14'/pid/'script_review.json').exists(),'Approved/history lock: create separate branch')
    require(not store.assets(pid) and not store.jobs(pid) and not store.one('SELECT id FROM approvals WHERE project_id=?',(pid,)),'Existing production or approvals; no in-place revision')
    require(all(not x['media_path'] and x['status']=='PLANNED' for x in store.shots(pid)) and all(not x['scene_video'] and not x['storyboard_path'] for x in store.scenes(pid)),'Media already present')
    require(all(x['status']=='DRAFT' and not x['master_path'] for x in store.characters(pid)+store.environments(pid)),'Master already used')
    require(all(not x['selected_asset_id'] for x in native.rows(store,pid)),'Selected media exists')
    # Existing native topology, no new/reused owner slots in this restricted path.
    plan=snap['plan'];slots=native.rows(store,pid);keys={s['asset_key'] for s in plan['asset_slots']}
    require(len(slots)==len(keys) and {s['asset_key'] for s in slots}==keys,'Other native packages or slots present')
    require(all(s['source']=='MUSE_JOB' for s in plan['asset_slots']),'Existing locked media cannot be revised')
    current=store.path.parent/'gpt2api_link'/pid/'current.json'
    if current.exists():require(link.load(current).get('state')=='IMPORTED','Resolve existing GPT job before revision')
    return pid

def clean_plan(plan):
    p=copy.deepcopy(plan);p.pop('planned_speech_percent',None)
    for s in p['shots']:
        for k in DERIVED:s.pop(k,None)
    return p

def validate_candidate(snap,old_docs,scope,response,target_ms):
    require(response.get('schema')==SCHEMA and response.get('parent_sha256')==review.digest(snap),'Candidate identity mismatch')
    p=clean_plan(snap['plan']);base=copy.deepcopy(p);selected=set(scope)
    require(selected and selected<={s['key'] for s in p['scenes']},'Invalid revision scope')
    changes=response.get('changes');require(isinstance(changes,dict) and set(changes)=={'scenes','shots','voices','documents'},'Candidate changes schema invalid')
    for kind,allowed in [('scenes',SCENE_EDIT),('shots',SHOT_EDIT)]:
        rows=changes[kind];require(isinstance(rows,dict),'Candidate rows invalid');by={s['key']:s for s in p[kind]}
        for key,patch in rows.items():
            require(key in by and (key if kind=='scenes' else by[key]['scene_key']) in selected and isinstance(patch,dict) and patch and set(patch)<=allowed,'Candidate edit outside selected scene or locked fields: '+key)
            by[key].update(copy.deepcopy(patch))
    oldspeakers={d['speaker_key'] for s in base['scenes'] for d in s.get('dialogues',[])};newspeakers={d['speaker_key'] for s in p['scenes'] for d in s.get('dialogues',[])}
    voices=changes['voices'];require(isinstance(voices,dict),'Voice edits invalid')
    for key,v in voices.items():
        c=next((x for x in p['characters'] if x['key']==key),None)
        require(c and key not in oldspeakers and key in newspeakers and isinstance(v,dict),'Only previously silent new speakers may receive a voice design')
        c['voice_profile']=copy.deepcopy(v)
    # Never change an existing dialogue ID to a different speaker; new lines get new IDs.
    oldids={d['dialogue_id']:d['speaker_key'] for s in base['scenes'] for d in s.get('dialogues',[])}
    for s in p['scenes']:
        for d in s.get('dialogues',[]):require(d['dialogue_id'] not in oldids or oldids[d['dialogue_id']]==d['speaker_key'],'Existing dialogue ID speaker changed')
    docs=copy.deepcopy(old_docs);changed=changes['documents'];require(isinstance(changed,dict) and set(changed)<=set(native.DOCS),'Unknown document')
    for n,v in changed.items():require(isinstance(v,str) and 8<=len(v.encode())<=1_000_000,'Invalid document: '+n);docs[n]=v
    require('script/screenplay.md' in changed and docs['script/screenplay.md']!=old_docs['script/screenplay.md'],'Revised screenplay document required')
    require(any(p[k]!=base[k] for k in ('scenes','shots','characters')),'No structured screenplay changes')
    # Preserve image-job/board topology and prompts outside selected scenes.
    selected_owners=selected|{s['key'] for s in p['shots'] if s['scene_key'] in selected}
    oldj=json.loads(old_docs['production/image_jobs.json']);newj=json.loads(docs['production/image_jobs.json']);require(set(oldj)==set(newj),'Image jobs header changed')
    require({k:v for k,v in oldj.items() if k!='jobs'}=={k:v for k,v in newj.items() if k!='jobs'},'Image job metadata changed')
    require(len(oldj['jobs'])==len(newj['jobs']),'Image job topology changed')
    for a,b in zip(oldj['jobs'],newj['jobs']):
        if a.get('owner_key') in selected_owners and a['owner_type'] in ('storyboard','keyframe'):
            require({k:v for k,v in a.items() if k not in ('prompt','negative_prompt')}=={k:v for k,v in b.items() if k not in ('prompt','negative_prompt')},'Image job dependencies changed')
        else:require(a==b,'Unselected image job changed')
    ob=json.loads(old_docs['production/storyboard_plan.json']);nb=json.loads(docs['production/storyboard_plan.json']);require({k:v for k,v in ob.items() if k!='scenes'}=={k:v for k,v in nb.items() if k!='scenes'},'Storyboard header changed')
    require(len(ob['scenes'])==len(nb['scenes']),'Storyboard topology changed')
    for a,b in zip(ob['scenes'],nb['scenes']):
        require(a.get('scene_key')==b.get('scene_key'),'Storyboard scene changed')
        if a['scene_key'] not in selected:require(a==b,'Unselected storyboard changed')
    native.validate(p,{n:(len(v.encode()),link.sha(v.encode())) for n,v in docs.items()},newj,nb)
    dialogue.validate_plan(p,p['dialogue_policy'])
    from .package_guard import validate_episodes,check_duration
    from .character_design import validate_voice_targets
    validate_episodes(p);check_duration(p);validate_voice_targets(p,required=any('f0_target_hz' in x.get('voice_profile',{}) for x in base['characters']))
    budget=dynamic.budget(p,target_ms)
    for r in budget['shots']:
        if r['scene_key'] in selected:require(r['explicit'] and not r['dialogue_conflicts'],'Selected Shot needs explicit cuts preserving planned dialogue: '+r['shot_key'])
    if target_ms is not None:
        require(all(g['delta_ms']==0 for g in budget['groups'].values()),'Final episode budget differs')
        require(all(g.get('delta_ms',0)==0 for g in budget['parts'].values()),'Final part budget differs')
    return p,docs,budget

def diff(snap,old_docs,p,docs):
    def lines(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2).splitlines()
    a=clean_plan(snap['plan']);b=clean_plan(p)
    text='\n'.join(difflib.unified_diff(lines(a),lines(b),fromfile='structured before',tofile='structured candidate',lineterm=''))
    for n,v in docs.items():
        if v!=old_docs[n]:text+='\n'+'\n'.join(difflib.unified_diff(old_docs[n].splitlines(),v.splitlines(),fromfile=n+' before',tofile=n+' candidate',lineterm=''))
    return text

def create(store,snap,report,indices,note,gpt,collaboration=None):
    from .cp07_revision_bridge import revision_scope
    # Validate the current project before claiming any owner or starting work.
    pid=ensure_available(store,snap)
    from .cp07_studio_candidate import owner_path
    from .cp07_revision_bridge import RevisionEndpoint
    if owner_path(store.path.parent,pid).exists() and not isinstance(gpt,RevisionEndpoint):
        raise ValueError('CP07_REVISION_REQUIRES_UNIFIED_RUNTIME')
    with revision_scope(store.path.parent,pid,snap,report,indices,note,gpt,collaboration) as client:
        return _create_locked(store,snap,report,indices,note,client,collaboration)

def _create_locked(store,snap,report,indices,note,gpt,collaboration=None):
    pid=ensure_available(store,snap);require(report.get('snapshot_sha256')==review.digest(snap) and report.get('identity')==snap['identity'],'Report is for a different snapshot')
    review.validate_review(report['review'],snap['plan']);findings=report['review']['findings']
    require(isinstance(indices,list) and indices and len(set(indices))==len(indices) and all(type(i) is int and 0<=i<len(findings) for i in indices),'Select valid findings')
    selected=[findings[i] for i in indices];scope=sorted({f['scene_key'] for f in selected});docs=original_docs(store,pid,snap['identity']['proposal_id']);e=review.evidence_context(store.path.parent,snap)
    from .hf12_director import planning_contract
    pc=planning_contract(store,pid)
    target=store.project(pid)['target_sec']*1000 if (pc and pc.get('mode')!='FIX01J_RANGE') or pid=='MOV_4AF69AA540' else None
    ctx={'snapshot':snap,'parent_sha256':review.digest(snap),'documents':docs,'scope_scenes':scope,'selected_findings':selected,'user_note':note,'research_evidence':e,'planned_target_ms':target,'existing_budget':dynamic.budget(snap['plan'],target)}
    from .hf16_rules import capabilities
    ctx['capability_snapshot']=capabilities(store.path.parent)
    instruction='''Create a creative revision candidate, only for the selected WHOLE scenes in scope_scenes. This is an unapproved pre-production draft. Do not change topology, IDs, character visual identity, source shot lengths, episode scope, locale or assets. New lines may use new unique dialogue IDs; keep old IDs bound to old speakers. Natural alternating dialogue, purposeful silence, acting, comedy, causality, image hooks and edit rhythm; no artificial one-speaker cap. Preserve facts/limitations from the supplied sources; no invented research. Keep other scenes/shots verbatim. For selected shots set explicit CUT_IN_MS and CUT_OUT_MS with variable lengths and protect planned speech, preserve target budget. Update screenplay and necessary other documents; all document values are full UTF-8 strings (JSON documents serialized as text). Update image job prompts only for selected storyboard/keyframe owners, never dependencies; update corresponding storyboard content only. If a previously silent actor speaks, add a specific unmeasured voice design without changing prior speakers. Use only Muse. Return exactly {"schema":"HF16_CREATIVE_REVISION_V86","parent_sha256":"echo","changes":{"scenes":{"scene_key":{"script":"...","dialogues":[...]}},"shots":{"shot_key":{"prompt":"...","audio":{...},"continuity_in":"...","continuity_out":"..."}},"voices":{},"documents":{"script/screenplay.md":"..."}}}. Use exact existing fields and keys. No approval.'''
    from .hf16_collaboration import AUTHORITY
    instruction=AUTHORITY+'\n'+instruction+'\nAlso return optional top-level skill_usage array with reference_id, technique, applied_to and optional exact source_excerpt. Do not claim that any skill was applied if not used. In the selected scenes the unapproved old wording may be replaced, deleted or added; if old speaker changes use a new ID. Respect explicit user locks. User note overrides advisory findings.'
    if collaboration is not None:
        ctx['collaboration']=collaboration({'identity':snap['identity'],'scope_scenes':scope,'user_note':note,'selected_findings':selected,'screenplay':snap['screenplay'],'plan':snap['plan'],'facts':e.get('facts',[])})
    from .cp07_revision_bridge import BoundRevisionClient
    if isinstance(gpt,BoundRevisionClient):
        if gpt.endpoint.collaboration_level!='FAST':ctx['collaboration']=gpt.consult(ctx)
        instruction=instruction.replace('Use only Muse.','Use only the selected creative specialist.').replace('GPT is final creative authority, Muse advice is not approval or capability evidence.',
            'The selected creative specialist is responsible for this candidate; advisory input is not approval or capability evidence.')
    response=gpt.run('SCREENPLAY_REVISION',ctx,instruction)
    return persist_candidate(store,snap,docs,scope,indices,target,response,e,gpt,extra={'skill_delivery':getattr(gpt,'last_skill_delivery',{}),'skill_audit':getattr(gpt,'last_skill_audit',[]),'collaboration':ctx.get('collaboration',{'mode':'FAST'})})

def persist_candidate(store,snap,docs,scope,indices,target,response,e,gpt,extra=None,audited=None):
    from .cp07_revision_bridge import BoundRevisionClient
    if isinstance(gpt,BoundRevisionClient):
        provider={'MUSE':'MUSE2API','GPT':'GPT2API','CLAUDE':'CLAUDE','GEMINI':'GEMINI'}[gpt.last_provider]
    else:provider='MUSE2API' if getattr(gpt,'last_provider',None)=='MUSE' else 'GPT2API'
    pid=ensure_available(store,snap)
    p,newdocs,budget=validate_candidate(snap,docs,scope,response,target)
    root=store.path.parent/'hf16'/pid/'revisions'/digest(response);root.mkdir(parents=True,exist_ok=True)
    package=root/'candidate.zip';clean=clean_plan(p);meta={k:clean[k] for k in ('schema_version','project_id','request_id','base_revision','task_type')};meta['package_type']='PRODUCTION_PACKAGE'
    # Retain exact existing identity for fact audit; never import via append-only importer.
    if not package.exists():package_zip(package,meta,dict(newdocs,**{'result.json':clean}))
    _,checked=inspect_production_zip(package);require(checked==clean,'Candidate package conflict')
    with zipfile.ZipFile(package) as z:require(all(z.read(n).decode()==v for n,v in newdocs.items()),'Candidate package document conflict')
    raw=package.read_bytes();audit={'state':'REVIEW_REQUIRED','reason':'No verified research context'}
    if e.get('status')=='NOT_REQUIRED':audit={'state':'NOT_REQUIRED'}
    elif e.get('status')=='EVIDENCE_READY':
        # Use stored evidence only; no research fetch. Scope all modified viewer content to avoid silent factual changes.
        from .cp07_studio_remaining import evidence_paths
        packs=[link.load(f) for f in evidence_paths(store.path.parent,pid,snap['identity']['request_id']) if f.is_file() and not f.is_symlink() and store.path.parent.resolve() in f.resolve().parents]
        pack=next((x for x in packs if research.hash_obj(x)==e['pack_sha256']),None);require(pack,'Stored evidence changed')
        audit=research.audit(raw,pack,gpt,root) if audited is None else audited(raw,pack,root)
    receipt={'schema':SCHEMA,'identity':snap['identity'],'parent_sha256':review.digest(snap),'parent_documents_sha256':digest(docs),'response':response,'scope_scenes':scope,'selected_findings':indices,'target_ms':target,'candidate_sha256':link.sha(raw),'audit':audit,'budget':budget,'diff':diff(snap,docs,p,newdocs),'status':'CANDIDATE_NOT_APPROVED'}
    receipt['creative_provider']=provider
    if isinstance(gpt,BoundRevisionClient):
        receipt['unified_task_id']='REV_'+gpt.key+'_CREATE'
        receipt['unified_policy']=gpt.endpoint.policy
    if extra:receipt.update(extra)
    link.save(root/'candidate.json',receipt);return root/'candidate.json',receipt

def apply(store,path,*,runtime=None):
    path=Path(path).resolve();rec=link.load(path);ident=rec['identity'];pid=ident['project_id'];root=(store.path.parent/'hf16'/pid/'revisions').resolve()
    require(root in path.parents and path.name=='candidate.json' and path.parent.name==digest(rec['response']),'Wrong candidate path')
    from .cp07_studio_candidate import owner_path,bound_runtime
    transition=None
    if owner_path(store.path.parent,pid).exists():
        from .cp07_revision_chain import verify_chain,verify_receipt,transition_for
        rt=bound_runtime(store.path.parent,pid,runtime)
        verify_chain(store,pid)
        verify_receipt(store,pid,path,rec)
        transition=transition_for(store,pid,'APPLY',path,ident['current_revision'])
    elif runtime is not None:raise ValueError('CP07_RUNTIME_OWNER_REQUIRED')
    snap=review.snapshot(store,pid,ident['proposal_id']);ensure_available(store,snap);require(review.digest(snap)==rec['parent_sha256'] and snap['identity']==ident,'Stale candidate')
    old_docs=original_docs(store,pid,ident['proposal_id']);require(digest(old_docs)==rec['parent_documents_sha256'],'Source documents changed')
    p,docs,_=validate_candidate(snap,old_docs,rec['scope_scenes'],rec['response'],rec['target_ms']);raw=(path.parent/'candidate.zip').read_bytes();require(link.sha(raw)==rec['candidate_sha256'],'Candidate package changed')
    _,checked=inspect_production_zip(path.parent/'candidate.zip');require(checked==clean_plan(p),'Candidate plan/package mismatch')
    with zipfile.ZipFile(path.parent/'candidate.zip') as z:require(all(z.read(n).decode()==v for n,v in docs.items()),'Candidate documents/package mismatch')
    e=review.evidence_context(store.path.parent,snap);audit=rec['audit']
    if e.get('status')=='EVIDENCE_READY':
        require(audit.get('state')=='AI_REVIEWED_PASS' and audit.get('result_sha256')==rec['candidate_sha256'] and audit.get('evidence_sha256')==e['pack_sha256'] and audit.get('review',{}).get('pass') is True and audit['review'].get('coverage_complete') is True and audit['review'].get('unsupported')==[],'Candidate needs matching Fact Audit')
    else:require(e.get('status')=='NOT_REQUIRED' and audit.get('state')=='NOT_REQUIRED','Missing verified evidence; cannot apply')
    return commit(store,snap,p,docs,rec['candidate_sha256'],path,transition=transition)

def commit(store,snap,p,docs,package_hash,receipt_path,*,transition=None):
    pid=ensure_available(store,snap);old=snap['plan'];slot_by={s['asset_key']:s for s in native.rows(store,pid)};owners={}
    for x in old['asset_slots']:
        s=slot_by[x['asset_key']];require(s['owner_type']==x['owner_type'] and s['role']==x['role'],'Slot identity changed');key=x['owner_key'];require(key not in owners or owners[key]==s['owner_id'],'Owner mapping conflict');owners[key]=s['owner_id']
    require({owners[x['key']] for x in old['shots']}=={x['id'] for x in store.shots(pid)} and {owners[x['key']] for x in old['scenes']}=={x['id'] for x in store.scenes(pid)},'Topology differs from original')
    def dialogs(s):return [{'dialogue_id':d['dialogue_id'],'speaker_char_id':owners[d['speaker_key']],'text':d['text'],'language':d.get('language',''),'subtitle_vi':d.get('subtitle_vi',''),'subtitle_en':d.get('subtitle_en',''),'start_ms':d.get('start_ms'),'end_ms':d.get('end_ms'),**{k:d[k] for k in ('shot_start_ms','shot_end_ms','units_per_second','delivery','pause_ms') if k in d}} for d in s.get('dialogues',[])]
    def shot_detail(s,existing):return {k:v for k,v in s.items() if k not in ('key','scene_key','character_keys','environment_key','prompt','estimated_seconds','reference_asset_keys')}|{k:existing[k] for k in ('source_skill_report','native_reference_slots','native_required_slots') if k in existing}
    # Check DB against old proposal, not just revision counter.
    for s in old['scenes']:
        row=store.scene(pid,owners[s['key']]);require(row['title']==s['title'] and row['script']==s['script'] and row['duration_sec']==s['estimated_seconds'] and row['episode_id']==s['episode_id'] and json.loads(row['dialogues'])==dialogs(s),'Live scene differs from snapshot')
    for s in old['shots']:
        row=store.shot(pid,owners[s['key']]);require(row['prompt']==s['prompt'] and row['duration_sec']==s['estimated_seconds'] and row['scene_id']==owners[s['scene_key']] and json.loads(row['production_json'])==shot_detail(s,json.loads(row['production_json'])),'Live Shot differs from snapshot')
    prop='PROP_'+uuid.uuid4().hex[:12].upper();dest=store.path.parent/'packages'/'incoming'/pid/('REV_'+prop);dest.mkdir(parents=True,exist_ok=False)
    for n,v in docs.items():f=dest/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(v,encoding='utf-8',newline='')
    plan=copy.deepcopy(p);jobs=json.loads(docs['production/image_jobs.json'])['jobs'];plan['_native_jobs']=jobs;plan['_production_source']={'staging_dir':str(dest),'version':'3.0','package_file_sha256':package_hash};plan['_hf16_revision_parent']=snap['identity']['proposal_id'];plan['_hf16_revision_receipt']=str(receipt_path)
    if transition is not None:plan['_cp07_revision_transition']=transition
    try:
        with store.transaction():
            store.db.execute('BEGIN IMMEDIATE');ensure_available(store,snap)
            for s in p['scenes']:
                if s==next(x for x in old['scenes'] if x['key']==s['key']):continue
                store.db.execute('UPDATE scenes SET title=?,script=?,dialogues=?,script_rev=script_rev+1,board_rev=board_rev+1,video_rev=video_rev+1,a_rev=NULL,b_rev=NULL,c_rev=NULL WHERE project_id=? AND id=?',(s['title'],s['script'],json.dumps(dialogs(s),ensure_ascii=False),pid,owners[s['key']]))
            for s in p['shots']:
                row=store.shot(pid,owners[s['key']]);detail=shot_detail(s,json.loads(row['production_json']));store.db.execute('UPDATE shots SET prompt=?,production_json=? WHERE project_id=? AND id=?',(s['prompt'],json.dumps(detail,ensure_ascii=False),pid,row['id']))
            for c in p['characters']:
                prior=next(x for x in old['characters'] if x['key']==c['key'])
                if c.get('voice_profile')!=prior.get('voice_profile'):
                    if c.get('voice_profile'):store.db.execute('INSERT OR REPLACE INTO r7_voice VALUES(?,?,?)',(pid,owners[c['key']],json.dumps(c['voice_profile'],ensure_ascii=False)))
                    else:store.db.execute('DELETE FROM r7_voice WHERE project_id=? AND character_id=?',(pid,owners[c['key']]))
            old_jobs={j['output_asset_key']:j for j in json.loads(original_docs(store,pid,snap['identity']['proposal_id'])['production/image_jobs.json'])['jobs']}
            for j in jobs:
                if j==old_jobs.get(j['output_asset_key']):continue
                s=slot_by[j['output_asset_key']];spec=json.loads(s['spec']);spec['prompt']=j['prompt'];spec['negative_prompt']=j.get('negative_prompt','');store.db.execute('UPDATE native_slots SET spec=? WHERE project_id=? AND slot_id=?',(json.dumps(spec,ensure_ascii=False),pid,s['slot_id']))
            stamp=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='microseconds');require(stamp>store.proposals(pid)[0]['created_at'],'Clock conflict')
            store.db.execute('INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?)',(prop,pid,p['request_id'],p['base_revision'],json.dumps(plan,ensure_ascii=False),link.load(receipt_path).get('creative_provider','GPT2API'),'APPLIED',stamp));store._bump(pid,'SCREENPLAY_REVISION_APPLIED',prop+' parent '+snap['identity']['proposal_id'])
    except BaseException:
        # Leave isolated non-active docs as evidence; do not delete historical source or user data.
        raise
    return prop

def rollback(store,pid,prop,*,runtime=None):
    from .cp07_studio_candidate import owner_path,bound_runtime
    candidate=owner_path(store.path.parent,pid).exists()
    if candidate:
        from .cp07_revision_chain import verify_chain,transition_for
        bound_runtime(store.path.parent,pid,runtime);verify_chain(store,pid)
    elif runtime is not None:raise ValueError('CP07_RUNTIME_OWNER_REQUIRED')
    current=review.snapshot(store,pid,prop);ensure_available(store,current)
    row=store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(pid,prop));data=json.loads(row['data'])
    oldprop=data.get('_hf16_revision_parent');path=Path(data.get('_hf16_revision_receipt','')).resolve();root=(store.path.parent/'hf16'/pid/'revisions').resolve()
    require(oldprop and root in path.parents and path.name=='candidate.json','No reversible revision receipt')
    rec=link.load(path);require(rec['identity']['proposal_id']==oldprop and rec['identity']['current_revision']+1==current['identity']['current_revision'],'Rollback only immediately after this revision')
    prior=review.snapshot(store,pid,oldprop);prior['identity']['current_revision']=rec['identity']['current_revision'];require(review.digest(prior)==rec['parent_sha256'],'Historical snapshot changed')
    docs=original_docs(store,pid,oldprop);require(digest(docs)==rec['parent_documents_sha256'],'Historical documents changed')
    checked,newdocs,_=validate_candidate(prior,docs,rec['scope_scenes'],rec['response'],rec['target_ms']);require(checked==current['plan'] and newdocs==original_docs(store,pid,prop),'Current version differs from candidate')
    prev=json.loads(store.one('SELECT data FROM proposals WHERE id=?',(oldprop,))['data']);h=prev['_production_source']['package_file_sha256']
    transition=transition_for(store,pid,'ROLLBACK',path,current['identity']['current_revision']) if candidate else None
    return commit(store,current,prior['plan'],docs,h,path,transition=transition)


def repair_candidate(store,path,gpt):
    """One bounded repair of an existing failed candidate; retain original and re-audit exact new ZIP."""
    from . import hf16_fact_repair as fact
    from .hf16_p323 import digest
    path=Path(path).resolve();rec=link.load(path);ident=rec['identity'];pid=ident['project_id'];root=(store.path.parent/'hf16'/pid/'revisions').resolve()
    require(root in path.parents and path.name=='candidate.json' and path.parent.name==digest(rec['response']),'Wrong candidate path')
    from .cp07_studio_candidate import assert_legacy_allowed
    assert_legacy_allowed(store.path.parent,pid)
    snap=review.snapshot(store,pid,ident['proposal_id']);ensure_available(store,snap)
    require(snap['identity']==ident and review.digest(snap)==rec['parent_sha256'],'Stale candidate')
    docs=original_docs(store,pid,ident['proposal_id']);require(digest(docs)==rec['parent_documents_sha256'],'Source documents changed')
    p,old_candidate_docs,_=validate_candidate(snap,docs,rec['scope_scenes'],rec['response'],rec['target_ms'])
    raw=(path.parent/'candidate.zip').read_bytes();require(link.sha(raw)==rec['candidate_sha256'],'Candidate package changed')
    _,checked=inspect_production_zip(path.parent/'candidate.zip');require(checked==clean_plan(p),'Candidate plan/package mismatch')
    with zipfile.ZipFile(path.parent/'candidate.zip') as z:require(all(z.read(n).decode()==v for n,v in old_candidate_docs.items()),'Candidate document mismatch')
    e=review.evidence_context(store.path.parent,snap);audit=rec['audit'];require(e.get('status')=='EVIDENCE_READY' and audit.get('state')=='REVIEW_REQUIRED' and audit.get('result_sha256')==rec['candidate_sha256'] and audit.get('evidence_sha256')==e['pack_sha256'] and audit.get('review',{}).get('unsupported'),'No matching substantive audit failure')
    require(not rec.get('fact_repair_parent'),'One targeted repair already used; review manually')
    packs=[link.load(f) for f in (store.path.parent/'gpt2api_link'/pid).glob('*/research_pack.json') if f.is_file() and not f.is_symlink()]
    pack=next((x for x in packs if research.hash_obj(x)==e['pack_sha256']),None);require(pack,'Stored evidence changed')
    marker=path.parent/'FACT_PATCH_P326.json'
    if marker.exists():
        prev=link.load(marker)
        if prev.get('state')=='COMPLETED':
            dest=root/prev['child']/'candidate.json';child=link.load(dest);require(child.get('fact_repair_parent')==rec['candidate_sha256'],'Repair child mismatch');return dest,child
        raise ValueError('Đã có lần sửa cục bộ; kiểm tra receipt, không tự gửi lại')
    link.save(marker,{'state':'SUBMIT_PENDING','parent_sha256':rec['candidate_sha256']})
    ctx=research.audit_context(raw,pack);ctx.update(draft_sha256=link.sha(raw),audit=audit['review'])
    patch=gpt.run('FACT_REPAIR',ctx,fact.INSTRUCTION+' The candidate is unapproved; preserve all unrelated creative choices. Correct the misleading phrase itself, not merely an adjacent disclaimer.')
    link.save(marker,{'state':'PATCH_RECEIVED','parent_sha256':rec['candidate_sha256'],'patch':patch})
    fixed=fact.apply_patch(raw,patch)
    # Convert the patch into the existing revision contract (only authorized scenes and fields).
    import io
    with zipfile.ZipFile(io.BytesIO(fixed)) as z:
        newplan=json.loads(z.read('result.json'));newdocs={n:z.read(n).decode() for n in docs}
    response=copy.deepcopy(rec['response']);changes=response['changes'];base=clean_plan(snap['plan'])
    for kind,allowed in [('scenes',SCENE_EDIT),('shots',SHOT_EDIT)]:
        by={x['key']:x for x in base[kind]};changes[kind]={}
        for row in newplan[kind]:
            fields={k:v for k,v in row.items() if k in allowed and v!=by[row['key']].get(k)}
            if fields:changes[kind][row['key']]=fields
    changes['documents']={n:v for n,v in newdocs.items() if v!=docs[n]}
    verified,vd,_=validate_candidate(snap,docs,rec['scope_scenes'],response,rec['target_ms'])
    require(clean_plan(verified)==newplan and vd==newdocs,'Fact repair changed unrelated/locked data')
    dest,child=persist_candidate(store,snap,docs,rec['scope_scenes'],rec['selected_findings'],rec['target_ms'],response,e,gpt,extra={'fact_repair_parent':rec['candidate_sha256'],'fact_patch':patch,'collaboration':rec.get('collaboration',{}),'skill_delivery':rec.get('skill_delivery',{}),'skill_audit':rec.get('skill_audit',[])})
    link.save(marker,{'state':'COMPLETED','parent_sha256':rec['candidate_sha256'],'patch':patch,'child':dest.parent.name,'audit_state':child['audit']['state']});return dest,child


def set_release_subtitles(store,snap,setting):
    """Explicit pre-production release configuration; review translations remain unchanged."""
    pid=ensure_available(store,snap)
    require(setting in ('VI','EN','VI+EN','NONE'),'Invalid release subtitle setting')
    if store.project(pid)['subtitles']==setting:return False
    with store.transaction():
        store.db.execute('BEGIN IMMEDIATE');ensure_available(store,snap)
        store.db.execute('UPDATE projects SET subtitles=? WHERE id=?',(setting,pid))
        store._bump(pid,'RELEASE_SUBTITLES_CHANGED',setting)
    return True
