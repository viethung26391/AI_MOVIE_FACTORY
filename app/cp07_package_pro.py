"""Package PRO: read-only verified source, explicit fragment contract, local assembly.

This is not a retry path. No network, router invocation, provider change,
checkpoint mutation, proposal or production approval. Missing creative fields
must be supplied explicitly; no synthetic directions or placeholder assets.
"""
import argparse,io,json,re,tempfile,zipfile
from copy import deepcopy
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,require_id,RouteError
from .cp07_native_monitor import read,load
from .cp07_saved_draft_review import preview

VERSION='CP07_PACKAGE_PRO_V1'
REQUIRED_DOCS={'script/story_bible.md','script/screenplay.md','script/continuity.md',
               'script/audio_plan.md','qc/checklist.json','skills/skill_report.json'}
OPTIONAL_DOCS={'script/episodes.json','subtitle/draft_vi.srt','subtitle/draft_en.srt'}
META={'schema_version','workflow_version','project_id','request_id','base_revision','task_type',
      'production_readiness','missing_requirements','assets','dialogue_policy'}
GLOBAL_FIELDS={'characters','environments','subtitle_mode','assumptions','dialogue_review'}

def need(ok,code):
    if not ok:raise RouteError(code)

def dialogue_locks(draft):
    """Only the explicit DLGnnn source grammar is recognized. Never guess speech."""
    rows={};seen=set()
    for scene in draft['scenes']:
        sid=require_id(scene['id']);script=scene['script']
        m=re.search(r'\bDialogue:\s*(.*?)\s+Shots:',script,re.S)
        need(m is not None,'PACKAGE_PRO_DIALOGUE_SCOPE_REQUIRES_EXPLICIT_MAPPING')
        chunk=m.group(1).strip()
        if chunk.casefold() in ('none','no dialogue','none.','no dialogue.'):
            rows[sid]=[];continue
        matches=list(re.finditer(r'\b(DLG[0-9]+)\s+-\s+([^:\n]+):\s*',chunk))
        need(bool(matches) and not chunk[:matches[0].start()].strip(),'PACKAGE_PRO_DIALOGUE_MAPPING_REQUIRED')
        out=[]
        for i,a in enumerate(matches):
            end=matches[i+1].start() if i+1<len(matches) else len(chunk)
            text=chunk[a.end():end].strip()
            did=a.group(1);speaker=a.group(2).strip()
            need(bool(text and speaker) and did not in seen,'PACKAGE_PRO_DIALOGUE_LOCK_INVALID')
            seen.add(did);out.append({'dialogue_id':did,'speaker':speaker,'text':text})
        rows[sid]=out
    return rows

def make_plan(identity,task,draft,advice):
    """Pure planning; stores source exactly, not a generated screenplay."""
    from .hf16_collaboration import validate_draft
    validate_draft(draft)
    ids=[require_id(s['id']) for s in draft['scenes']]
    need(len(ids)==len(set(ids)),'PACKAGE_PRO_SCENE_DUPLICATE')
    need(len(ids)<=100,'PACKAGE_PRO_SCENE_LIMIT')
    need(isinstance(task.get('dialogue_policy'),dict),'PACKAGE_PRO_DIALOGUE_POLICY')
    locks=dialogue_locks(draft)
    need(set(advice)<=set(ids),'PACKAGE_PRO_ADVICE_SCOPE')
    stages=[{'stage_id':'GLOBAL','kind':'MASTER_AND_GLOBAL','keys':['result_fields','asset_slots','image_jobs']}]
    stages.extend({'stage_id':'SCENE_'+sid,'kind':'SCENE_DIRECTION','scene_id':sid,
                   'keys':['scene','shots','asset_slots','image_jobs','storyboard']} for sid in ids)
    stages.append({'stage_id':'DOCUMENTS','kind':'DOCUMENTS_AND_QC','keys':['files']})
    body={'schema':VERSION,'identity':deepcopy(identity),'task_contract':deepcopy(task),
          'draft':deepcopy(draft),'draft_sha256':digest(draft),'advice':deepcopy(advice),
          'dialogue_locks':locks,'stages':stages,'status':'MISSING_CREATIVE_FRAGMENTS',
          'production_approved':False,'jobs_submitted':0}
    return dict(body,sha256=digest(body))

