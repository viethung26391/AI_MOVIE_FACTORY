"""Muse screenplay path: same V8.6 package compiler and import validators, no GPT calls."""
import base64,json,subprocess,sys,zipfile,io
from pathlib import Path
from . import gpt_gateway_link as link,hf16_research as research,hf10_repair
from .hf15_auto import canonical

def compiler(raw,answer=None):
    # Isolate the existing gateway's local-only ZIP compiler from Studio's module namespace.
    root=Path(__file__).resolve().parents[1];gw=root/'gateway_gpt2api';wf=root/'workflows'/'GPT2API_V86.zip'
    script="""import sys,json,base64\nsys.path.insert(0,sys.argv[1])\nfrom gateway_core import workflow,request_prompt,draft_zip\nx=json.load(sys.stdin);raw=base64.b64decode(x['raw']);m,t,p=request_prompt(raw,workflow(open(sys.argv[2],'rb').read()))\nif x['answer'] is None: print(json.dumps({'prompt':p},ensure_ascii=True))\nelse: print(json.dumps({'zip':base64.b64encode(draft_zip(json.dumps(x['answer'],ensure_ascii=False),m,t)).decode()}))\n"""
    inp=json.dumps({'raw':base64.b64encode(raw).decode(),'answer':answer}).encode()
    proc=subprocess.run([sys.executable,'-I','-c',script,str(gw),str(wf)],input=inp,capture_output=True,timeout=60)
    if proc.returncode:raise ValueError('Local V8.6 compiler rejected: '+proc.stderr.decode('utf-8',errors='replace')[-1500:])
    out=json.loads(proc.stdout)
    return out['prompt'] if answer is None else base64.b64decode(out['zip'],validate=True)

def run(store,rec,muse,notify=lambda x:None):
    from filelock import FileLock
    from .cp07_screenplay_package import assert_legacy_owner
    folder=Path(rec['request_path']).parent
    with FileLock(str(folder/'cp07_screenplay.lock'),timeout=0):
        assert_legacy_owner(folder)
        return _run_legacy(store,rec,muse,notify)

def _run_legacy(store,rec,muse,notify=lambda x:None):
    pid=rec['project_id'];req=Path(rec['request_path']);folder=req.parent;raw=req.read_bytes()
    link.require(link.sha(raw)==rec['request_sha256'],'REQUEST_CHANGED')
    link.require(store.project(pid)['revision']==rec['base_revision'] and not store.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
    pack=research.prepare(raw,muse,folder,notify)
    if pack['status']=='INSUFFICIENT':return dict(rec,state='REVIEW_REQUIRED',validation_error='RESEARCH_INSUFFICIENT')
    enriched=research.attach(raw,pack)
    if rec.get('cinema_mode','FAST')!='FAST':
        from .hf16_collaboration import consult,attach_advice
        _,ctx=research.request_data(raw);ctx['facts']=pack['facts'];ctx['request_identity']={k:rec[k] for k in ('project_id','base_revision')}
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            ctx['project']=json.loads(z.read('context/project.json'));ctx['task_contract']=json.loads(z.read('task.json'))
        advice=consult(rec['cinema_mode'],muse,muse,muse.home,folder/'collaboration',ctx,notify)
        enriched=attach_advice(enriched,advice)
    link.atomic(folder/'MUSE_REQUEST_ENRICHED.zip',enriched)
    return _complete(store,rec,muse,enriched,pack,notify)

def finish(store,rec,muse,notify=lambda x:None):
    from filelock import FileLock
    from .cp07_screenplay_package import PreparedScreenplayEndpoint, assert_legacy_owner, finish_prepared
    folder=Path(rec['request_path']).parent
    with FileLock(str(folder/'cp07_screenplay.lock'),timeout=0):
        if isinstance(muse,PreparedScreenplayEndpoint):
            return finish_prepared(store,rec,muse,notify)
        assert_legacy_owner(folder)
        return _finish_legacy(store,rec,muse,notify)

def _finish_legacy(store,rec,muse,notify=lambda x:None):
    raw=Path(rec['request_path']).read_bytes();link.require(link.sha(raw)==rec['request_sha256'],'REQUEST_CHANGED');folder=Path(rec['request_path']).parent
    pack=link.load(folder/'research_pack.json');link.require(research.hash_obj(pack)==rec['evidence_sha256'],'EVIDENCE_PACK_CHANGED')
    research.validate_pack(pack,link.inspect(raw,'REQUEST'))
    link.require(store.project(rec['project_id'])['revision']==rec['base_revision'] and not store.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
    return _complete(store,rec,muse,raw,pack,notify)

def _complete(store,rec,muse,enriched,pack,notify):
    pid=rec['project_id'];folder=Path(rec['request_path']).parent
    prompt=compiler(enriched)+'\nENGINE ROLE: Muse is the selected creative authority for this project. All references to GPT as creative specialist mean the selected Muse here. Do not call GPT, external tools or render media in this text task. Follow the exact output file contract.'
    # Persist exact derived request for diagnostics; original request stays immutable for resume.
    link.atomic(folder/'MUSE_REQUEST_ENRICHED.zip',enriched)
    notify('Muse · hoàn thiện kịch bản V8.6')
    result=muse.run_prompt(prompt,'SCREENPLAY_PACKAGE')
    dest=folder/'MUSE_RESULT.zip';data=compiler(enriched,result)
    if dest.exists():
        with zipfile.ZipFile(dest) as old,zipfile.ZipFile(io.BytesIO(data)) as new:
            names=set(old.namelist());link.require(names==set(new.namelist()) and all(old.read(n)==new.read(n) for n in names if n!='manifest.json'),'MUSE_COMPILER_RESULT_CHANGED')
    else:link.atomic(dest,data)
    from .hf11_repair import prepare_import
    dest=Path(prepare_import(store,pid,dest,'MUSE2API',notify));check=hf10_repair.preflight(store,pid,dest);link.save(folder/'PREFLIGHT_MUSE.json',check)
    if not check['ok']:return dict(rec,state='REVIEW_REQUIRED',validation_error=check['error'],result_path=str(dest),result_sha256=link.sha(dest.read_bytes()))
    from .hf16_fact_repair import audit_and_repair
    dest,audit=audit_and_repair(dest.read_bytes(),pack,muse,folder,store,pid,dest,notify,allow_repair=True)
    return dict(rec,state='DRAFT_READY' if audit['state'] in ('AI_REVIEWED_PASS','NOT_REQUIRED') else 'REVIEW_REQUIRED',result_path=str(dest),result_sha256=link.sha(dest.read_bytes()),research_version=research.SCHEMA,evidence_sha256=research.hash_obj(pack),fact_audit=audit,validation_error='' if audit['state'] in ('AI_REVIEWED_PASS','NOT_REQUIRED') else 'FACT_AUDIT_REVIEW_REQUIRED')
