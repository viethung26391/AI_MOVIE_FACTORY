"""Project-only CP07 evidence for explicit HF16 export. No submissions or checkpoint writes."""
import json
import re
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_unified_router import digest,require_id
from .cp07_native_monitor import one,load,read
from .cp07_native_output import verify_result,LIMIT
from .hf16_ai_router import MuseRefused

MAX_TASKS=100
HEX=re.compile(r'[a-f0-9]{64}\Z')

def fields(obj,names):
    return {k:obj[k] for k in names.split() if k in obj}

def refusal_evidence(req,status,receipt):
    """Same authenticated receipt contract as the actual native adapter."""
    try:
        verify_result(req,receipt)
    except MuseRefused as ex:
        if (ex.job_id!=req['id'] or status.get('output_sha256')!=link.sha(ex.response.encode())
            or status.get('account_id')!=receipt.get('account_id')
            or status.get('attempt')!=receipt.get('attempt')
            or receipt.get('send_boundary') is not True
            or receipt.get('safe_retry') is not False
            or receipt.get('cleanup_pending') is not False):
            raise ValueError('REFUSAL_EVIDENCE_CONFLICT')
        return ex.response.encode('utf-8')
    raise ValueError('REFUSAL_EVIDENCE_NOT_REFUSAL')

def local_getter(home):
    from .local_gateway import studio_muse_keys
    from .providers import MuseClient
    keys=studio_muse_keys(Path(home)/'gateway'/'muse2api')
    client=MuseClient(keys['client'],admin_key=keys['admin'])
    return client

