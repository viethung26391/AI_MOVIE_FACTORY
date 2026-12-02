"""Checkpointed series outline and episode drafts before native package compilation.
Creative decisions remain with the selected AI. Existing Router owns all sends.
This does not authorize incremental import or edits to completed footage.
"""
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_ufs_batch import validate_episode_coverage

VERSION='UFS_SERIAL_AUTHOR_V1'
OVERVIEW=('story','world','characters','environments','props','voices','sound')
OUTLINE='UFS_SERIES_OUTLINE_V1'
EPISODE='UFS_EPISODE_DRAFT_V1'


def text(value,limit=24000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise RouteError('UFS_SERIAL_AUTHOR_TEXT')
    return value


def validate_outline(value,count):
    if not isinstance(value,dict) or set(value)!={'schema','overview','episodes'} or value['schema']!=OUTLINE:
        raise RouteError('UFS_SERIAL_AUTHOR_OUTLINE')
    overview=value['overview'];rows=value['episodes']
    if not isinstance(overview,dict) or set(overview)!=set(OVERVIEW) or not isinstance(rows,list):
        raise RouteError('UFS_SERIAL_AUTHOR_OUTLINE')
    for k in OVERVIEW:text(overview[k])
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'episode_id','story','continuity_in','continuity_out'}:
            raise RouteError('UFS_SERIAL_AUTHOR_EPISODE_SCHEMA')
        for k in ('story','continuity_in','continuity_out'):text(row[k],6000)
    ids=validate_episode_coverage(rows,count)
    if [x['episode_id'] for x in rows]!=ids:raise RouteError('UFS_SERIAL_AUTHOR_OUTLINE_ORDER')
    return value


def validate_episode(value,ep,seen):
    if (not isinstance(value,dict) or set(value)!={'schema','episode_id','scenes','carry_out'}
        or value['schema']!=EPISODE or value['episode_id']!=ep or not isinstance(value['scenes'],list) or not value['scenes']):
        raise RouteError('UFS_SERIAL_AUTHOR_EPISODE_SCOPE')
    text(value['carry_out'],12000);new=set()
    for sc in value['scenes']:
        if (not isinstance(sc,dict) or set(sc)!={'id','script','continuity','priority'} or type(sc['priority']) is not bool):
            raise RouteError('UFS_SERIAL_AUTHOR_SCENE_SCHEMA')
        sid=require_id(sc['id'])
        if sid in seen or sid in new:raise RouteError('UFS_SERIAL_AUTHOR_SCENE_DUPLICATE')
        new.add(sid);text(sc['script']);text(sc['continuity'])
    return new


def draft_series(client,folder,base_id,ctx,notify,dispatch):
    count=ctx['project']['episodes']
    if type(count) is not int or not 1<=count<=1000:raise RouteError('UFS_SERIAL_AUTHOR_COUNT')
    if ctx['task_contract'].get('scope_scenes'):raise RouteError('UFS_SERIAL_AUTHOR_NEW_SCOPE_REQUIRED')
    def stage(name,data,prompt):
        if getattr(client,'draft_context_version',None) is not None:
            from .cp07_screenplay_context import compact
            data,_=compact(data,prompt)
        return dispatch(client,folder,base_id,name,'SCREENPLAY',data,prompt)
    instruction=('Create only the concise season/series outline, not detailed scripts. Preserve every explicit user lock and supplied facts. '
                 'Return exactly {"schema":"UFS_SERIES_OUTLINE_V1","overview":{"story":"...","world":"...","characters":"...","environments":"...","props":"...","voices":"...","sound":"..."},'
                 '"episodes":[{"episode_id":"S01E01","story":"...","continuity_in":"...","continuity_out":"..."}]}. '
                 'Include exactly the requested number of distinct episodes in chronological order; contiguous two-digit season/episode IDs starting at S01E01. No claims of observed footage or approval.')
    notify('UFS · lập đề cương phim bộ')
    outline,provider=stage('UFS_OUTLINE',ctx,instruction);outline=validate_outline(outline,count)
    scenes=[];seen=set();previous=None;history=[];outline_sha=digest(outline)
    for row in outline['episodes']:
        ep=row['episode_id'];notify('UFS · biên kịch chi tiết '+ep)
        data=dict(ctx,ufs_episode_scope={'schema':VERSION,'episode_id':ep,'outline_sha256':outline_sha,
                  'overview':outline['overview'],'episode_outline':row,'previous_authored_carry':previous,
                  'used_scene_ids':sorted(seen),'episode_count':count})
        prompt=('Write ONLY the scoped episode as a detailed creative draft. Use the same series bible, fixed character identities, user requirements and facts. '
                'The previous_authored_carry is the preceding AI draft, NOT observed footage. Do not claim it was filmed. Preserve continuity and leave later episodes outside this request. '
                'Return exactly {"schema":"UFS_EPISODE_DRAFT_V1","episode_id":"echo","scenes":[{"id":"unique scene ID","script":"story, action, dialogue with speakers, shot intentions and durations","continuity":"specific entrances, exits and asset identities","priority":true}],"carry_out":"concise exact state at episode end for the next author"}. '
                'Respect the project language and flexible duration; no forced dialogue quota. Do not reuse any used_scene_ids. No approval or media generation.')
        value,source=stage('UFS_EP_'+ep,data,prompt);seen.update(validate_episode(value,ep,seen))
        sha=digest(value);previous={'episode_id':ep,'draft_sha256':sha,'carry_out':value['carry_out']}
        history.append({'episode_id':ep,'provider':source,'draft_sha256':sha,'scene_ids':[s['id'] for s in value['scenes']]})
        scenes.extend(dict(s,episode_id=ep) for s in value['scenes'])
    draft={'schema':'HF16_CINEMA_DRAFT_V1','overview':outline['overview'],'scenes':scenes}
    proof={'schema':VERSION,'outline_sha256':outline_sha,'outline_provider':provider,'episodes':history,
           'draft_sha256':digest(draft),'basis':'AUTHORED_DRAFTS_BEFORE_PRODUCTION_NOT_OBSERVED_FOOTAGE'}
    return draft,provider,proof
