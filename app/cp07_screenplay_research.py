"""P4C2B3 pilot research acquisition and one bounded factual repair.

Reuses the original source retrieval/validation and patch implementation.
Explicit flags only; the Studio runtime is not switched to this pilot.
"""
from pathlib import Path
from . import gpt_gateway_link as link,hf16_research as research,hf16_fact_repair as fact
from .cp07_unified_router import RouteError
from .cp07_screenplay_collaboration import dispatch_stage,audit_prepared


def acquire_pack(client,folder,base_id,raw,rec,notify):
    folder=Path(folder)
    marker=folder/'cp07_research_owner.json'
    work=folder/'research_acquisition'
    binding={'schema':'CP07_RESEARCH_OWNER_V1','request_sha256':link.sha(raw),
             'policy':client.policy,'auto_fact_repair':client.auto_fact_repair}
    if marker.exists():
        if link.load(marker)!=binding:
            raise RouteError('RESEARCH_OWNER_OR_POLICY_CHANGED_NO_RESEND')
    else:
        allowed={'REQUEST.zip','cp07_screenplay.lock'}
        if any(p.name not in allowed for p in folder.iterdir()):
            raise RouteError('RESEARCH_EXISTING_ARTIFACTS_RECONCILE')
        link.save(marker,binding)
    if (folder/'cp07_screenplay_owner.json').exists() and not (work/'research_pack.json').is_file():
        raise RouteError('RESEARCH_PACK_MISSING_NO_RESEND')

    class ResearchClient:
        def run_research_stage(self,stage,task,ctx,instruction):
            value,_=dispatch_stage(client,work,base_id,'RES_'+stage,task,ctx,instruction)
            return value

    work.mkdir(parents=True,exist_ok=True)
    kwargs={} if client.research_get is None else {'get':client.research_get}
    pack=research.prepare(raw,ResearchClient(),work,notify,**kwargs)
    if rec.get('evidence_sha256') not in (None,'',research.hash_obj(pack)):
        raise RouteError('RESEARCH_EXPECTED_HASH_MISMATCH')
    path=folder/'research_pack.json'
    if path.exists():
        if link.load(path)!=pack:raise RouteError('RESEARCH_PACK_CHANGED')
    else:link.save(path,pack)
    return pack


def repair_once(store,pid,client,folder,base_id,dest,pack,audit,notify):
    from .hf10_repair import preflight
    from .cp07_screenplay_package import same_documents
    folder=Path(folder);dest=Path(dest);raw=dest.read_bytes()
    m=link.inspect(raw,'PRODUCTION_PACKAGE')
    link.require(store.project(pid)['revision']==m['base_revision'] and not store.one(
        'SELECT id FROM proposals WHERE request_id=?',(m['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
    link.require(audit['result_sha256']==link.sha(raw) and audit['evidence_sha256']==research.hash_obj(pack),'FACT_REPAIR_AUDIT_IDENTITY')
    notify('Unified AI · sửa dữ kiện tối đa một lượt')
    ctx=research.audit_context(raw,pack)
    ctx.update(draft_sha256=link.sha(raw),audit=audit['review'])
    patch,provider=dispatch_stage(client,folder,base_id,'REPAIR','FACT_REPAIR',ctx,fact.INSTRUCTION)
    report={'parent_sha256':link.sha(raw),'repair_provider':provider,'state':'PROPOSED'}
    receipt=folder/'FACT_REPAIR_UNIFIED.json'
    try:
        fixed=fact.apply_patch(raw,patch)
        path=folder/'UNIFIED_RESULT_FACT_REPAIR.zip'
        if path.exists():
            link.require(same_documents(path.read_bytes(),fixed),'FACT_REPAIR_LOCAL_CHANGED')
            fixed=path.read_bytes()
        else:link.atomic(path,fixed)
        check=preflight(store,pid,path)
        link.save(folder/'PREFLIGHT_UNIFIED_FACT_REPAIR.json',check)
        link.require(check['ok'],'FACT_REPAIR_PREFLIGHT_FAILED: '+check['error'])
    except (ValueError,KeyError,TypeError,IndexError) as exc:
        report.update(state='REJECTED_TECHNICAL',error=str(exc))
        link.save(receipt,report)
        return dest,audit,report
    new=audit_prepared(client,folder,base_id,fixed,pack,notify,stage='REAUDIT',
                       report_name='FACT_REAUDIT_UNIFIED.json')
    report.update(state=new['state'],new_sha256=link.sha(fixed),audit=new)
    link.save(receipt,report)
    return (path,new,report) if new['state']=='AI_REVIEWED_PASS' else (dest,audit,report)
