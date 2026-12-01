"""Exact SR01 -> SR02 send-boundary fix. Offline patch, no network or install."""
import hashlib
from pathlib import Path

BASE = {'hf16_native_artifacts.py':'ccb526c45e04e6b8c47a7de12804afffd7ddbfaf21a037e675f8e26faddf9d28',
        'hf16_text_jobs.py':'a5f0900bb86d83ace549f802f38bdb03ebc129137e4221f3fc57b80a76f3c566'}
CANDIDATE = {'hf16_native_artifacts.py': 'f94da9d4c00699286b7d423fe9c414da65582f1324340fef2e2175aab0827be9', 'hf16_text_jobs.py': 'e27a393d030e17ea71fd0874e323bb0d7730e9445fe2e65efcbe1b8e71465077'}

def sha(raw):return hashlib.sha256(raw).hexdigest()

def replace(s,old,new):
    if s.count(old)!=1:raise ValueError('SR02_PATCH_ANCHOR_MISMATCH')
    return s.replace(old,new,1)

def patch(raws):
    if {k:sha(v) for k,v in raws.items()}!=BASE:raise ValueError('SR02_BASE_SHA_MISMATCH')
    a=raws['hf16_native_artifacts.py'].decode('utf-8')
    a=replace(a,'    engine.ensure_page(cookies, expires, account_id=aid)\n    engine.reset_thread(for_chat=False)', '''    progress(stage='NATIVE_PAGE_PREPARE')
    engine.ensure_page(cookies, expires, account_id=aid)
    engine.reset_thread(for_chat=False)''')
    a=replace(a,'    sent = engine._send(prompt, single_attempt=True)', '''    # This is the first potentially submitting operation in collect.
    # The worker's synchronous progress callback durably commits the marker.
    # A callback failure must abort before _send is called.
    progress(stage='NATIVE_SEND_BOUNDARY',send_boundary=True)
    sent = engine._send(prompt, single_attempt=True)''')
    j=raws['hf16_text_jobs.py'].decode('utf-8')
    j=replace(j,"'receipt_version':'FIX01E'", "'receipt_version':'SR02_BOUNDARY_V1','native_pre_send_boundary_v1':True")
    j=replace(j,'''                # Durable marker MUST precede send. No replay if the marker was committed.
                stage='SEND_BOUNDARY';update(stage=stage,send_boundary=True);send_started=True
                stage='RESPONSE_RECEIVE';artifact_meta={}
                if 'output_contract' in req:
                    stage='NATIVE_ARTIFACT_RECEIVE'
                    opts={'conversation':req['conversation_policy']} if 'conversation_policy' in req else {}
                    text,artifact_meta=native.collect(engine,acc['cookies'],acc.get('cookies_exp'),aid,req['prompt'],req['output_contract'],progress=update,**opts)
                else:
                    text=engine.chat''', '''                artifact_meta={}
                if 'output_contract' in req:
                    # Native preparation is not a submit. Keep the boundary
                    # false until collect reaches its actual first send call.
                    stage='NATIVE_PAGE_PREPARE';update(stage=stage)
                    def native_progress(**kw):
                        nonlocal stage,send_started
                        stage=kw.get('stage',stage)
                        if 'send_boundary' in kw:
                            if (kw['send_boundary'] is not True or stage!='NATIVE_SEND_BOUNDARY'
                                or send_started):raise ValueError('ARTIFACT_BOUNDARY_INVALID')
                            update(**kw)
                            send_started=True
                        else:update(**kw)
                    opts={'conversation':req['conversation_policy']} if 'conversation_policy' in req else {}
                    text,artifact_meta=native.collect(engine,acc['cookies'],acc.get('cookies_exp'),aid,req['prompt'],req['output_contract'],progress=native_progress,**opts)
                    if not send_started:raise ValueError('ARTIFACT_BOUNDARY_MISSING')
                else:
                    # Legacy engine.chat remains conservatively bounded.
                    stage='SEND_BOUNDARY';update(stage=stage,send_boundary=True);send_started=True
                    stage='RESPONSE_RECEIVE'
                    text=engine.chat''')
    out={'hf16_native_artifacts.py':a.encode(),'hf16_text_jobs.py':j.encode()}
    for k,v in out.items():compile(v,k,'exec')
    if {k:sha(v) for k,v in out.items()}!=CANDIDATE:raise ValueError('SR02_CANDIDATE_SHA_MISMATCH')
    return out
