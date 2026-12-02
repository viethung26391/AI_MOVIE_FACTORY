"""P3B2C3A: explicit single-capsule integration at DirectionJournal.
No new send path, no change to locked direction input or correction count.
Optional automatic partition uses separately labelled AI advisory evidence.
"""
from pathlib import Path
from copy import deepcopy
from . import hf16_rules
from .cp07_intelligence import TRANSPORT_LIMIT,require
from .cp07_unified_router import digest,require_id,RouteError
from .cp07_adaptive_capsule import size
from .cp07_series_memory import snapshot,capsule,previous_episode
from .storage import re_episode

class SeriesDirection:
    def __init__(self,home,db_path,pid,*,required_episodes=(),limit=400000,
                 optional_bytes=128000,skill_reserve_bytes=32000,include_local_evidence=True,
                 automatic_partition=False,max_parallel_parts=1,allow_completed_progress_reuse=False,serial_owner_sha=None):
        self.home=Path(home).resolve();self.db_path=Path(db_path).resolve();self.pid=require_id(pid)
        require(self.db_path.is_file(),'SERIES_DIRECTION_DB_MISSING')
        require(isinstance(required_episodes,(list,tuple)) and all(isinstance(x,str) and re_episode(x) for x in required_episodes),'SERIES_DIRECTION_DEPENDENCIES')
        require(type(limit) is int and 1<=limit<=TRANSPORT_LIMIT
                and type(optional_bytes) is int and 0<=optional_bytes<=TRANSPORT_LIMIT
                and type(skill_reserve_bytes) is int and 0<=skill_reserve_bytes<=TRANSPORT_LIMIT
                and type(include_local_evidence) is bool and type(automatic_partition) is bool,'SERIES_DIRECTION_CONFIG')
        self.required_episodes=tuple(sorted(set(required_episodes)));self.limit=limit
        self.optional_bytes=optional_bytes;self.skill_reserve_bytes=skill_reserve_bytes
        self.include_local_evidence=include_local_evidence
        self.automatic_partition=automatic_partition
        require(type(max_parallel_parts) is int and 1<=max_parallel_parts<=10,'SERIES_PARALLEL_LIMIT')
        self.max_parallel_parts=max_parallel_parts
        require(type(allow_completed_progress_reuse) is bool,'SERIES_DIRECTION_CONFIG')
        self.allow_completed_progress_reuse=allow_completed_progress_reuse
        from .gpt_gateway_link import SHA
        require(serial_owner_sha is None or (isinstance(serial_owner_sha,str) and SHA.fullmatch(serial_owner_sha) and include_local_evidence),'UFS_SERIAL_CONTINUITY_CONFIG')
        self.serial_owner_sha=serial_owner_sha

    def _source(self,ctx):
        require(ctx['project_id']==self.pid,'SERIES_DIRECTION_PROJECT')
        # Derive episode from exact current Studio scene/shot, never guess from ID.
        source=snapshot(self.db_path,self.pid)
        matched=[(ep,sc,sh) for ep,row in source['episodes'].items() for sc in row['scenes']
                 for sh in sc['shots'] if sh['id']==ctx['shot_id'] and sc['id']==ctx.get('scene_id')]
        require(len(matched)==1,'SERIES_DIRECTION_SHOT_SCOPE')
        ep,sc,sh=matched[0]
        require(sc['script']==ctx.get('scene_script') and sh['prompt']==ctx.get('original_prompt')
                and sh['duration_sec']*1000==ctx['duration_ms'],'SERIES_DIRECTION_INPUT_STALE')
        scope=[];required=list(self.required_episodes);serial_prev=None
        if self.serial_owner_sha is not None:
            from .cp07_ufs_episode_context import dependencies
            required,serial_prev=dependencies(source['episodes'],ep,required)
        if self.include_local_evidence:
            prev=previous_episode(ep);scope=sorted({ep,*required,*([prev] if prev else [])})
            source=snapshot(self.db_path,self.pid,evidence_home=self.home,evidence_episode_ids=scope)
            # Check again against the evidence-enriched snapshot.
            scenes=[s for s in source['episodes'].get(ep,{}).get('scenes',[]) if s['id']==sc['id']]
            require(len(scenes)==1 and scenes[0]['script']==ctx['scene_script'],'SERIES_DIRECTION_INPUT_STALE')
            shots=[s for s in scenes[0]['shots'] if s['id']==sh['id']]
            require(len(shots)==1 and shots[0]['prompt']==ctx['original_prompt']
                    and shots[0]['duration_sec']*1000==ctx['duration_ms'],'SERIES_DIRECTION_INPUT_STALE')
        # Use the actual Direction context builder as the authoritative lock
        # check, including actors, dialogue, prior planned continuity and rules.
        from .storage import Store
        from .hf16_direction import context_for
        db=Store(self.db_path,recover_progress=False)
        try:
            actual=context_for(db,self.pid,db.shot(self.pid,ctx['shot_id']))
        finally:db.close()
        require(actual==ctx,'SERIES_DIRECTION_INPUT_STALE')
        require(set(required)<=set(source['episodes']),'SERIES_MEMORY_DEPENDENCY_MISSING')
        binding={'schema':'CP07_SERIES_DIRECTION_BINDING_V1','source_sha256':source['sha256'],
                 'episode_id':ep,'required_episodes':required,'evidence_episode_ids':scope,
                 'limit_bytes':self.limit,'optional_bytes':self.optional_bytes,
                 'skill_reserve_bytes':self.skill_reserve_bytes,'include_local_evidence':self.include_local_evidence}
        if self.serial_owner_sha is not None:
            from .cp07_ufs_episode_context import predecessor_context
            binding['serial_continuity']=predecessor_context(self.home,self.pid,self.serial_owner_sha,source,ep,serial_prev)
        if self.automatic_partition:binding['automatic_partition']=True
        if self.allow_completed_progress_reuse:
            binding['completed_progress_reuse']=True
            binding['planned_sha256']=planned_digest(source)
        return source,binding

    def binding(self,ctx):
        return self._source(ctx)[1]

    def assert_current(self,ctx,binding):
        require(self.binding(ctx)==binding,'SERIES_DIRECTION_SOURCE_CHANGED')
        return True

    def enrich(self,task,payload,instruction,binding):
        require(task in ('SHOT_DIRECTION','DIRECTION_FIX') and
                'series_context' not in payload and 'series_envelope_limit_bytes' not in payload,'SERIES_DIRECTION_TASK')
        source,actual=self._source(payload['direction_input'])
        require(actual==binding,'SERIES_DIRECTION_SOURCE_CHANGED')
        combined=dict(deepcopy(payload),series_context={},series_envelope_limit_bytes=self.limit)
        if 'serial_continuity' in binding:combined['serial_continuity']=deepcopy(binding['serial_continuity'])
        base={'instruction':instruction,'context':combined,'curated_rules':hf16_rules.route(task)}
        available=self.limit-(size(base)-size({}))
        require(available>0,'SERIES_DIRECTION_MANDATORY_TOO_LARGE')
        args=dict(required_episodes=binding['required_episodes'],limit=available)
        _,minimum=capsule(source,binding['episode_id'],optional_budget_bytes=0,**args)
        remaining=available-minimum['body_bytes']
        allowance=min(self.optional_bytes,max(0,remaining-self.skill_reserve_bytes))
        series,_=capsule(source,binding['episode_id'],optional_budget_bytes=allowance,**args)
        combined['series_context']=series
        require(size(dict(base,context=combined))<=self.limit,'SERIES_DIRECTION_FINAL_BUDGET')
        return combined

    def enrich_partition(self,core,task,payload,instruction,binding,policy,*,stop=None):
        """Retain the exact target scene, common master/index and original
        direction locks; older mandatory records are processed in full by the
        advisory stages, not re-sent in full to the final direction specialist.
        No final artistic approval is inferred from advice coverage.
        """
        require(self.automatic_partition,'SERIES_DIRECTION_PARTITION_DISABLED')
        ctx=payload['direction_input']
        source,actual=self._source(ctx)
        require(actual==binding,'SERIES_DIRECTION_SOURCE_CHANGED')
        ep=binding['episode_id']
        from .cp07_series_partition import inputs
        from .cp07_series_advice import run
        # Stable across correction attempts: advice concerns the unchanged
        # direction input rather than the previous invalid AI response.
        advisory_context={'direction_input':ctx}
        if 'serial_continuity' in binding:advisory_context['serial_continuity']=deepcopy(binding['serial_continuity'])
        advisory_instruction=('Provide continuity evidence for this exact locked Shot. '
                              'Keep planned and recorded observations distinct; '
                              'do not change screenplay, characters, dialogue or timecodes.')
        args=dict(required_episodes=binding['required_episodes'],task='SHOT_DIRECTION',
                  context=advisory_context,instruction=advisory_instruction,limit=self.limit)
        manifest,common,units,_=inputs(source,ep,**args)
        target_uid=ep+'/SCENE/'+ctx['scene_id']
        require(target_uid in units,'SERIES_DIRECTION_PARTITION_TARGET')
        compact={'schema':'CP07_DIRECTION_PARTITION_CONTEXT_V1',
                 'basis':'AI_ADVICE_NOT_RAW_HISTORY_OR_VERIFIED_FOOTAGE',
                 'source_sha256':source['sha256'],'manifest_sha256':manifest['sha256'],
                 'common':common,'target_scene':units[target_uid]['value'],
                 'advisory_rows':[],'synthesis_sha256':'0'*64}
        outbound=dict(deepcopy(payload),series_context=compact,series_envelope_limit_bytes=self.limit)
        if 'serial_continuity' in binding:outbound['serial_continuity']=deepcopy(binding['serial_continuity'])
        def envelope_bytes():
            return size({'instruction':instruction,'context':outbound,'curated_rules':hf16_rules.route(task)})
        require(envelope_bytes()<=self.limit,'SERIES_DIRECTION_PARTITION_FINAL_MANDATORY_TOO_LARGE')
        result=run(core,self.db_path,self.pid,'DIRSP_'+ctx['input_sha256'],ep,
                   context=advisory_context,instruction=advisory_instruction,
                   mode=policy['mode'],enabled_providers=policy['enabled_providers'],priority=policy['priority'],
                   required_episodes=binding['required_episodes'],limit=self.limit,
                   evidence_home=self.home if binding['evidence_episode_ids'] else None,
                   evidence_episode_ids=binding['evidence_episode_ids'],
                   expected_source_sha256=binding['source_sha256'],
                   extra_preflight=lambda:self.assert_current(ctx,binding),
                   stop=stop,max_parallel_parts=self.max_parallel_parts)
        require(result['source_sha256']==source['sha256'] and result['manifest_sha256']==manifest['sha256']
                and result['state']=='ADVISORY_ONLY' and not result['raw_source_replaced'],
                'SERIES_DIRECTION_PARTITION_ADVICE_BINDING')
        compact['advisory_rows']=deepcopy(result['synthesis']['rows'])
        compact['synthesis_sha256']=digest(result['synthesis'])
        require(envelope_bytes()<=self.limit,'SERIES_DIRECTION_PARTITION_FINAL_TOO_LARGE')
        self.assert_current(ctx,binding)
        return outbound


