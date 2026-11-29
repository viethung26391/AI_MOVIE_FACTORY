"""Scoped advisory collaboration within the existing revision intent lock.

PRO uses specialist-selected priority scenes; CINEMA MAX consults every selected
scene. No unselected scene can enter a consultation stage as its target.
All results are text, with stable stage receipts and no automatic resend.
"""
from .cp07_screenplay_collaboration import dispatch_stage,AUTHORITY
from .hf16_collaboration import validate_draft,validate_advice,DRAFT_CONTRACT,ADVICE
from .cp07_unified_router import digest,RouteError

def consult_revision(bound,context):
    ep=bound.endpoint
    level=ep.collaboration_level
    if level=='FAST':return {'mode':'FAST'}
    snap=context['snapshot']
    if digest(snap)!=bound.parent or context['parent_sha256']!=bound.parent:
        raise RouteError('REVISION_COLLABORATION_PARENT_MISMATCH')
    scope=context['scope_scenes']
    if not scope or len(set(scope))!=len(scope):
        raise RouteError('REVISION_COLLABORATION_SCOPE')
    plan=snap['plan']
    scenes=[s for s in plan['scenes'] if s['key'] in scope]
    if {s['key'] for s in scenes}!=set(scope):raise RouteError('REVISION_COLLABORATION_SCOPE')
    payload={'identity':snap['identity'],'parent_sha256':bound.parent,
             'scope_scenes':scope,'selected_findings':context['selected_findings'],
             'user_note':context['user_note'],'screenplay':snap['screenplay'],
             'selected_scenes':scenes,
             'selected_shots':[s for s in plan['shots'] if s['scene_key'] in scope],
             'research_evidence':context['research_evidence']}
    base='REV_'+bound.key
    root=bound.marker.parent
    draft,provider=dispatch_stage(ep,root,base,'COLLAB_DRAFT','SCREENPLAY',payload,
        AUTHORITY+'\n'+DRAFT_CONTRACT+
        '\nThis is a revision draft, not a new movie. Return exactly the selected existing scene keys as scenes[].id. '
        'Preserve all other scenes and locked content. In PRO select at least one priority scene. No new facts or topology.')
    draft=validate_draft(draft)
    if {s['id'] for s in draft['scenes']}!=set(scope):
        raise RouteError('REVISION_COLLABORATION_DRAFT_SCOPE')
    targets=draft['scenes'] if level=='CINEMA MAX' else [s for s in draft['scenes'] if s['priority']]
    if not targets:raise RouteError('REVISION_COLLABORATION_PRIORITY_REQUIRED')
    rows=[]
    for scene in targets:
        sc=next(s for s in scenes if s['key']==scene['id'])
        evidence={'parent_sha256':bound.parent,'identity':snap['identity'],
                  'scene':scene,'original_scene':sc,
                  'original_shots':[s for s in payload['selected_shots'] if s['scene_key']==scene['id']],
                  'selected_findings':[x for x in context['selected_findings'] if x['scene_key']==scene['id']],
                  'story':draft['overview']['story'],'user_note':context['user_note'],
                  'facts':context['research_evidence'].get('facts',[])}
        advice,source=dispatch_stage(ep,root,base,'COLLAB_SC_'+digest(scene['id'])[:32],
             'SCENE_CONSULTATION',evidence,AUTHORITY+'\nAdvise only this selected scene. Preserve user locks and existing facts.\n'+ADVICE,muse_only=True)
        rows.append({'scene_id':scene['id'],'provider':source,'advice':validate_advice(advice)})
    return {'mode':level,'status':'TEXT_ADVISORY_ONLY','draft_provider':provider,'draft':draft,
            'muse_proposal':rows,'final_authority':'Selected revision specialist owns the final creative decision. No approval or application.'}