def collect(home,pid,add,missing,*,client_factory=local_getter):
    pid=require_id(pid);home=Path(home).resolve();base=home/'hf16'/pid
    native=base/'native_text_v1';router=base/'unified_text_v1'
    if base.resolve()!=base.absolute() or router.resolve()!=router.absolute() or native.resolve()!=native.absolute():
        missing.append('cp07 — unsafe project path');return
    report={'project_id':pid,'native':[],'router':[],'read_only_gateway_gets':0,'jobs_submitted':0,
            'note':'Prompt is exact local request; gateway fingerprint binds receipt, not proof of actual provider DOM content. Refusal reason is not supplied by generic refusal.'}
    client=None
    try:
        # Current candidate and its prepared request: only approved fields and hash-verified text.
        op=base/'cp07_studio_candidate.json'
        if op.exists():
            try:
                owner=load(op);body={k:v for k,v in owner.items() if k!='sha256'}
                cp=load(home/'gpt2api_link'/pid/'current.json')
                if (owner.get('schema')!='CP07_STUDIO_CANDIDATE_V1' or owner.get('project_id')!=pid
                    or digest(body)!=owner.get('sha256') or cp.get('cp07_candidate')!=owner['sha256']
                    or cp.get('project_id')!=pid or cp.get('request_id')!=owner['request_id']):
                    raise ValueError('CANDIDATE_IDENTITY')
                add('cp07/candidate.json',fields(owner,'project_id request_id sha256 policy studio_intelligence native_output_version creative_output_version draft_context_version'))
                add('cp07/checkpoint.json',fields(cp,'project_id request_id base_revision state terminal_refusal request_sha256 result_sha256 evidence_sha256 creative_provider routing validation_error'))
                failure=op.parent/'last_authoring_failure.json'
                if failure.is_file() and not failure.is_symlink() and failure.stat().st_size<=4096:
                    record=link.load(failure);body={k:v for k,v in record.items() if k!='sha256'}
                    if body.get('project_id')==pid and body.get('schema')=='CP07_AUTHORING_FAILURE_V1' and record.get('sha256')==digest(body):
                        add('cp07/last_authoring_failure.json',record)
                folder=base/'prepared_screenplay_pilot'/require_id(owner['request_id'])
                raw=read(folder/'REQUEST.zip',4*1024*1024)
                m=link.inspect(raw,'REQUEST')
                if link.sha(raw)!=cp['request_sha256'] or any(m[k]!=cp[k] for k in ('project_id','request_id','base_revision')):
                    raise ValueError('REQUEST_HASH')
                add('cp07/request_manifest.json',m)
                # Extract only text from known members; never include binary media or raw archive.
                import io,zipfile
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    allowed={'task.json','context/project.json','context/hf16_rule_bundle.json','context/hf16_skill_capsule.json','context/ufs_recipe_author.json','context/ufs_recipe_package.json'}
                    for n in sorted(allowed.intersection(z.namelist())):
                        if z.getinfo(n).file_size<=2_000_000:
                            add('cp07/request/'+n,z.read(n))
                normal=folder/'ufs_draft_normalization.json'
                if normal.is_file() and not normal.is_symlink():
                    proof=load(normal,4*1024*1024);body={k:v for k,v in proof.items() if k!='sha256'}
                    if proof.get('schema')=='UFS_DRAFT_NORMALIZATION_V1' and proof.get('sha256')==digest(body) and digest(proof.get('normalized_draft'))==proof.get('normalized_sha256'):
                        add('cp07/ufs_draft_normalization.json',proof)
                packpath=folder/'research_pack.json'
                if packpath.exists():
                    from . import hf16_research as research
                    pack=load(packpath)
                    research.validate_pack(pack,m)
                    if cp.get('evidence_sha256') and research.hash_obj(pack)!=cp['evidence_sha256']:raise ValueError('EVIDENCE_HASH')
                    add('cp07/research_pack.json',pack)
            except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
                missing.append('cp07/candidate — incomplete or conflicting evidence')
        if router.is_dir():
            candidates=sorted(p for p in router.glob('*.json') if not p.name.endswith('.result.json'))
            if len(candidates)>MAX_TASKS:missing.append('cp07/router — task export limit')
            for p in candidates[:MAX_TASKS]:
                try:
                    tid=require_id(p.stem);r=load(p)
                    if r.get('schema')!='CP07_UNIFIED_TEXT_V1' or r.get('task_id')!=tid:raise ValueError('ROUTER_SCOPE')
                    summary=fields(r,'task_id state provider identity result_sha256 refusal_job_id refusal_output_sha256 reconciled_from')
                    summary['plan']=fields(r['plan'],'schema mode task kind selected order')
                    report['router'].append(summary)
                    add('cp07/router/'+tid+'/receipt.json',summary)
                    if r.get('state')=='COMPLETED':
                        value=load(router/(tid+'.result.json'),4*1024*1024)
                        if digest(value)!=r.get('result_sha256'):raise ValueError('ROUTER_RESULT_HASH')
                        add('cp07/router/'+tid+'/result.json',value)
                except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
                    missing.append('cp07/router — invalid receipt or result')
        from .cp07_package_status import collect as collect_package
        collect_package(home,pid,add,missing)
        if native.is_dir():
            candidates=sorted(p for p in native.iterdir() if p.is_dir() and not p.is_symlink())
            if len(candidates)>MAX_TASKS:missing.append('cp07/native — task export limit')
            for folder in candidates[:MAX_TASKS]:
                tid=folder.name
                try:
                    require_id(tid);row=one(folder,router)
                    claim=load(folder/'request.json');q=claim['request']
                    if q['prompt'].count(q['output_contract']['marker'])!=1:raise ValueError('MARKER')
                    raw=q['prompt'].encode('utf-8')
                    if not 0<len(raw)<=512000:raise ValueError('PROMPT_SIZE')
                    prefix='cp07/native/'+tid+'/'
                    add(prefix+'prompt.txt',raw)
                    add(prefix+'request_identity.json',{'job_id':q['id'],'prompt_sha256':q['prompt_sha256'],
                        'prompt_bytes':len(raw),'identity':claim['identity'],'claim_sha256':claim['sha256'],'output_contract':q['output_contract']})
                    row['response_evidence']='NOT_AVAILABLE'
                    report['native'].append(row)
                    p=folder/'status.json'
                    if p.exists():
                        status=load(p,64000)
                        add(prefix+'status.json',dict(row,**fields(status,'prompt_sha256 output_sha256 response_source send_boundary safe_retry cleanup_pending artifact_sha256 artifact_bytes')))
                    if row.get('semantic_state')=='REFUSED':
                        saved=folder/'refusal_receipt.json'
                        if saved.exists():
                            receipt=load(saved)
                            provenance='LOCAL_VERIFIED_RECEIPT'
                        else:
                            if report['read_only_gateway_gets']>=4:raise ValueError('GET_LIMIT')
                            if client is None:client=client_factory(home)
                            report['read_only_gateway_gets']+=1
                            receipt=client._request('GET','/v1/hf16/text/jobs/'+q['id'],timeout=8)
                            provenance='AUTHENTICATED_LOCAL_GATEWAY_GET'
                        response=refusal_evidence(q,status,receipt)
                        add(prefix+'response.txt',response)
                        add(prefix+'response_identity.json',dict(fields(receipt,'id prompt_sha256 fingerprint output_sha256 state response_source attempt send_boundary safe_retry cleanup_pending'),source=provenance,bytes=len(response)))
                        row['response_evidence']=provenance
                    elif row.get('semantic_state') in ('JSON_RECEIVED','MARKDOWN_RECEIVED'):
                        artifact=read(folder/q['output_contract']['filename'],LIMIT)
                        if link.sha(artifact)!=status['artifact_sha256']:raise ValueError('ARTIFACT_CHANGED')
                        add(prefix+q['output_contract']['filename'],artifact)
                        row['response_evidence']='VERIFIED_LOCAL_ARTIFACT'
                except Exception as ex:
                    # Do not expose arbitrary exception text or credential-bearing URLs.
                    missing.append('cp07/native/'+(tid if re.fullmatch(r'[A-Za-z0-9_-]{1,120}',tid) else 'invalid')+' — '+type(ex).__name__+'; evidence not verified')
    finally:
        if client is not None:client.session.close()
        add('cp07/evidence_index.json',report)
