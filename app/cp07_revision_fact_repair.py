"""One bounded CP07 factual repair of an unapproved revision, with lineage."""
import copy,io,json,zipfile
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link,hf16_revision as rev,hf16_research as research,hf16_screenplay_review as review,hf16_fact_repair as fact
from .cp07_unified_router import digest,RouteError
from .cp07_studio_candidate import bound_runtime,verified_draft
from .cp07_screenplay_collaboration import dispatch_stage
from .cp07_revision_chain import verify_receipt,verify_chain,need

INSTRUCTION=fact.INSTRUCTION+' Correct only the factual error in the selected revision scenes. Preserve unrelated creative choices and planned cut times. No new research, no approval.'

def completed(home,pid,owner,task_id,task):
    need(isinstance(task_id,str) and link.ID.fullmatch(task_id),'CP07_FACT_TASK_ID')
    root=Path(home)/'hf16'/pid/'unified_text_v1'
    row=link.load(root/(task_id+'.json'));value=link.load(root/(task_id+'.result.json'))
    plan=row.get('plan',{});policy=owner['policy']
    need(row.get('state')=='COMPLETED' and row.get('task_id')==task_id and plan.get('task')==task and
         plan.get('mode')==policy['mode'] and plan.get('selected')==policy['enabled_providers'] and
         plan.get('order')==policy['priority'] and row.get('provider') in policy['enabled_providers'] and
         digest(value)==row.get('result_sha256'),'CP07_FACT_ROUTE_INTEGRITY')
    return value,row['provider']

def verify_failed_audit(home,pid,owner,rec,raw,pack):
    need(pack['status']=='EVIDENCE_READY' and rec['audit'].get('state')=='REVIEW_REQUIRED' and
         bool(rec['audit'].get('review',{}).get('unsupported')),'CP07_FACT_SUBSTANTIVE_FAILURE_REQUIRED')
    value,_=completed(home,pid,owner,rec['unified_task_id'][:-7]+'_AUDIT','FACT_AUDIT')
    need(research.assess_audit(raw,pack,value)==rec['audit'],'CP07_FACT_PARENT_AUDIT_MISMATCH')

def response_for(snap,docs,parent,raw,patch):
    fixed=fact.apply_patch(raw,patch)
    with zipfile.ZipFile(io.BytesIO(fixed)) as z:
        plan=json.loads(z.read('result.json'));newdocs={n:z.read(n).decode() for n in docs}
    response=copy.deepcopy(parent['response']);changes=response['changes'];base=rev.clean_plan(snap['plan'])
    # Exact existing revision validator remains authoritative.
    for kind,allowed in [('scenes',rev.SCENE_EDIT),('shots',rev.SHOT_EDIT)]:
        by={x['key']:x for x in base[kind]};changes[kind]={}
        for row in plan[kind]:
            fields={k:v for k,v in row.items() if k in allowed and v!=by[row['key']].get(k)}
            if fields:changes[kind][row['key']]=fields
    changes['documents']={n:v for n,v in newdocs.items() if v!=docs[n]}
    before,_,old_budget=rev.validate_candidate(snap,docs,parent['scope_scenes'],parent['response'],parent['target_ms'])
    checked,vd,budget=rev.validate_candidate(snap,docs,parent['scope_scenes'],response,parent['target_ms'])
    need(rev.clean_plan(checked)==plan and vd==newdocs and response!=parent['response'],'CP07_FACT_SCOPE_OR_LOCK_CHANGED')
    # A factual correction may alter speech metrics, but not cut points or
    # planned source lengths. Compare the actual explicit continuity fields.
    old_by={s['key']:s for s in before['shots']}
    for s in checked['shots']:
        old=old_by[s['key']]
        import re
        def cuts(x):
            return tuple(re.findall(r'CUT_(?:IN|OUT)_MS\s*=\s*\d+',str(x.get('continuity_in',''))+' '+str(x.get('continuity_out',''))))
        need(cuts(old)==cuts(s),'CP07_FACT_CUT_TIME_CHANGED')
    return response

def verify_child(store,pid,path,rec,*,allow_failed=False):
    home=store.path.parent.resolve();owner,original=verified_draft(home,pid)
    need(not allow_failed,'CP07_FACT_REPAIR_LIMIT')
    parent_path=(home/'hf16'/pid/'revisions'/rec.get('fact_repair_parent_response','')/'candidate.json').resolve()
    root=home/'hf16'/pid/'revisions'
    need(parent_path.parent.parent==root and parent_path!=path and parent_path.is_file(),'CP07_FACT_PARENT_PATH')
    parent=link.load(parent_path)
    need(not parent.get('fact_repair_parent') and link.sha(parent_path.read_bytes())==rec.get('fact_repair_parent_receipt_sha256') and
         parent['candidate_sha256']==rec['fact_repair_parent'] and parent['identity']==rec['identity'] and
         parent['scope_scenes']==rec['scope_scenes'] and parent['target_ms']==rec['target_ms'] and
         parent['unified_task_id']==rec['unified_task_id'],'CP07_FACT_PARENT_IDENTITY')
    verify_receipt(store,pid,parent_path,parent,allow_failed=True)
    snap=review.snapshot(store,pid,parent['identity']['proposal_id']);snap['identity']['current_revision']=parent['identity']['current_revision']
    docs=rev.original_docs(store,pid,parent['identity']['proposal_id'])
    need(review.digest(snap)==parent['parent_sha256'] and digest(docs)==parent['parent_documents_sha256'],'CP07_FACT_PARENT_SNAPSHOT')
    base=parent['unified_task_id'][:-7]
    patch,provider=completed(home,pid,owner,base+'_FACT_REPAIR','FACT_REPAIR')
    need(patch==rec.get('fact_patch') and provider==rec.get('fact_repair_provider'),'CP07_FACT_PATCH_RECEIPT')
    expected=response_for(snap,docs,parent,(parent_path.parent/'candidate.zip').read_bytes(),patch)
    need(expected==rec['response'] and path.parent.name==digest(expected) and rec['creative_provider']==parent['creative_provider'],
         'CP07_FACT_CHILD_RESPONSE')
    raw=(path.parent/'candidate.zip').read_bytes()
    need(link.sha(raw)==rec['candidate_sha256'],'CP07_FACT_CHILD_HASH')
    pack=link.load(home/'hf16'/pid/'prepared_screenplay_pilot'/owner['request_id']/'research_pack.json')
    value,_=completed(home,pid,owner,base+'_FACT_REAUDIT','FACT_AUDIT')
    need(research.assess_audit(raw,pack,value)==rec['audit'] and rec['audit']['state']=='AI_REVIEWED_PASS','CP07_FACT_REAUDIT_REQUIRED')
    return rec