def planned_digest(source):
    """Creative projection, distinct from full evidence snapshot. Keep all
    scripts, dialogue, master descriptions, voice profiles, shot directions
    and reference IDs. Exclude only observed production status/revision/QC.
    This is NOT an assertion that historic footage/QC remains current.
    """
    project={k:v for k,v in source['project'].items() if k!='revision'}
    masters={k:[{a:b for a,b in row.items() if a not in ('status','revision')}
                for row in rows] for k,rows in source['masters'].items()}
    episodes={}
    for ep,row in source['episodes'].items():
        scenes=[]
        for sc in row['scenes']:
            item={k:v for k,v in sc.items() if k not in ('shots','script_rev','board_rev','video_rev','a_rev','b_rev','c_rev','recorded_approval_evidence')}
            item['shots']=[{k:v for k,v in sh.items() if k not in ('status','qc_note','media_hash','actual_local_evidence','recorded_muse_evidence')}
                           for sh in sc['shots']]
            scenes.append(item)
        episodes[ep]=scenes
    return digest({'schema':'CP07_DIRECTION_PLANNED_V1','project':project,'masters':masters,
                   'voice_profiles':source['voice_profiles'],'episodes':episodes})

def completed_binding_matches(old,new):
    if not isinstance(old,dict) or not isinstance(new,dict):return False
    if not isinstance(old.get('series_binding'),dict) or not isinstance(new.get('series_binding'),dict):return False
    a=old['series_binding'];b=new['series_binding']
    if a.get('completed_progress_reuse') is not True or b.get('completed_progress_reuse') is not True:return False
    from . import gpt_gateway_link as link
    if not all(isinstance(v.get('planned_sha256'),str) and link.SHA.fullmatch(v['planned_sha256']) and
               isinstance(v.get('source_sha256'),str) and link.SHA.fullmatch(v['source_sha256']) for v in (a,b)):return False
    return ({k:v for k,v in old.items() if k!='series_binding'}=={k:v for k,v in new.items() if k!='series_binding'}
            and {k:v for k,v in a.items() if k!='source_sha256'}=={k:v for k,v in b.items() if k!='source_sha256'})