def source(store,pid):
    """Bind the original completed screenplay, advice, and refused package."""
    from .cp07_studio_candidate import verified_checkpoint
    from . import hf16_research as research
    from .hf16_collaboration import validate_advice,attach_advice
    from .cp07_screenplay_collaboration import AUTHORITY
    from .cp07_screenplay_package import same_documents
    home=Path(store.path.parent).resolve();pid=require_id(pid)
    project=store.project(pid)
    need(project is not None,'PACKAGE_PRO_PROJECT')
    need(not any((store.proposals(pid),store.jobs(pid),store.scenes(pid),store.shots(pid),
                  store.characters(pid),store.environments(pid),store.assets(pid))),'PACKAGE_PRO_PROJECT_ALREADY_CHANGED')
    view=preview(home,pid,project['revision'])
    owner,rec=verified_checkpoint(home,pid)
    need(owner['policy']['mode']=='MUSE ONLY' and owner['policy']['creativity'] in ('PRO','CINEMA MAX'),
         'PACKAGE_PRO_POLICY_NOT_SUPPORTED')
    rid=require_id(rec['request_id']);folder=home/'hf16'/pid/'prepared_screenplay_pilot'/rid
    raw=read(folder/'REQUEST.zip',4*1024*1024);m=link.inspect(raw,'REQUEST')
    need(link.sha(raw)==rec['request_sha256'],'PACKAGE_PRO_REQUEST_CHANGED')
    pack=load(folder/'research_pack.json')
    research.validate_pack(pack,m)
    need(pack['status']=='NOT_REQUIRED','PACKAGE_PRO_FACT_AUDIT_REQUIRED')
    binding=load(folder/'cp07_screenplay_owner.json')
    need(binding.get('project_id')==pid and binding.get('request_id')==rid
         and binding.get('request_sha256')==rec['request_sha256']
         and binding.get('policy')==owner['policy'] and binding.get('evidence_sha256')==research.hash_obj(pack),
         'PACKAGE_PRO_OWNER_BINDING')
    root=home/'hf16'/pid/'unified_text_v1';base=view['task_id'][:-len('_DRAFT')]
    draft=view['draft'];advice={};rows=[]
    for sc in draft['scenes']:
        if owner['policy']['creativity']=='PRO' and not sc['priority']:continue
        tid=base+'_SC_'+digest(sc['id'])[:32]
        receipt=load(root/(tid+'.json'));value=load(root/(tid+'.result.json'))
        need(receipt.get('schema')=='CP07_UNIFIED_TEXT_V1' and receipt.get('task_id')==tid
             and receipt.get('state')=='COMPLETED' and receipt.get('provider')=='MUSE'
             and receipt.get('plan',{}).get('task')=='SCENE_CONSULTATION'
             and receipt.get('plan',{}).get('mode')=='MUSE ONLY'
             and receipt.get('result_sha256')==digest(value),'PACKAGE_PRO_ADVICE_RECEIPT')
        advice[sc['id']]=validate_advice(value)
        rows.append({'scene_id':sc['id'],'provider':'MUSE','advice':value})
    # Reconstruct the same enriched input and compare document bytes, not ZIP timestamps.
    collab={'mode':owner['policy']['creativity'],'status':'TEXT_ADVISORY_ONLY',
            'pipeline':'CP07_UNIFIED_SPECIALIST_V1','draft_provider':view['provider'],
            'gpt_draft':draft,'muse_proposal':rows,
            'final_authority':'The selected final screenplay specialist reviews the draft and scene-specific Muse suggestions; rejects irrelevant or unverified advice; preserves user locks and facts. Tool is the sole intermediary. The historical gpt_draft field names the draft, not its provider.'}
    enriched=read(folder/'UNIFIED_REQUEST_ENRICHED.zip',4*1024*1024)
    need(same_documents(enriched,attach_advice(research.attach(raw,pack),collab,authority=AUTHORITY)),
         'PACKAGE_PRO_ENRICHED_INPUT_CONFLICT')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:task=json.loads(z.read('task.json'))
    identity={k:m[k] for k in ('project_id','request_id','base_revision')}
    identity.update(request_sha256=link.sha(raw),enriched_sha256=link.sha(enriched),
                    evidence_sha256=research.hash_obj(pack),owner_sha256=owner['sha256'],
                    refusal=deepcopy(rec['terminal_refusal']),draft_result_sha256=view['result_sha256'])
    return make_plan(identity,task,draft,advice),enriched

