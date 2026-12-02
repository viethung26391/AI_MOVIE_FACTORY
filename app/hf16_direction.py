"""HF16 planned direction, deterministic validation and durable correction budget.
No external code executed; no paid Muse submission in this module.
"""
from __future__ import annotations
import json, sqlite3, time, re
from pathlib import Path
from . import hf16_rules as rules, dialogue_r7 as dialogue
from .gpt_gateway_link import save
from . import hf16_continuity as continuity
from filelock import FileLock

PARTS=('location','facing','posture','weight','left_foot','right_foot','left_hand','right_hand','head','gaze','expression','mouth')
MAX_REPAIRS=5
SCHEMA='HF16_SHOT_DIRECTION_V1'
INSTRUCTION='''Return one JSON object with exactly schema, project_id, shot_id, input_sha256, duration_ms, environment_id, purpose, actors, props, camera, dialogue, constraints.
Schema is HF16_SHOT_DIRECTION_V1. Echo identity from context, duration in integer ms. purpose is a meaningful cinematic purpose. actors is an object keyed by EXACT supplied actor IDs (not names); each value contains every track named in required_tracks. Every track is a list of {"s":0,"e":400,"v":"English description"} segments, ordered, contiguous, covering [0,duration_ms), no overlaps. Use sub-second segments whenever useful; unchanged state can span longer intervals. v must describe a concrete state, no UNKNOWN or implicit HOLD. Use location anchors described in the supplied environment and scene; do not claim approval without evidence. Mouth v is SILENT, REACTING_SILENTLY, or SPEAKING:<dialogue_id>; exact speaking interval must match locked dialogue. All non-speakers remain silent. Use explicit left/right anatomical sides, physical contact, gaze, expression, body posture, feet and weight. Every actor present must be directed. props is a list of {"id":"PROP_...","description":"...","tracks":[{"s":0,"e":400,"v":{"state":"supported|held|free_motion|offscreen|consumed","contacts":[{"actor":"CHAR_...","part":"left_hand|right_hand"}],"location":"...","cause":"..."}}]}. One row per physical object; no duplicate prop IDs. Track the important props for the whole shot. A held object needs contact; a supported object needs named surface; free motion needs a cause. Offscreen and consumed need a reason, not an invented disappearance. Multi-object holds are allowed only if explicitly physically compatible in the hand directions. camera is a covering track, v describes framing, angle, move, focus. dialogue is EXACT context.locked_dialogue, including IDs, actor IDs, wording and timecode. constraints is a nonempty list of English specific locks and things that must remain unchanged. No extra dialogue. No new story beats that alter approved scene. If a shot is too complex, design a faithful simpler execution; never change locked dialogue or story. This is a plan, not observed video. Return JSON only.'''

