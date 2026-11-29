"""HF16 FIX02 planned seam contracts. Never equate planned state with actual footage.
A deterministic predecessor receipt is bound into the next input hash. Legacy
PASS rows remain history and cannot silently satisfy the new contract.
"""
from __future__ import annotations
import re

VERSION='HF16_CONTINUITY_V1'
# Mouth timing is governed independently by the exact dialogue lock. Camera
# motion can legitimately be reframed across an edit; compare it in QC.
LOCK_TRACKS=('location','facing','posture','weight','left_foot','right_foot','left_hand','right_hand','head','gaze','expression')

def mode(previous_out,current_in):
    a=re.sub(r'^\s*CUT_IN_MS\s*=\s*\d+\s*[;|,]?\s*','',str(current_in or ''),flags=re.I);b=str(previous_out or '')
    if re.match(r'^\s*\[DISCONTINUOUS\s*:',a,re.I):return 'DISCONTINUOUS'
    if re.match(r'^\s*\[CONTINUOUS\]',a,re.I):return 'CONTINUOUS'
    if re.search(r'\b(?:seam|continuous|continues?|hidden join|match.on.action|same motion)\b',a+' '+b,re.I):return 'CONTINUOUS'
    return 'UNCLASSIFIED'

def at(track,ms):
    return next(x['v'] for x in track if x['s']<=ms<x['e'])

def boundary(obj,continuity_out):
    """Use explicit planned seam if present; otherwise source-end sample, labelled.
    CUT_OUT_MS denotes an exclusive cut boundary. Sample just before it.
    Never select a real media cut here.
    """
    duration=obj['duration_ms'];m=re.search(r'\bCUT_OUT_MS\s*=\s*(\d+)\b',str(continuity_out or ''),re.I)
    cut=int(m.group(1)) if m else duration
    if not 0<cut<=duration:raise ValueError('HF16 invalid planned CUT_OUT_MS')
    ms=cut-1
    return {'shot_id':obj['shot_id'],'cut_ms':cut,'sample_ms':ms,'basis':'EXPLICIT_PLANNED_CUT' if m else 'SOURCE_END_FALLBACK_NOT_VERIFIED_SEAM','actors':{aid:{part:at(tracks[part],ms) for part in LOCK_TRACKS} for aid,tracks in obj['actors'].items()},'props':{p['id']:{'description':p['description'],'v':at(p['tracks'],ms)} for p in obj['props']},'camera':at(obj['camera'],ms)}

def validate(ctx,obj):
    c=ctx.get('continuity_contract') or {};prior=c.get('boundary')
    errors=[]
    def err(path,msg):errors.append({'rule_id':'CROSS_SHOT.01','path':path,'message':msg,'start_ms':0,'end_ms':None})
    # Registry checks exact descriptor collisions only; no fuzzy identity inference.
    for p in obj.get('props',[]):
        desc=' '.join(p['description'].casefold().split())
        for known in ctx.get('known_prop_registry',[]):
            if known['id']!=p['id'] and desc==' '.join(known['description'].casefold().split()):
                err('props.'+p['id'],'Known physical object description already uses ID '+known['id']+'; reuse that ID, or describe a genuinely distinct object explicitly.')
    if c.get('mode')!='CONTINUOUS' or not prior:return errors[:100]
    actors=obj.get('actors',{}); shared=set(actors)&set(prior['actors']);keep=c.get('planned_keep_in_ms',0)
    # The first segment must explicitly preserve the incoming state, then may
    # describe motion using THEN. No artificial mandatory hold duration.
    for aid in sorted(shared):
        for part,expected in prior['actors'][aid].items():
            try:actual=at(actors[aid][part],keep)
            except (KeyError,IndexError,TypeError,StopIteration):continue # structural validator handles it
            if actual!=expected and not (isinstance(actual,str) and actual.startswith(expected+'\nTHEN: ')):
                err(f'actors.{aid}.{part}[0].v','Start from exact incoming planned state, then describe motivated movement: '+expected)
    props={p['id']:p for p in obj.get('props',[]) if isinstance(p,dict) and 'id' in p}
    for pid,p in sorted(prior['props'].items()):
        old=p['v'];contacts=old['contacts']; shared_contact=any(x['actor'] in shared for x in contacts)
        # Offscreen/consumed objects remain in the registry. Do not demand a
        # new visible depiction, but a consumed ID may not reappear.
        if pid not in props:
            if old['state'] not in ('offscreen','consumed') or shared_contact:
                err('props','Missing incoming physical object '+pid+'; keep its ID and track it (offscreen if appropriate).')
            continue
        try:new=at(props[pid]['tracks'],keep)
        except (KeyError,IndexError,TypeError):continue
        if old['state']=='consumed' and new['state']!='consumed':err('props.'+pid,'Consumed object cannot reappear.')
        if shared_contact or new['state']!='offscreen':
            oldc=sorted((x['actor'],x['part']) for x in contacts);newc=sorted((x['actor'],x['part']) for x in new['contacts'])
            if oldc!=newc:err('props.'+pid+'.contacts','Incoming contact must match prior state: '+str(contacts))
            if old['state']!=new['state'] and not (old['state']=='offscreen' and new['state']=='supported' and not contacts):err('props.'+pid+'.state','Incoming physical state must match '+old['state'])
        if new['location']!=old['location']:err('props.'+pid+'.location','Keep the exact incoming physical location: '+old['location'])
    return errors[:100]

INSTRUCTION='''FIX02 CONTINUITY: direction_input.continuity_contract is a versioned planned predecessor receipt. For CONTINUOUS with a boundary, each shared actor's non-mouth track v at planned_keep_in_ms (or t=0 if absent) must equal the exact incoming v, or begin with that exact text followed by a newline and THEN: plus motivated movement. This is a start-state assertion, not a mandatory hold. Do not silently contradict that state in the continuation. Keep incoming visible prop IDs, state, physical location and contacts; for a prop leaving view use offscreen without moving it, retaining its physical location. Reuse known prop IDs from known_prop_registry (prior planned evidence, not approved physical media). Never alias the same object. A distinct object needs a distinct identity and description. The preceding camera is context, not a demand to keep identical framing. The prior state is PLANNED, not observed. Never claim a Master is approved unless actual approval evidence was supplied. A source-end fallback is not a measured cut. UNCLASSIFIED means continuity has not been certified. Do not invent a new scene or change dialogue.'''
