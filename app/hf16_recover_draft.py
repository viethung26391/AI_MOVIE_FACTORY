"""Resume exactly the existing parent draft, without rewriting or resubmitting it."""
from pathlib import Path
import json,io,zipfile
from . import gpt_gateway_link as link,hf10_repair,hf16_research as research

def recover(rec,client,store,gpt,root,notify=lambda _:None):
    pid=rec['project_id'];folder=Path(rec['request_path']).parent.resolve();root=Path(root).resolve()
    link.require(root in folder.parents and link.HEX.fullmatch(folder.name),'DRAFT_FOLDER_MISMATCH')
    link.require(rec['state'] in ('REVIEW_REQUIRED','DRAFT_READY'),'DRAFT_RECOVERY_STATE_INVALID')
    link.require(store.project(pid)['revision']==rec['base_revision'] and not store.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
    request=Path(rec['request_path']).read_bytes();link.require(link.sha(request)==rec['request_sha256'],'REQUEST_CHANGED')
    m=link.inspect(request,'REQUEST');link.require(all(m[k]==rec[k] for k in ('project_id','request_id','base_revision')),'REQUEST_IDENTITY_CHANGED')
    child=rec.get('job_id');parent=rec.get('repair_parent') or child
    link.require(isinstance(parent,str) and link.HEX.fullmatch(parent),'PARENT_MISSING')
    status=client.status(child,rec);link.require(status['state'] in ('DRAFT_READY','REVIEW_REQUIRED','FAILED','CANCELLED'),'JOB_NOT_TERMINAL')
    notify('Đọc lại nguyên bản biên kịch đã lưu tại Gateway')
    raw=client.result(parent,rec);dest=folder/('GPT_RESULT_'+parent+'.zip')
    if dest.exists():link.require(dest.read_bytes()==raw,'LOCAL_DRAFT_CHANGED')
    else:link.atomic(dest,raw)
    link.require(rec.get('research_version') and rec.get('evidence_sha256'),'RESEARCH_PROVENANCE_REQUIRED')
    pack=link.load(folder/'research_pack.json');link.require(research.hash_obj(pack)==rec['evidence_sha256'],'EVIDENCE_PACK_CHANGED');research.validate_pack(pack,m)
    original=(folder/'REQUEST.zip').read_bytes()
    expected=research.attach(original,pack)
    if rec.get('collaboration_reuse'):
        from .hf16_collaboration import attach_advice
        expected=attach_advice(expected,rec['collaboration_reuse'])
    with zipfile.ZipFile(io.BytesIO(request)) as a,zipfile.ZipFile(io.BytesIO(expected)) as b:
        link.require(set(a.namelist())==set(b.namelist()) and all(a.read(n)==b.read(n) for n in a.namelist() if n!='manifest.json'),'REQUEST_EVIDENCE_MISMATCH')
    notify('Kiểm định lại kịch bản nguyên văn, không tạo lại')
    from .hf11_repair import prepare_import
    dest=Path(prepare_import(store,pid,dest,'GPT2API',notify));raw=dest.read_bytes()
    check=hf10_repair.preflight(store,pid,dest);link.save(folder/('PREFLIGHT_RECOVERY_'+parent+'.json'),check)
    link.require(check['ok'],'PREFLIGHT_RECOVERY_FAILED: '+check['error']+' '+json.dumps(check['findings'],ensure_ascii=False)[:1500])
    # Cached audit is accepted only on exact result and evidence hash; GPTTransport handles idempotency otherwise.
    notify('Kiểm định khoa học bản nháp hiện có')
    from .hf16_fact_repair import audit_and_repair
    dest,audit=audit_and_repair(raw,pack,gpt,folder,store,pid,dest,notify,allow_repair=True)
    raw=dest.read_bytes()
    new=dict(rec,job_id=parent,result_path=str(dest),result_sha256=link.sha(raw),fact_audit=audit,state='DRAFT_READY' if audit['state'] in ('AI_REVIEWED_PASS','NOT_REQUIRED') else 'REVIEW_REQUIRED',recovery_parent=parent,recovery_child=child)
    new.pop('validation_error',None)
    if new['state']!='DRAFT_READY':new['validation_error']='FACT_AUDIT_REVIEW_REQUIRED'
    link.save(folder/('DRAFT_RECOVERY_'+parent+'.json'),{'parent':parent,'child':child,'result_sha256':new['result_sha256'],'state':new['state'],'preflight':check,'fact_audit':audit})
    return new