def context_for(store,pid,sh, _memo=None):
    if _memo is None:_memo={}
    if sh['id'] in _memo:return _memo[sh['id']]
    pr=store.project(pid); sc=store.scene(pid,sh['scene_id']); cids=json.loads(sh['character_ids']); owners={x['id']:x for x in store.characters(pid)}
    if len(cids)!=len(set(cids)) or any(x not in owners for x in cids):raise ValueError('HF16 invalid actor identity')
    lines=[]; scene_lines={x['dialogue_id']:x for x in json.loads(sc['dialogues'])}
    for d in dialogue.locked(sh):
        x=scene_lines.get(d['dialogue_id']); speaker=x.get('speaker_char_id') if x else None
        if not x or speaker not in cids or x['text']!=d['text'] or any(x.get(k)!=d.get(k) for k in ('language','shot_start_ms','shot_end_ms')):raise ValueError('HF16 cannot map locked speaker '+d['dialogue_id'])
        lines.append({'id':d['dialogue_id'],'actor':speaker,'text':d['text'],'language':d['language'],'s':d['shot_start_ms'],'e':d['shot_end_ms'],'delivery':d['delivery']})
    env=next((x for x in store.environments(pid) if x['id']==sh['environment_id']),{})
    detail=json.loads(sh.get('production_json') or '{}')
    prev=next((s for s in reversed(store.shots(pid,sc['id'])) if s['position']<sh['position']),None)
    # No local media paths or secret configuration in AI request.
    context={'project_id':pid,'shot_id':sh['id'],'scene_id':sc['id'],'duration_ms':int(sh['duration_sec'])*1000,'environment_id':sh['environment_id'],'environment':{k:env.get(k,'') for k in ('name','description')},'style':pr['style'],'language':pr['language'],'aspect':pr['aspect'],'scene_title':sc['title'],'scene_script':sc['script'],'actors':{i:{k:owners[i][k] for k in ('name','description')} for i in cids},'original_prompt':sh['prompt'],'original_direction':{k:detail[k] for k in ('camera','action','lighting','audio','continuity_in','continuity_out') if k in detail},'locked_dialogue':lines,'previous_planned':{'shot_id':prev['id'],'prompt':prev['prompt']} if prev else None,'required_tracks':list(PARTS),'capabilities':rules.capabilities(store.path.parent),'rule_pack_sha256':rules.pack()[1]['rule_pack_sha256']}
    # Include an exact-current predecessor, never an arbitrary latest PASS.
    contract={'version':continuity.VERSION,'mode':'FIRST_SHOT','status':'NO_PREDECESSOR','boundary':None}
    if prev:
        prev_detail=json.loads(prev.get('production_json') or '{}')
        mode=continuity.mode(prev_detail.get('continuity_out'),detail.get('continuity_in'))
        contract.update(mode=mode,status='PREDECESSOR_MISSING',previous_shot_id=prev['id'])
        prev_ctx=context_for(store,pid,prev,_memo)
        rows=DirectionJournal(store.path.parent).rows(prev_ctx['input_sha256'])
        if rows and rows[-1]['state']=='PASS':
            obj=json.loads(rows[-1]['response'])
            if not validate(prev_ctx,obj):
                contract.update(status='PLANNED_BOUNDARY_AVAILABLE',previous_input_sha256=prev_ctx['input_sha256'],previous_response_sha256=rules.digest(obj),boundary=continuity.boundary(obj,prev_detail.get('continuity_out')))
    cut_in=re.search(r'\bCUT_IN_MS\s*=\s*(\d+)\b',str(detail.get('continuity_in','')),re.I)
    if cut_in:
        keep=int(cut_in.group(1))
        if not 0<=keep<context['duration_ms']:raise ValueError('HF16 invalid planned CUT_IN_MS')
        contract['planned_keep_in_ms']=keep
    context['continuity_contract']=contract
    # Carry earlier project prop identities with explicit provenance. Only exact
    # current-input PASS receipts from the preceding same-scene chain are eligible; no
    # registry write or alias inference from an unrelated project. The same-scene
    # predecessor chain carries its verified registry forward.
    registry={}
    from .cp07_studio_candidate import owner_path,read_owner
    marker=owner_path(store.path.parent,pid)
    if marker.is_file():
        from . import gpt_gateway_link as link
        if link.load(marker).get('ufs_prop_registry_version'):
            from .cp07_ufs_props import previous
            rows,receipt=previous(store,pid,sc['episode_id'],read_owner(store.path.parent,pid))
            registry.update({x['id']:x for x in rows})
            if receipt:
                context['ufs_prop_registry']={'sha256':receipt['sha256'],'basis':'PLANNED_VALIDATED_DIRECTION_NOT_VISUAL_MASTER',
                    'episode':receipt['episode'],'ambiguous_alias_groups':receipt['alias_groups'],'missing_shots':receipt['missing_shots']}
    if prev and contract.get('boundary'):
        registry.update({x['id']:x for x in prev_ctx.get('known_prop_registry',[])})
        for prop in obj.get('props',[]):registry.setdefault(prop['id'],{'id':prop['id'],'description':prop['description'],'source_shot':prev['id'],'input_sha256':prev_ctx['input_sha256']})
    context['known_prop_registry']=[registry[k] for k in sorted(registry)]
    # Bind only explicitly versioned new UFS owners before hashing.
    from .cp07_studio_candidate import owner_path,read_owner
    marker=owner_path(store.path.parent,pid)
    if marker.is_file():
        from . import gpt_gateway_link as link
        candidate=link.load(marker)
        if 'ufs_production_reference_version' in candidate:
            from .film_skill_recipe import production_reference
            reference=production_reference(read_owner(store.path.parent,pid),'SHOT_DIRECTION')
            if reference is not None:context['ufs_recipe_reference']=reference
    context['input_sha256']=rules.digest(context)
    _memo[sh['id']]=context
    return context

