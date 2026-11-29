"""Verify applied candidate history against immutable original and unified receipts.

Transitions are recorded inside the existing proposal transaction. No second
active pointer or rewrite of the original checkpoint. Local hashes detect
inconsistent artifacts, not an adversary with write access to all local data.
"""
import json
from pathlib import Path
from . import gpt_gateway_link as link,hf16_screenplay_review as review
from .cp07_unified_router import RouteError,digest
from .cp07_studio_candidate import verified_draft


def need(ok,code):
    if not ok:raise RouteError(code)


def transition_for(store,pid,kind,path,revision):
    owner,_=verified_draft(store.path.parent,pid)
    return {'schema':'CP07_REVISION_TRANSITION_V1','kind':kind,'owner_sha256':owner['sha256'],
            'receipt_sha256':link.sha(Path(path).read_bytes()),'parent_revision':revision}


def verify_receipt(store,pid,path,rec,*,allow_failed=False):
    from . import hf16_revision as rev
    home=store.path.parent.resolve();owner,original=verified_draft(home,pid)
    path=Path(path).resolve()
    root=home/'hf16'/pid/'revisions'
    need(root in path.parents and path.name=='candidate.json' and path.parent.name==digest(rec['response']),
         'CP07_REVISION_RECEIPT_PATH')
    need(rec['identity']['project_id']==pid and rec['identity']['request_id']==owner['request_id'],
         'CP07_REVISION_RECEIPT_IDENTITY')
    if rec.get('fact_repair_parent'):
        from .cp07_revision_fact_repair import verify_child
        return verify_child(store,pid,path,rec,allow_failed=allow_failed)
    task=rec.get('unified_task_id','')
    need(isinstance(task,str) and task.startswith('REV_') and task.endswith('_CREATE') and link.ID.fullmatch(task),
         'CP07_REVISION_UNIFIED_RECEIPT_REQUIRED')
    folder=home/'hf16'/pid/'unified_text_v1'
    route=link.load(folder/(task+'.json'))
    value=link.load(folder/(task+'.result.json'))
    policy=rec.get('unified_policy',{})
    provider=route.get('provider')
    need(route.get('state')=='COMPLETED' and route.get('task_id')==task and
         route.get('plan',{}).get('task')=='SCREENPLAY_REVISION' and
         route.get('plan',{}).get('mode')==owner['policy']['mode'] and
         route.get('plan',{}).get('selected')==owner['policy']['enabled_providers'] and
         route.get('plan',{}).get('order')==owner['policy']['priority'] and
         policy.get('mode')==owner['policy']['mode'] and
         provider in owner['policy']['enabled_providers'] and
         rec.get('creative_provider')=={'MUSE':'MUSE2API','GPT':'GPT2API','CLAUDE':'CLAUDE','GEMINI':'GEMINI'}.get(provider) and
         value==rec['response'] and digest(value)==route.get('result_sha256'),
         'CP07_REVISION_UNIFIED_RESULT_MISMATCH')
    raw=(path.parent/'candidate.zip').read_bytes()
    need(link.sha(raw)==rec['candidate_sha256'],'CP07_REVISION_PACKAGE_HASH')
    from .hf16_research import hash_obj
    from .cp07_studio_remaining import evidence_paths
    pack=link.load(evidence_paths(home,pid,owner['request_id'])[0]);a=rec['audit']
    if pack['status']=='NOT_REQUIRED':
        need(a.get('state')=='NOT_REQUIRED','CP07_REVISION_AUDIT_REQUIRED')
    elif allow_failed:
        from .cp07_revision_fact_repair import verify_failed_audit
        verify_failed_audit(home,pid,owner,rec,raw,pack)
    else:
        need(pack['status']=='EVIDENCE_READY' and a.get('state')=='AI_REVIEWED_PASS' and
             a.get('result_sha256')==rec['candidate_sha256'] and a.get('evidence_sha256')==hash_obj(pack) and
             a.get('review',{}).get('pass') is True and a['review'].get('coverage_complete') is True and
             a['review'].get('unsupported')==[],'CP07_REVISION_AUDIT_REQUIRED')
    return rec


def verify_chain(store,pid):
    from . import hf16_revision as rev
    owner,original=verified_draft(store.path.parent,pid)
    need(original['state']=='IMPORTED','CP07_IMPORT_REQUIRED')
    rows=store.many("SELECT id,data,request_id FROM proposals WHERE project_id=? AND status='APPLIED' ORDER BY created_at ASC,rowid ASC",(pid,))
    need(bool(rows) and all(r['request_id']==owner['request_id'] for r in rows),'CP07_APPLIED_PROPOSAL_MISMATCH')
    first=json.loads(rows[0]['data'])
    need(first.get('_production_source',{}).get('package_file_sha256')==original['result_sha256'] and
         not first.get('_hf16_revision_parent'),'CP07_APPLIED_PACKAGE_HASH')
    previous=rows[0];prev_data=first;last_revision=None
    for row in rows[1:]:
        data=json.loads(row['data']);t=data.get('_cp07_revision_transition',{})
        path=Path(data.get('_hf16_revision_receipt','')).resolve()
        need(t.get('schema')=='CP07_REVISION_TRANSITION_V1' and t.get('owner_sha256')==owner['sha256'] and
             data.get('_hf16_revision_parent')==previous['id'] and type(t.get('parent_revision')) is int and
             (last_revision is None or t['parent_revision']>last_revision) and
             path.is_file() and link.sha(path.read_bytes())==t.get('receipt_sha256'),
             'CP07_REVISION_CHAIN_MISMATCH')
        candidate=verify_receipt(store,pid,path,link.load(path))
        if t['kind']=='APPLY':
            prior=review.snapshot(store,pid,previous['id'])
            prior['identity']['current_revision']=t['parent_revision']
            docs=rev.original_docs(store,pid,previous['id'])
            need(prior['identity']==candidate['identity'] and review.digest(prior)==candidate['parent_sha256'] and
                 digest(docs)==candidate['parent_documents_sha256'],'CP07_REVISION_PARENT_MISMATCH')
            expected,newdocs,_=rev.validate_candidate(prior,docs,candidate['scope_scenes'],candidate['response'],candidate['target_ms'])
            expected_hash=candidate['candidate_sha256']
        elif t['kind']=='ROLLBACK':
            old=prev_data.get('_cp07_revision_transition',{})
            need(old.get('kind')=='APPLY' and prev_data.get('_hf16_revision_receipt')==str(path) and
                 old.get('parent_revision')+1==t['parent_revision'],'CP07_REVISION_ROLLBACK_MISMATCH')
            target=candidate['identity']['proposal_id']
            expected=review.snapshot(store,pid,target)['plan'];newdocs=rev.original_docs(store,pid,target)
            prior_data=json.loads(store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(pid,target))['data'])
            expected_hash=prior_data['_production_source']['package_file_sha256']
        else:raise RouteError('CP07_REVISION_TRANSITION_INVALID')
        need(review.snapshot(store,pid,row['id'])['plan']==expected and
             rev.original_docs(store,pid,row['id'])==newdocs and
             data.get('_production_source',{}).get('package_file_sha256')==expected_hash,
             'CP07_REVISION_APPLIED_CONTENT_MISMATCH')
        previous=row;prev_data=data;last_revision=t['parent_revision']
    return previous['id']
