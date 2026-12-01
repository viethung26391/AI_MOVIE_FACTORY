"""Stage exact-source receiver evidence preservation; never install or send AI requests."""
import hashlib, json, pathlib, sys
BASE = {'hf16_native_artifacts.py': 'f533ab151e0569bdb83dfd1f3459f0df719eea0028850092698b53c33461e354',
        'hf16_text_jobs.py': '866fa30d84bc812de59097f10fca013be16c32f2f972cd4a15da068002c94154'}

CANDIDATE = {'hf16_native_artifacts.py': 'ccb526c45e04e6b8c47a7de12804afffd7ddbfaf21a037e675f8e26faddf9d28',
             'hf16_text_jobs.py': 'a5f0900bb86d83ace549f802f38bdb03ebc129137e4221f3fc57b80a76f3c566'}

def sha(raw): return hashlib.sha256(raw).hexdigest()
def replace(s, old, new):
    if s.count(old) != 1: raise ValueError('PATCH_ANCHOR_MISMATCH')
    return s.replace(old, new, 1)

def patch(raws):
    if {k: sha(v) for k,v in raws.items()} != BASE: raise ValueError('INSTALLED_SOURCE_SHA_MISMATCH')
    a = raws['hf16_native_artifacts.py'].decode('utf-8')
    a = replace(a, 'def collect(engine, cookies, expires, aid, prompt, c, progress=lambda **kw:None,', '''class NativeReviewRequired(ValueError):
    """Private evidence of a stable observed response, NOT a completed result."""
    def __init__(self, text):
        super().__init__('ARTIFACT_EXPECTED_FILE_NOT_FOUND')
        raw = text.encode('utf-8')
        self.observation = {'schema':'HF16_NATIVE_REVIEW_OBSERVATION_V1',
                            'reason':'EXPECTED_FILE_NOT_FOUND', 'text':text,
                            'text_sha256':sha(raw), 'bytes':len(raw)}


def verify_observation(o):
    if not isinstance(o,dict) or set(o)!={'schema','reason','text','text_sha256','bytes'}:return False
    if o['schema']!='HF16_NATIVE_REVIEW_OBSERVATION_V1' or o['reason']!='EXPECTED_FILE_NOT_FOUND':return False
    if not isinstance(o['text'],str) or refusal(o['text']):return False
    try:raw=o['text'].encode('utf-8')
    except UnicodeError:return False
    return (type(o['bytes']) is int and 0<len(raw)<=LIMIT and o['bytes']==len(raw)
            and bool(o['text'].strip()) and o['text_sha256']==sha(raw))


def collect(engine, cookies, expires, aid, prompt, c, progress=lambda **kw:None,''')
    a = replace(a, '    if conversation is not None and thread and not pending:\n        s=snapshot(engine,c,thread=thread)', '    # Observation is not permission to send a clarification. Preserve stable\n    # final evidence even when the request has no conversation policy.\n    if thread and not pending:\n        s=snapshot(engine,c,thread=thread)')
    a = replace(a, "            return review(s,review_reason or 'EXPECTED_FILE_NOT_FOUND')", """            text,meta=review(s,review_reason or 'EXPECTED_FILE_NOT_FOUND')
            if conversation is not None:
                return text,meta  # unchanged existing conversation receipt
            # No conversation policy: do not fabricate CHAT_REVIEW or mark
            # completion. Preserve the original text as private UNKNOWN evidence.
            raise NativeReviewRequired(text)""")
    j = raws['hf16_text_jobs.py'].decode('utf-8')
    j = replace(j, "                        update(state='UNKNOWN' if uncertain else 'FAILED',stage=stage,error=type(ex).__name__,error_detail=detail(ex,stage),send_boundary=uncertain,**diagnostic)", """                        if (uncertain and isinstance(ex,native.NativeReviewRequired)
                            and native.verify_observation(ex.observation)):
                            # Stored in the authenticated job receipt, never in raw logs.
                            # Bind to this exact job/attempt; not a result checkpoint.
                            diagnostic['native_review']={**ex.observation,
                                'id':r['id'],'fingerprint':r['fingerprint'],
                                'prompt_sha256':r['prompt_sha256'],'attempt':r['attempt'],
                                'output_contract':r['output_contract']}
                        update(state='UNKNOWN' if uncertain else 'FAILED',stage=stage,error=type(ex).__name__,error_detail=detail(ex,stage),send_boundary=uncertain,**diagnostic)""")
    result={'hf16_native_artifacts.py':a.encode(),'hf16_text_jobs.py':j.encode()}
    for k,v in result.items():compile(v,k,'exec')
    if {k:sha(v) for k,v in result.items()} != CANDIDATE:raise ValueError('CANDIDATE_SOURCE_SHA_MISMATCH')
    return result

def stage(source, out):
    source=pathlib.Path(source).absolute();out=pathlib.Path(out).absolute()
    if source.resolve()!=source or not source.is_dir():raise ValueError('GATEWAY_SOURCE_SCOPE')
    if out.exists() or out.resolve()!=out or source==out or source in out.parents or out in source.parents:
        raise ValueError('STAGING_PATH_MUST_BE_NEW_AND_SEPARATE')
    raws={}
    for name in BASE:
        p=source/name
        if p.resolve()!=p or p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1000000:
            raise ValueError('GATEWAY_FILE_SCOPE:'+name)
        raws[name]=p.read_bytes()
    result=patch(raws)
    out.mkdir(parents=True,exist_ok=False)
    for k,v in result.items():
        with (out/k).open('xb') as f:f.write(v)
    manifest={'baseline':BASE,'candidate':CANDIDATE,'state':'CANDIDATE_ONLY_NOT_INSTALLED'}
    with (out/'manifest.json').open('x',encoding='utf-8') as f:json.dump(manifest,f,indent=2)
    return manifest

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('Usage: STAGE_MUSE_RECEIVER.py INSTALLED_SOURCE NEW_STAGING_DIRECTORY')
    print(json.dumps(stage(sys.argv[1],sys.argv[2]),indent=2))
    print('MUSE_RECEIVER_STAGED_ONLY_NO_GATEWAY_WRITE_NO_AI_SUBMISSION')