def validate(ctx,obj):
    errors=[]
    def err(code,path,message,s=None,e=None):
        if len(errors)<100:errors.append({'rule_id':code,'path':path,'message':message,'start_ms':s,'end_ms':e})
    def nonempty(x):return isinstance(x,str) and bool(x.strip()) and len(x)<=3000 and x.strip().upper() not in ('UNKNOWN','HOLD','TBD','N/A')
    duration=ctx['duration_ms']; ids=set(ctx['actors']); keys={'schema','project_id','shot_id','input_sha256','duration_ms','environment_id','purpose','actors','props','camera','dialogue','constraints'}
    if not isinstance(obj,dict):err('STRUCT.01','$','Expected a JSON object');return errors
    if set(obj)!=keys:err('STRUCT.01','$','Missing fields '+str(sorted(keys-set(obj)))+'; extra fields '+str(sorted(set(obj)-keys)))
    for k,v in {'schema':SCHEMA,**{x:ctx[x] for x in ('project_id','shot_id','input_sha256','duration_ms','environment_id')}}.items():
        if type(obj.get(k))!=type(v) or obj.get(k)!=v:err('LOCK.01',k,'Must equal locked input '+str(v))
    if not nonempty(obj.get('purpose')):err('STORY.01','purpose','State the cinematic purpose')
    def track(t,path,structured=False):
        if not isinstance(t,list) or not 1<=len(t)<=500:err('TIME.01',path,'Nonempty list of segments required');return []
        end=0; good=[]
        for i,x in enumerate(t):
            px=f'{path}[{i}]'
            if not isinstance(x,dict) or set(x)!={'s','e','v'}:err('TIME.01',px,'Exactly s, e, v required');continue
            a,b,v=x['s'],x['e'],x['v']
            if type(a) is not int or type(b) is not int or not 0<=a<b<=duration:err('TIME.01',px,'Invalid integer-ms interval');continue
            if a!=end:err('TIME.01',px,'Gap or overlap; expected start '+str(end),a,b)
            end=b
            if not (isinstance(v,dict) if structured else nonempty(v)):err('TIME.01',px,'Explicit state required',a,b)
            else:good.append(x)
        if end!=duration:err('TIME.01',path,'Track must cover end '+str(duration),end,duration)
        return good
    actors=obj.get('actors'); tracks={}
    if not isinstance(actors,dict) or set(actors)!=ids:err('PERF.01','actors','Use exactly actor IDs '+str(sorted(ids)))
    if isinstance(actors,dict):
        for i in sorted(ids):
            a=actors.get(i)
            if not isinstance(a,dict) or set(a)!=set(PARTS):err('PERF.01','actors.'+i,'All required tracks must be present; no extra tracks');continue
            tracks[i]={part:track(a[part],f'actors.{i}.{part}') for part in PARTS}
    track(obj.get('camera'),'camera')
    if obj.get('dialogue')!=ctx['locked_dialogue']:err('VOICE.01','dialogue','Copy complete locked dialogue array verbatim, including actor and timecode')
    # The exact mouth spans are checked even if GPT tries to hide speech by rewriting dialogue.
    lines=ctx['locked_dialogue']
    for i,t in tracks.items():
        mouth=t['mouth']; expected=[(x['s'],x['e'],'SPEAKING:'+x['id']) for x in lines if x['actor']==i]
        found=[]
        for x in mouth:
            v=x['v']
            if v.startswith('SPEAKING:'):
                if found and found[-1][1]==x['s'] and found[-1][2]==v:found[-1]=(found[-1][0],x['e'],v)
                else:found.append((x['s'],x['e'],v))
            elif v not in ('SILENT','REACTING_SILENTLY'):err('VOICE.01',f'actors.{i}.mouth','Invalid mouth state',x['s'],x['e'])
        if found!=expected:err('VOICE.01',f'actors.{i}.mouth','Speaking intervals must exactly match '+str(expected))
    props=obj.get('props'); seen=set(); all_contacts=[]
    if not isinstance(props,list) or len(props)>100:err('CONTACT.01','props','List of actual important props required (empty if none)');props=[]
    for j,p in enumerate(props):
        path=f'props[{j}]'
        if not isinstance(p,dict) or set(p)!={'id','description','tracks'} or not isinstance(p.get('id'),str) or not re.fullmatch(r'PROP_[A-Za-z0-9_]{1,100}',p['id']) or not nonempty(p.get('description')):err('CONTACT.01',path,'Invalid prop identity/description');continue
        if p['id'] in seen:err('CONTACT.01',path,'Duplicate prop ID '+p['id'])
        seen.add(p['id']); consumed=False; previous=None
        for x in track(p['tracks'],path+'.tracks',True):
            a,b,v=x['s'],x['e'],x['v']; st=v.get('state'); cs=v.get('contacts')
            if set(v)!={'state','contacts','location','cause'} or st not in ('held','supported','free_motion','offscreen','consumed') or not nonempty(v.get('location')) or not nonempty(v.get('cause')) or not isinstance(cs,list):err('CONTACT.01',path,'Explicit state, contacts, location, cause required',a,b);continue
            if consumed and st!='consumed':err('CONTACT.01',path,'Consumed object cannot silently reappear',a,b)
            consumed=consumed or st=='consumed'
            if st=='held' and not cs:err('CONTACT.01',path,'Held object has no contact',a,b)
            if st in ('free_motion','offscreen','consumed') and cs:err('CONTACT.01',path,'State conflicts with hand contacts',a,b)
            contact_keys=set()
            for c in cs:
                if not isinstance(c,dict) or set(c)!={'actor','part'} or not isinstance(c.get('actor'),str) or c['actor'] not in ids or c.get('part') not in ('left_hand','right_hand'):err('CONTACT.01',path,'Unknown actor or invalid anatomical hand',a,b);continue
                k=(c['actor'],c['part'])
                if k in contact_keys:err('CONTACT.01',path,'Duplicate contact',a,b)
                contact_keys.add(k);all_contacts.append((k,a,b,p['id']))
                # Deterministic check of contradictory explicit hand state, not semantic physics.
                for h in tracks.get(k[0],{}).get(k[1],[]):
                    if max(a,h['s'])<min(b,h['e']) and h['v'].strip().upper() in ('EMPTY','FREE','RELAXED_EMPTY') :err('CONTACT.01',f'actors.{k[0]}.{k[1]}','Hand declared empty while holding '+p['id'],max(a,h['s']),min(b,h['e']))
            if previous and previous[0]=='held' and st=='held' and previous[1] and contact_keys and not previous[1]&contact_keys:
                err('CONTACT.01',path,'Direct holder change without shared contact or intermediate support/free motion',a,b)
            previous=(st,contact_keys)
    if not isinstance(obj.get('constraints'),list) or not obj['constraints'] or len(obj['constraints'])>100 or not all(nonempty(x) for x in obj['constraints']):err('LOCK.01','constraints','List specific unchanged and prohibited states')
    if not errors:errors.extend(continuity.validate(ctx,obj))
    return errors