def validate_plan(plan):
    need(isinstance(plan,dict) and plan.get('schema')==VERSION,'PACKAGE_PRO_PLAN_SCHEMA')
    body={k:v for k,v in plan.items() if k!='sha256'}
    need(digest(body)==plan.get('sha256'),'PACKAGE_PRO_PLAN_HASH')
    expected=make_plan(plan['identity'],plan['task_contract'],plan['draft'],plan['advice'])
    need(expected==plan,'PACKAGE_PRO_PLAN_CHANGED')

def assemble(plan,fragments):
    """Merge explicit independently supplied fragments. Never calls an AI."""
    validate_plan(plan)
    need(isinstance(fragments,list),'PACKAGE_PRO_FRAGMENTS')
    by={}
    for row in fragments:
        need(isinstance(row,dict) and set(row)=={'plan_sha256','stage_id','payload'}
             and row['plan_sha256']==plan['sha256'] and isinstance(row['payload'],dict),'PACKAGE_PRO_FRAGMENT_IDENTITY')
        sid=require_id(row['stage_id'])
        need(sid not in by,'PACKAGE_PRO_DUPLICATE_STAGE')
        by[sid]=row['payload']
    stages=plan['stages']
    need(set(by)=={s['stage_id'] for s in stages},'PACKAGE_PRO_MISSING_OR_EXTRA_STAGE')
    for s in stages:
        need(set(by[s['stage_id']])==set(s['keys']),'PACKAGE_PRO_STAGE_FIELDS')
    g=by['GLOBAL'];fields=g['result_fields']
    need(isinstance(fields,dict) and GLOBAL_FIELDS<=set(fields)
         and not (set(fields)&(META|{'scenes','shots','asset_slots'})),'PACKAGE_PRO_GLOBAL_FIELDS')
    for name in ('characters','environments'):
        need(isinstance(fields[name],list),'PACKAGE_PRO_ENTITY_LIST')
    master_owners={('character',c['key']) for c in fields['characters']}|{('environment',e['key']) for e in fields['environments']}
    speakers={c['key']:c['name'] for c in fields['characters']}
    scenes=[];shots=[];slots=[];jobs=[];boards=[]
    def append_assets(part,owners):
        for key,target in (('asset_slots',slots),('image_jobs',jobs)):
            items=part[key]
            need(isinstance(items,list),'PACKAGE_PRO_ASSET_LIST')
            for item in items:
                need(isinstance(item,dict) and (item.get('owner_type'),item.get('owner_key')) in owners,
                     'PACKAGE_PRO_ASSET_OWNER_SCOPE')
                target.append(deepcopy(item))
    append_assets(g,master_owners)
    for stage in stages[1:-1]:
        sid=stage['scene_id'];part=by[stage['stage_id']]
        scene=part['scene'];ss=part['shots'];board=part['storyboard']
        need(isinstance(scene,dict) and scene.get('key')==sid and isinstance(ss,list) and bool(ss)
             and all(isinstance(s,dict) and s.get('scene_key')==sid for s in ss)
             and isinstance(board,dict) and board.get('scene_key')==sid,'PACKAGE_PRO_SCENE_SCOPE')
        actual=[{'dialogue_id':d['dialogue_id'],'speaker':speakers.get(d['speaker_key']),'text':d['text']}
                for d in scene.get('dialogues',[])]
        need(actual==plan['dialogue_locks'][sid],'PACKAGE_PRO_DIALOGUE_CHANGED')
        need(all(type(s.get('estimated_seconds')) is int and s['estimated_seconds'] in (5,6,8,10) for s in ss),
             'PACKAGE_PRO_SOURCE_DURATION')
        need(scene.get('estimated_seconds')==sum(s['estimated_seconds'] for s in ss),'PACKAGE_PRO_SCENE_DURATION')
        scenes.append(deepcopy(scene));shots.extend(deepcopy(ss));boards.append(deepcopy(board))
        append_assets(part,{('storyboard',sid)}|{('keyframe',s['key']) for s in ss})
    docs=by['DOCUMENTS']['files']
    need(isinstance(docs,dict) and REQUIRED_DOCS<=set(docs)<=REQUIRED_DOCS|OPTIONAL_DOCS,
         'PACKAGE_PRO_DOCUMENT_SET')
    result=deepcopy(fields)
    result.update({k:plan['identity'][k] for k in ('project_id','request_id','base_revision')})
    result.update(schema_version='3.0',workflow_version='7.0',task_type='PRODUCTION_PACKAGE',
                  production_readiness='READY_FOR_IMPORT',missing_requirements=[],assets=[],
                  dialogue_policy=deepcopy(plan['task_contract']['dialogue_policy']),
                  scenes=scenes,shots=shots,asset_slots=slots)
    files=deepcopy(docs);files.update({'result.json':result,'production/image_jobs.json':{'jobs':jobs},
                                      'production/storyboard_plan.json':{'scenes':boards}})
    digest(files)
    return {'files':files}

