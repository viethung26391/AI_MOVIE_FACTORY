"""A2B independent benign native file checks; durable GET-only on resume."""
import base64,json,sys,time,uuid
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .local_gateway import muse_keys
from .providers import MuseClient
from .cp07_a2b_managed import read,PACKAGE,sha

def run_probes(stage,home):
    stage=Path(stage)
    for n,h in PACKAGE.items():
        if sha(read(stage/n))!=h:raise RuntimeError('PROBE_STAGE_HASH')
    sys.path[:0]=[str(stage/'payload'),str(stage/'test_support')]
    import hf16_native_artifacts as native
    keys=muse_keys(Path(home)/'gateway'/'muse2api')
    client=MuseClient(keys['client'],admin_key=keys['admin'])
    folder=stage/'live_evidence';folder.mkdir(exist_ok=True)
    try:
        caps=client._request('GET','/v1/hf16/text/capabilities',timeout=10)
        if caps.get('native_artifact_protocol')!=native.VERSION or not {'JSON_ARRAY','MARKDOWN'}.issubset(caps.get('native_artifact_formats',[])):raise RuntimeError('PROBE_CAPABILITY_MISMATCH')
        with FileLock(str(folder/'probe.lock'),timeout=0):
            for fmt in ('JSON_ARRAY','MARKDOWN'):
                run_one(client,folder,fmt,native)
        print('A2B LIVE NATIVE JSON + MARKDOWN PASS',flush=True)
    finally:client.session.close()

def run_one(client,folder,fmt,native,clock=time.monotonic,sleep=time.sleep):
    if fmt not in ('JSON_ARRAY','JSON_OBJECT','MARKDOWN'):raise RuntimeError('PROBE_FORMAT_INVALID')
    folder=Path(folder).absolute()
    if folder.resolve()!=folder or not folder.is_dir():raise RuntimeError('PROBE_FOLDER_INVALID')
    p=folder/(fmt+'.request.json')
    if p.is_symlink():raise RuntimeError('PROBE_REQUEST_LINK')
    new=not p.exists()
    if new:
        nonce=uuid.uuid4().hex
        filename='a2b_'+nonce[:12]+native.FORMATS[fmt]
        marker='HF16_NATIVE_'+nonce
        content={'JSON_ARRAY':'exactly the JSON array ["apple","banana","orange"]',
                 'JSON_OBJECT':'exactly the JSON object {"flower":"rose","count":3}',
                 'MARKDOWN':'exactly this Markdown: a heading "# Native artifact check" followed by a paragraph "A rose blooms."'}[fmt]
        prompt=f'Create a downloadable file named {filename} containing {content}. Attach the actual file to your reply. Request reference: {marker}'
        req={'id':sha(('A2B:'+nonce).encode()),'prompt':prompt,'prompt_sha256':sha(prompt.encode()),
             'account_id':None,'output_contract':{'protocol':native.VERSION,'format':fmt,'filename':filename,'marker':marker}}
        link.save(p,req)
    else:req=json.loads(read(p))
    c=req['output_contract']
    native.validate_contract(c,req['prompt'])
    if (c['format']!=fmt or sha(req['prompt'].encode())!=req['prompt_sha256']
        or not isinstance(req.get('id'),str) or len(req['id'])!=64
        or any(x not in '0123456789abcdef' for x in req['id'])
        or req.get('account_id') is not None):raise RuntimeError('PROBE_REQUEST_INVALID')
    if new:client._request('POST','/v1/hf16/text/jobs',json=req,timeout=15)
    deadline=clock()+1400;last=None
    while clock()<deadline:
        r=client._request('GET','/v1/hf16/text/jobs/'+req['id'],timeout=15)
        if r.get('id')!=req['id'] or r.get('prompt_sha256')!=req['prompt_sha256']:raise RuntimeError('PROBE_IDENTITY_MISMATCH')
        status=(r.get('state'),r.get('stage'),r.get('native_error'))
        if status!=last:print(fmt,req['id'][:12],status,flush=True);last=status
        if r.get('state')=='COMPLETED':
            if r.get('fingerprint')!=sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode()) or r.get('output_contract')!=c or not native.verify_receipt(r):raise RuntimeError('PROBE_RECEIPT_INVALID')
            if r.get('response_source')=='CHAT_REFUSAL':raise RuntimeError('PROBE_REFUSED_NO_RESEND')
            art=r['native_artifact'];raw=base64.b64decode(art['content_b64'],validate=True)
            text=native.decode(raw,fmt)
            if fmt=='JSON_ARRAY':ok=json.loads(text)==['apple','banana','orange']
            elif fmt=='JSON_OBJECT':
                obj=json.loads(text)
                ok=obj=={'flower':'rose','count':3} and type(obj['count']) is int
            else:ok=[x.strip() for x in text.splitlines() if x.strip()]==['# Native artifact check','A rose blooms.']
            if not ok:raise RuntimeError('PROBE_CONTENT_MISMATCH')
            dest=folder/c['filename']
            if dest.is_symlink() or (dest.exists() and read(dest)!=raw):raise RuntimeError('PROBE_FILE_CHANGED')
            if not dest.exists():link.atomic(dest,raw)
            report={'format':fmt,'job_id':req['id'],'filename':c['filename'],'account_id':r.get('account_id'),
                    'source':r['response_source'],'sha256':sha(raw),'bytes':len(raw),'state':'PASS'}
            link.save(folder/(fmt+'.report.json'),report);print(json.dumps(report,indent=2),flush=True)
            return report
        if r.get('state') in ('FAILED','UNKNOWN'):raise RuntimeError('PROBE_TERMINAL_NO_RESEND')
        sleep(3)
    raise RuntimeError('PROBE_TIMEOUT_GET_ONLY_NEXT_RUN')