def compile_prompt(ctx,obj):
    errors=validate(ctx,obj)
    if errors:raise ValueError('HF16 invalid direction: '+str(errors[0]))
    chunks=['HF16 VALIDATED PLANNED DIRECTION. Follow the approved scene and references. This is an action plan, not observed footage. No invented speech.','STYLE: '+ctx['style'],'ENVIRONMENT: '+ctx['environment']['name']+' — '+ctx['environment']['description'],'PURPOSE: '+obj['purpose']]
    c=ctx.get('continuity_contract',{})
    if c.get('boundary') and c.get('mode')=='CONTINUOUS':chunks.append('INCOMING PLANNED SEAM: '+rules.canonical(c['boundary']))
    # Explicit times, not forced rounding; omit no authored track. Coalesce only identical adjacent states.
    for actor,tracks in obj['actors'].items():
        chunks.append('ACTOR '+actor+' '+ctx['actors'][actor]['name']+' ('+ctx['actors'][actor]['description']+')')
        for part,segments in tracks.items():chunks.append(part+': '+'; '.join(f"{x['s']}–{x['e']} ms {x['v']}" for x in segments))
    for p in obj['props']:
        chunks.append(p['id']+' '+p['description']+': '+'; '.join(f"{x['s']}–{x['e']} ms {rules.canonical(x['v'])}" for x in p['tracks']))
    chunks.append('CAMERA: '+'; '.join(f"{x['s']}–{x['e']} ms {x['v']}" for x in obj['camera']))
    chunks.append('LOCKED SPEECH — exact ordered turns, assigned speaker only; other actors listen/react silently. Keep voice identity consistent. Exact assigned speech overrides prior silent-role descriptions. Capability is not assumed verified: '+rules.canonical(obj['dialogue']))
    chunks.append('CONSTRAINTS: '+'; '.join(obj['constraints']))
    result='\n'.join(chunks)
    if len(result.encode('utf-8'))>60000:raise ValueError('HF16 prompt too large for preview; simplify direction without losing critical instructions')
    return result