def repair(store,path,runtime):
    path=Path(path).resolve();parent=link.load(path);pid=parent['identity']['project_id'];home=store.path.parent.resolve()
    rt=bound_runtime(home,pid,runtime);owner,_=verified_draft(home,pid)
    verify_chain(store,pid)
    need(not parent.get('fact_repair_parent'),'CP07_FACT_REPAIR_LIMIT')
    verify_receipt(store,pid,path,parent,allow_failed=True)
    snap=review.snapshot(store,pid,parent['identity']['proposal_id']);rev.ensure_available(store,snap)
    need(snap['identity']==parent['identity'] and review.digest(snap)==parent['parent_sha256'],'CP07_FACT_STALE_CANDIDATE')
    docs=rev.original_docs(store,pid,parent['identity']['proposal_id'])
    need(digest(docs)==parent['parent_documents_sha256'],'CP07_FACT_SOURCE_DOCS_CHANGED')
    raw=(path.parent/'candidate.zip').read_bytes()
    p,old_docs,_=rev.validate_candidate(snap,docs,parent['scope_scenes'],parent['response'],parent['target_ms'])
    _,checked=rev.inspect_production_zip(path.parent/'candidate.zip')
    need(checked==rev.clean_plan(p),'CP07_FACT_PARENT_PLAN')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(all(z.read(n).decode()==v for n,v in old_docs.items()),'CP07_FACT_PARENT_DOCS')
    pack=link.load(home/'hf16'/pid/'prepared_screenplay_pilot'/owner['request_id']/'research_pack.json')
    e=review.evidence_context(home,snap)
    need(e.get('status')=='EVIDENCE_READY' and e['pack_sha256']==research.hash_obj(pack),'CP07_FACT_EVIDENCE_CHANGED')
    ep=rt.revision();base=parent['unified_task_id'][:-7];root=path.parent
    with FileLock(str(root/'cp07_fact_repair.lock'),timeout=0):
        ctx=research.audit_context(raw,pack);ctx.update(draft_sha256=link.sha(raw),audit=parent['audit']['review'],scope_scenes=parent['scope_scenes'])
        patch,provider=dispatch_stage(ep,root,base,'FACT_REPAIR','FACT_REPAIR',ctx,INSTRUCTION)
        try:response=response_for(snap,docs,parent,raw,patch)
        except (ValueError,TypeError,KeyError,IndexError) as exc:
            link.save(root/'CP07_FACT_REPAIR_STATUS.json',{'state':'REJECTED_TECHNICAL','error_type':type(exc).__name__})
            return path,parent
        extra={k:parent[k] for k in ('unified_task_id','unified_policy','creative_provider','collaboration','skill_delivery','skill_audit') if k in parent}
        extra.update(fact_repair_parent=parent['candidate_sha256'],fact_repair_parent_response=path.parent.name,
                     fact_repair_parent_receipt_sha256=link.sha(path.read_bytes()),fact_patch=patch,fact_repair_provider=provider)
        def audited(data,pack,folder):
            context=research.audit_context(data,pack)
            value,_=dispatch_stage(ep,root,base,'FACT_REAUDIT','FACT_AUDIT',context,research.AUDIT_INSTRUCTION)
            return research.assess_audit(data,pack,value,context)
        class Attribution:
            last_provider=None
        dest=root.parent/digest(response)/'candidate.json'
        if dest.exists():
            prior=link.load(dest)
            need(all(prior.get(k)==v for k,v in extra.items()) and prior.get('response')==response,'CP07_FACT_CHILD_CONFLICT')
            child_raw=(dest.parent/'candidate.zip').read_bytes()
            need(link.sha(child_raw)==prior['candidate_sha256'] and audited(child_raw,pack,dest.parent)==prior['audit'],'CP07_FACT_CHILD_CHANGED')
            child=prior
        else:
            dest,child=rev.persist_candidate(store,snap,docs,parent['scope_scenes'],parent['selected_findings'],
                parent['target_ms'],response,e,Attribution(),extra=extra,audited=audited)
        link.save(root/'CP07_FACT_REPAIR_STATUS.json',{'state':child['audit']['state'],'child':dest.parent.name,'parent_sha256':parent['candidate_sha256']})
        if child['audit']['state']=='AI_REVIEWED_PASS':
            verify_child(store,pid,dest,child)
            return dest,child
        return path,parent