def compile_preview(store,pid,plan,fragments):
    from .hf16_muse_screenplay import compiler
    from .hf10_repair import preflight
    actual,enriched=source(store,pid)
    need(actual==plan,'PACKAGE_PRO_SOURCE_CHANGED')
    answer=assemble(plan,fragments)
    data=compiler(enriched,answer)
    m=link.inspect(data,'PRODUCTION_PACKAGE')
    need(all(m[k]==plan['identity'][k] for k in ('project_id','request_id','base_revision')),'PACKAGE_PRO_OUTPUT_SCOPE')
    from .workspace_paths import runtime_directory
    with tempfile.TemporaryDirectory(prefix='cp07_package_pro_',dir=runtime_directory()) as tmp:
        path=Path(tmp)/'PREVIEW.zip';path.write_bytes(data)
        check=preflight(store,pid,path)
    report={'schema':VERSION,'plan_sha256':plan['sha256'],'filemap_sha256':digest(answer),
            'result_sha256':link.sha(data),'preflight':check,
            'status':'TECHNICAL_PREFLIGHT_PASS_NOT_APPROVED' if check['ok'] else 'TECHNICAL_PREFLIGHT_FAILED',
            'source':'EXPLICIT_SUPPLIED_FRAGMENTS','creative_equivalence':'NOT_VERIFIED',
            'production_approved':False,'import_authorized':False,'jobs_submitted':0}
    return data,report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',required=True,type=Path);p.add_argument('--project',required=True)
    p.add_argument('--fragments',type=Path,help='Optional explicit JSON list of fragment envelopes; never dispatches')
    a=p.parse_args()
    from .storage import Store
    from .cp07_native_output import exact_file
    home=a.home.resolve();pid=require_id(a.project)
    store=Store(home/'studio.db',recover_progress=False)
    try:
        plan,_=source(store,pid)
        dest=home/'diagnostics'/'cp07_package_pro'/pid/plan['sha256']
        need(dest.resolve()==dest.absolute(),'PACKAGE_PRO_OUTPUT_PATH')
        def save(name,obj):
            exact_file(dest/name,json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2).encode())
        save('PLAN.json',plan)
        if a.fragments:
            fragments=json.loads(read(a.fragments.absolute(),4*1024*1024))
            data,report=compile_preview(store,pid,plan,fragments)
            # Distinct explicit fragment sets receive distinct preview directories.
            dest=dest/report['filemap_sha256']
            need(dest.resolve()==dest.absolute(),'PACKAGE_PRO_OUTPUT_PATH')
            # ZIP timestamps need not be deterministic. Do not overwrite an existing preview.
            exact_file(dest/'PREVIEW.zip',data)
            save('PREFLIGHT.json',report)
            print(json.dumps(report,ensure_ascii=False,indent=2))
            if not report['preflight']['ok']:raise SystemExit(2)
        else:
            print(json.dumps({'project':pid,'plan_sha256':plan['sha256'],'stages':[s['stage_id'] for s in plan['stages']],
                'dialogue_locks':sum(map(len,plan['dialogue_locks'].values())),
                'advice_scenes':len(plan['advice']),'status':'PACKAGE_PRO_SOURCE_READY_MISSING_CREATIVE_FRAGMENTS',
                'jobs_submitted':0,'plan_path':str(dest/'PLAN.json')},ensure_ascii=False,indent=2))
    finally:store.close()

if __name__=='__main__':main()