class DirectionJournal:
    def __init__(self,home):
        self.root=Path(home)/'hf16';self.root.mkdir(parents=True,exist_ok=True);self.dbpath=self.root/'direction.sqlite3'
        with sqlite3.connect(self.dbpath) as db:
            db.execute('CREATE TABLE IF NOT EXISTS attempts(input_sha TEXT NOT NULL, attempt INTEGER NOT NULL, project TEXT NOT NULL, shot TEXT NOT NULL, state TEXT NOT NULL, response TEXT, findings TEXT, created REAL NOT NULL, PRIMARY KEY(input_sha,attempt))')
    def rows(self,key):
        with sqlite3.connect(self.dbpath) as db:
            db.row_factory=sqlite3.Row;return [dict(x) for x in db.execute('SELECT * FROM attempts WHERE input_sha=? ORDER BY attempt',(key,))]
    def start(self,ctx,attempt):
        with sqlite3.connect(self.dbpath) as db:db.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?,?,?)',(ctx['input_sha256'],attempt,ctx['project_id'],ctx['shot_id'],'REQUESTED',None,None,time.time()))
    def finish(self,ctx,attempt,obj,findings):
        state='PASS' if not findings else 'BLOCKED' if attempt==MAX_REPAIRS else 'REJECTED'
        with sqlite3.connect(self.dbpath) as db:db.execute('UPDATE attempts SET state=?,response=?,findings=? WHERE input_sha=? AND attempt=?',(state,rules.canonical(obj),rules.canonical(findings),ctx['input_sha256'],attempt))
        return state
    def run(self,ctx,gpt,notify=lambda x:None,stop=lambda:False):
        key=ctx['input_sha256'];folder=self.root/ctx['project_id']/ctx['shot_id']/key;folder.mkdir(parents=True,exist_ok=True)
        with FileLock(str(folder/'direction.lock'),timeout=0):
            from .cp07_direction_bridge import DirectionEndpointRouter, bind_direction
            unified=isinstance(gpt,DirectionEndpointRouter)
            bind_direction(folder,ctx,self.rows(key),gpt if unified else None)
            save(folder/'input.json',ctx)
            binding={k:getattr(gpt,k,None) for k in ('account','model','effort','pid')}
            binding_path=folder/'gpt_binding.json'
            if not getattr(gpt,'router_version',None) and binding_path.exists() and json.loads(binding_path.read_text(encoding='utf-8'))!=binding:raise ValueError('HF16 GPT selection changed; restore original account/model/effort to resume this correction budget')
            if not binding_path.exists():save(binding_path,binding)
            for attempt in range(MAX_REPAIRS+1):
                if stop():raise ValueError('HF16 paused; saved correction history')
                rows=self.rows(key);prior=next((r for r in rows if r['attempt']==attempt),None)
                if prior and prior['state']=='PASS':
                    obj=json.loads(prior['response']);prompt=compile_prompt(ctx,obj);save(folder/'validated.json',obj);save(folder/'compiled_prompt.json',{'prompt':prompt,'sha256':rules.digest(prompt),'state':'PLANNED_NOT_SUBMITTED'});return obj,prompt
                if prior and prior['state']=='REFUSED':raise ValueError('MUSE_REFUSED · '+str(prior['response'])[:450]+' · Không tự gửi lại')
                if prior and prior['state']=='BLOCKED':raise ValueError('HF16 BLOCKED: 5 corrections exhausted; '+prior['findings'][:450])
                if prior and prior['state']=='REJECTED':continue
                prev=next((r for r in rows if r['attempt']==attempt-1),None)
                task='SHOT_DIRECTION' if attempt==0 else 'DIRECTION_FIX'
                if prior and prior['state']=='REQUESTED' and getattr(gpt,'router_version',None):
                    # FIX01B/C receipts can predate outbound_prompt/logical_key evidence.
                    # Never blindly generate a fresh provider request for an unresolved old direction
                    # while a refusal receipt for this task cannot be correlated to its exact input.
                    from .hf16_ai_router import text_receipts
                    unbound=[r for r in text_receipts(self.root.parent,ctx['project_id']) if r.get('task')==task and r.get('semantic_state')=='REFUSED' and not isinstance(r.get('outbound_prompt'),str)]
                    if unbound:raise ValueError('MUSE_REFUSED_HISTORY_UNBOUND · Đối soát receipt cũ '+unbound[0]['id'][:12]+'; không tự gửi lại Direction')
                payload={'direction_input':ctx,'attempt':attempt,'max_corrections':MAX_REPAIRS}
                if prev:payload.update(previous=json.loads(prev['response']),findings=json.loads(prev['findings']))
                if not prior:self.start(ctx,attempt)
                notify(f"{ctx['shot_id']} · AI {'chỉ đạo' if attempt==0 else 'sửa '+str(attempt)+'/5'}")
                # GPTTransport uses the deterministic request key; restart polls same job.
                try:
                    instruction=INSTRUCTION+'\n'+continuity.INSTRUCTION+('\nCorrect every listed finding; preserve all locked input.' if attempt else '')
                    if unified:obj=gpt.run_attempt(task,payload,instruction,new_attempt=prior is None,stop=stop)
                    else:obj=gpt.run(task,payload,instruction)
                except Exception as ex:
                    from .hf16_ai_router import MuseRefused
                    if isinstance(ex,MuseRefused):
                        response={'job_id':ex.job_id,'provider':'MUSE','response':ex.response}
                        findings=[{'rule_id':'AI.REFUSED','path':'provider','message':'Provider declined; no automatic resubmission'}]
                        with sqlite3.connect(self.dbpath) as db:db.execute('UPDATE attempts SET state=?,response=?,findings=? WHERE input_sha=? AND attempt=?',('REFUSED',rules.canonical(response),rules.canonical(findings),key,attempt))
                        save(folder/f'attempt_{attempt}.json',{'state':'REFUSED','response':response,'findings':findings});raise
                    # A malformed completed AI response is a correction candidate, transport errors remain unresolved.
                    if isinstance(ex,(json.JSONDecodeError,)) or str(ex) in ('Duplicate JSON key','Nonfinite JSON','Expected JSON object','AI response size invalid'):
                        obj={'invalid_response':str(ex)}
                    else:raise
                findings=validate(ctx,obj)
                if not findings:
                    try:prompt=compile_prompt(ctx,obj)
                    except ValueError as ex:findings=[{'rule_id':'MUSE.01','path':'prompt','message':str(ex)}]
                state=self.finish(ctx,attempt,obj,findings);save(folder/f'attempt_{attempt}.json',{'state':state,'response':obj,'findings':findings})
                if state=='PASS':save(folder/'validated.json',obj);save(folder/'compiled_prompt.json',{'prompt':prompt,'sha256':rules.digest(prompt),'state':'PLANNED_NOT_SUBMITTED'});notify(ctx['shot_id']+' · Validator PASS (planned only)');return obj,prompt
                if state=='BLOCKED':raise ValueError('HF16 BLOCKED after 5 corrections: '+rules.canonical(findings)[:450])
            raise ValueError('HF16 correction budget exhausted')

def require_production_boundary(ctx):
    c=ctx.get('continuity_contract',{})
    if c.get('mode')=='CONTINUOUS' and not c.get('boundary'):
        raise ValueError('HF16: continuous predecessor has no current validated direction: '+str(c.get('previous_shot_id')))

def approved(store,pid,shot):
    ctx=context_for(store,pid,shot);require_production_boundary(ctx);rows=DirectionJournal(store.path.parent).rows(ctx['input_sha256'])
    if not rows or rows[-1]['state']!='PASS':raise ValueError('HF16 chưa có chỉ đạo hợp lệ; dùng Test chỉ đạo 1 Shot trước hoặc Tạo Full Film để tự xử lý.')
    obj=json.loads(rows[-1]['response']);return obj,compile_prompt(ctx,obj)

def prepare(store,pid,shot,gpt,notify=lambda x:None,stop=lambda:False):
    return DirectionJournal(store.path.parent).run(context_for(store,pid,shot),gpt,notify,stop)
