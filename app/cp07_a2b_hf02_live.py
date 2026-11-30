"""HF02 live acceptance, no patch/restart and no old JSON-array replay.
The independent JSON object fixture tests the production JSON shape.
Only explicit --live may create one new job per format; a resume is GET-only.
"""
import argparse,importlib,json,sys
from pathlib import Path
from filelock import FileLock
from . import cp07_a2b_managed as old
from .cp07_a2b_menu_hotfix import check_state,ready
from .cp07_a2b_menu_patch import NEW
from .cp07_a2b_probe import run_one
from .muse2api_manager import GatewayManager
from .local_gateway import muse_keys
from .providers import MuseClient

def inspect_prior(client,stage,native):
    p=stage/'live_evidence'/'JSON_ARRAY.request.json'
    req=json.loads(old.read(p))
    c=req['output_contract']
    native.validate_contract(c,req['prompt'])
    jid=req['id']
    if (not isinstance(jid,str) or len(jid)!=64 or not jid.startswith('e2a5404bced7')
        or any(x not in '0123456789abcdef' for x in jid)
        or c['format']!='JSON_ARRAY' or req.get('account_id') is not None
        or old.sha(req['prompt'].encode())!=req['prompt_sha256']):
        raise RuntimeError('HF02_PRIOR_REQUEST_INVALID')
    r=client._request('GET','/v1/hf16/text/jobs/'+jid,timeout=10)
    if (r.get('id')!=jid or r.get('prompt_sha256')!=req['prompt_sha256']
        or r.get('fingerprint')!=old.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode())
        or r.get('output_contract')!=c):
        raise RuntimeError('HF02_PRIOR_IDENTITY_MISMATCH')
    state=r.get('state')
    if state not in ('UNKNOWN','FAILED','COMPLETED'):raise RuntimeError('HF02_PRIOR_NOT_TERMINAL')
    if state=='COMPLETED':
        if not native.verify_receipt(r):raise RuntimeError('HF02_PRIOR_RECEIPT_INVALID')
        if r.get('response_source')=='CHAT_REFUSAL':raise RuntimeError('HF02_PRIOR_REFUSED_REVIEW')
    print('PRIOR JSON ARRAY:',jid[:12],state,'GET ONLY - NO RESEND',flush=True)
    return state

def load_native(stage):
    expected=dict(old.PACKAGE)
    expected['payload/'+old.NATIVE]=NEW
    for n,h in expected.items():
        if old.sha(old.read(stage/n))!=h:raise RuntimeError('HF02_STAGE_HASH')
    sys.path[:0]=[str(stage/'payload'),str(stage/'test_support')]
    native=importlib.import_module('hf16_native_artifacts')
    if Path(native.__file__).resolve()!=(stage/'payload'/old.NATIVE).resolve():
        raise RuntimeError('HF02_NATIVE_IMPORT_SCOPE')
    return native

def execute(client,prior,folder,native):
    caps=client._request('GET','/v1/hf16/text/capabilities',timeout=10)
    if (caps.get('protocol')!='HF16_TEXT_V1' or caps.get('native_artifact_protocol')!=native.VERSION
        or not {'JSON_OBJECT','MARKDOWN'}.issubset(caps.get('native_artifact_formats',[]))):
        raise RuntimeError('HF02_LIVE_CAPABILITY_MISMATCH')
    inspect_prior(client,prior,native)
    # Both fixtures have their own persisted task IDs; do not delete ledgers.
    for fmt in ('JSON_OBJECT','MARKDOWN'):
        run_one(client,folder,fmt,native)
    print('A2B HF02 LIVE JSON OBJECT + MARKDOWN PASS',flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',action='store_true')
    a=p.parse_args()
    if not a.live:raise RuntimeError('HF02_EXPLICIT_LIVE_REQUIRED')
    if sys.version_info[:2]!=(3,12) or sys.maxsize<=2**32:raise RuntimeError('PYTHON_312_X64_REQUIRED')
    home=old.HOME;manager=GatewayManager(home)
    stage=home/'gateway'/'A2B_NATIVE_STAGE_HF02'
    prior=home/'gateway'/'A2B_NATIVE_STAGE_01'
    if stage.resolve()!=stage.absolute():raise RuntimeError('HF02_STAGE_SCOPE')
    with FileLock(str(home/'gateway'/'A2B_NATIVE_PATCH.lock'),timeout=0):
        if check_state(manager.directory)!=NEW:raise RuntimeError('HF02_NOT_INSTALLED')
        ready(manager)
        native=load_native(stage)
        folder=stage/'live_evidence'
        if folder.resolve()!=folder.absolute():raise RuntimeError('HF02_EVIDENCE_SCOPE')
        folder.mkdir(exist_ok=True)
        keys=muse_keys(manager.directory)
        client=MuseClient(keys['client'],admin_key=keys['admin'])
        try:
            with FileLock(str(folder/'probe.lock'),timeout=0):
                execute(client,prior,folder,native)
        finally:client.session.close()

if __name__=='__main__':
    try:main()
    except Exception as ex:
        msg=str(ex)
        print('A2B HF02 LIVE NOT PASS:',type(ex).__name__,msg if msg.startswith(('HF02_','PROBE_','PYTHON_')) else '',file=sys.stderr,flush=True)
        raise SystemExit(1)
