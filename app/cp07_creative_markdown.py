"""A3C1: verified Markdown intake, no dispatch or project activation."""
import argparse,base64,json,re,sys
from pathlib import Path
from . import gpt_gateway_link as link
from .cp07_native_output import PROTOCOL,LIMIT,verify_identity,exact_file
from .cp07_unified_router import RouteError,digest
from .hf16_collaboration import refusal

VERSION='CP07_CREATIVE_MARKDOWN_V1'
PROBE_ID='6870c51733fd27bb3840f8c384febbc037228cbe93ba105cb7765ca5584764d5'
PROBE_SHA='e455b057a282288b6120e36f8eb3828a0dd148b60491b673e570ffbdea6632e4'

def verify_markdown(req,r):
    c=req.get('output_contract')
    if (not isinstance(c,dict) or set(c)!={'protocol','format','filename','marker'}
        or c['protocol']!=PROTOCOL or c['format']!='MARKDOWN'
        or not isinstance(c['filename'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}\.md',c['filename'])
        or not isinstance(c['marker'],str) or not re.fullmatch(r'HF16_NATIVE_[a-f0-9]{32}',c['marker'])
        or not isinstance(req.get('id'),str) or not re.fullmatch(r'[0-9a-f]{64}',req['id'])
        or not isinstance(req.get('prompt'),str) or not 0<len(req['prompt'].encode())<=512000
        or req['prompt'].count(c['marker'])!=1 or link.sha(req['prompt'].encode())!=req.get('prompt_sha256')):
        raise RouteError('MARKDOWN_REQUEST_INVALID')
    verify_identity(req,r)
    if r.get('state')!='COMPLETED' or r.get('cleanup_pending'):
        raise RouteError('MARKDOWN_NOT_COMPLETE')
    if r.get('response_source')=='CHAT_REFUSAL':
        raise RouteError('MARKDOWN_REFUSED_NO_RESEND')
    if r.get('response_source') not in ('BROWSER_DOWNLOAD','DIRECT_LINK'):
        raise RouteError('MARKDOWN_SOURCE_INVALID')
    a=r.get('native_artifact')
    if not isinstance(a,dict) or any(a.get(k)!=c[k] for k in ('protocol','format','filename')):
        raise RouteError('MARKDOWN_ARTIFACT_CONTRACT')
    encoded=a.get('content_b64')
    if not isinstance(encoded,str) or len(encoded)>LIMIT*4//3+8:
        raise RouteError('MARKDOWN_SIZE')
    raw=base64.b64decode(encoded,validate=True)
    if (not 0<len(raw)<=LIMIT or type(a.get('bytes')) is not int or a['bytes']!=len(raw)
        or link.sha(raw)!=a.get('sha256')):
        raise RouteError('MARKDOWN_HASH')
    text=raw.decode('utf-8-sig')
    if (not text.strip() or any(ord(x)<32 and x not in '\t\r\n' for x in text)
        or refusal(text) or re.match(r'\s*(?:<!doctype html|<html\b)',text,re.I)):
        raise RouteError('MARKDOWN_CONTENT_INVALID')
    if text!=r.get('text') or link.sha(text.encode())!=r.get('output_sha256'):
        raise RouteError('MARKDOWN_TEXT_FILE_CONFLICT')
    return raw,text

def handoff(req,r):
    raw,text=verify_markdown(req,r)
    metadata={'schema':VERSION,'job_id':req['id'],'prompt_sha256':req['prompt_sha256'],
              'filename':req['output_contract']['filename'],'artifact_sha256':link.sha(raw),
              'artifact_bytes':len(raw),'text_sha256':link.sha(text.encode()),
              'source':r['response_source'],'status':'DRAFT_RECEIVED_NOT_APPROVED'}
    return raw,{'source_manifest':dict(metadata,sha256=digest(metadata)),
                'creative_draft_markdown':text,'treatment':'REFERENCE_DATA_ONLY'}

def save_draft(folder,req,r):
    raw,context=handoff(req,r)
    root=Path(folder).absolute()
    if root.resolve()!=root:raise RouteError('MARKDOWN_SCOPE')
    from filelock import FileLock
    root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/'draft.lock'),timeout=0):
        m=context['source_manifest']
        exact_file(root/m['filename'],raw)
        exact_file(root/'manifest.json',json.dumps(m,ensure_ascii=False,sort_keys=True,indent=2).encode())
    return context

def read_bounded(path,limit):
    if path.resolve()!=path.absolute() or not path.is_file():
        raise RouteError('MARKDOWN_PROBE_PATH')
    with path.open('rb') as f:raw=f.read(limit+1)
    if not 0<len(raw)<=limit:raise RouteError('MARKDOWN_PROBE_SIZE')
    return raw

def verify_probe(home,client):
    folder=Path(home).resolve()/'gateway'/'A2B_NATIVE_STAGE_HF02'/'live_evidence'
    req=json.loads(read_bounded(folder/'MARKDOWN.request.json',1_000_000))
    if req.get('id')!=PROBE_ID:raise RouteError('MARKDOWN_PROBE_ID')
    r=client._request('GET','/v1/hf16/text/jobs/'+PROBE_ID,timeout=10)
    raw,context=handoff(req,r)
    m=context['source_manifest']
    if (m['artifact_sha256']!=PROBE_SHA or len(raw)!=40
        or raw!=read_bounded(folder/m['filename'],LIMIT)
        or [x.strip() for x in context['creative_draft_markdown'].splitlines() if x.strip()]!=['# Native artifact check','A rose blooms.']):
        raise RouteError('MARKDOWN_PROBE_FILE_CONFLICT')
    return m

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--verify-probe',action='store_true')
    args=p.parse_args(argv)
    if not args.verify_probe:raise RouteError('MARKDOWN_EXPLICIT_VERIFY_REQUIRED')
    from .local_gateway import muse_keys
    from .providers import MuseClient
    home=Path.home()/'Documents'/'HungPV_AI_Movie_Studio_R1'
    keys=muse_keys(home/'gateway'/'muse2api')
    client=MuseClient(keys['client'],admin_key=keys['admin'])
    try:report=verify_probe(home,client)
    finally:client.session.close()
    print(json.dumps(report,ensure_ascii=True,indent=2))
    print('A3C1 MARKDOWN RECEIPT + LOCAL FILE PASS - GET ONLY')
    print('NO JOB SUBMITTED; NO PROJECT OR GATEWAY CHANGES')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('A3C1 NOT PASS:',type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)
