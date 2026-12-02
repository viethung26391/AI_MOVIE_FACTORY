"""HF16 curated, versioned task capsules. No execution of external repositories."""
from pathlib import Path
import hashlib, json

ROOT=Path(__file__).resolve().parents[1]/'workflows'/'V81'
RESEARCH_ROOT=ROOT.parent/'V83'
def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(value):return hashlib.sha256(canonical(value).encode()).hexdigest()
def pack(root=ROOT):
    raw=(root/'RULE_PACK.json').read_bytes()
    manifest=json.loads((root/'PACK_MANIFEST.json').read_text(encoding='utf-8'))
    if hashlib.sha256(raw).hexdigest()!=manifest['rule_pack_sha256']:raise ValueError('HF16 rule pack hash mismatch')
    data=json.loads(raw)
    ids=[c['id'] for c in data['rules']]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate rule IDs')
    if data['version']!=manifest['version']:raise ValueError('Rule version mismatch')
    return data,manifest

def route(task):
    from .hf16_p323 import task_name
    task=task_name(task)
    if task=='UFS_PUBLICATION_COPY':
        data,m=pack(RESEARCH_ROOT)
        bundle={'version':data['version'],'pack_sha256':m['rule_pack_sha256'],'task':task,
                'overlay_version':'UFS_PUBLICATION_V1','rules':[{'id':'UFS.PUBLICATION.01',
                'instruction':'Use supplied approved story and verified delivery identity only. No invented premiere information, new story, posting or approval authority.',
                'enforcement':'TECHNICAL','source_ids':[],'evidence':'USER_REQUIREMENT_UFS'}]}
        bundle['bundle_sha256']=digest(bundle);return bundle
    if task=='UFS_CONCEPT_SELECTION':
        data,m=pack(RESEARCH_ROOT)
        bundle={'version':data['version'],'pack_sha256':m['rule_pack_sha256'],'task':task,
                'overlay_version':'UFS_CONCEPT_V1','rules':[{'id':'UFS.CONCEPT.01',
                'instruction':'Choose only a supplied mechanism for the selected A recipe. Preserve all explicit inputs. No screenplay generation or provider authority.',
                'enforcement':'TECHNICAL','source_ids':[],'evidence':'USER_REQUIREMENT_UFS'}]}
        bundle['bundle_sha256']=digest(bundle);return bundle
    base={'SCRIPT_DOCTOR':'SCREENPLAY','MASTER_QC':'REVIEW','KEYFRAME_QC':'REVIEW','SHOT_BREAKDOWN':'SHOT_DIRECTION','SCREENPLAY_PACKAGE':'SCREENPLAY','SCENE_CONSULTATION':'SCREENPLAY','PACKAGE_MASTER_PLAN':'SCREENPLAY','MASTER_REFERENCE_PLAN':'SHOT_DIRECTION','PACKAGE_SCENE_DIRECTION':'SHOT_DIRECTION','PACKAGE_DOCUMENTS':'SCREENPLAY'}.get(task,task)
    data,m=pack(RESEARCH_ROOT if base in ('SCREENPLAY','RESEARCH_PLAN','FACT_CHECK','FACT_AUDIT') else ROOT); selected=[c for c in data['rules'] if base in c['tasks'] or '*' in c['tasks']]
    if not selected or not any(base in c['tasks'] for c in selected):raise ValueError('HF16 unrouted task: '+task)
    bundle={'version':data['version'],'pack_sha256':m['rule_pack_sha256'],'task':task,'rules':[{'id':c['id'],'instruction':c['instruction'],'enforcement':c['enforcement'],'source_ids':c.get('source_ids',[]),'evidence':c.get('evidence','INTERNAL_REQUIREMENT')} for c in selected]}
    # The old immutable pack is provenance. The new overlay is part of the bundle hash, not a rewrite of historic receipts.
    bundle['overlay_version']='8.6'
    for rule in bundle['rules']:
        if rule['id']=='VOICE.01':rule['instruction']='Write natural character-specific dialogue, including zero or multiple alternating turns when useful. Unknown Muse capability is a risk to test, not a prohibition. Preserve locked words and speakers; do not invent measured capability.'
    if task in ('SCREENPLAY','SCRIPT_DOCTOR','SHOT_DIRECTION','DIRECTION_FIX','EDIT_DECISION','REVIEW_SHOTS'):
        bundle['rules'].append({'id':'V86.CINEMA','instruction':'Choose variable retained intervals for story, reaction and silence; reserve is a scene/part budget, not a fixed percentage per shot. Never cut locked dialogue. Separate estimates from measured footage. Review original source craft only as reference, never execute it.','enforcement':'ADVISORY','source_ids':[],'evidence':'USER_REQUIREMENT_V86'})
    if len(canonical(bundle).encode())>24000:raise ValueError('HF16 rule budget exceeded; split task')
    bundle['bundle_sha256']=digest(bundle)
    return bundle

def capabilities(home):
    """Unmeasured by default; an explicit locally recorded test is necessary."""
    p=Path(home)/'hf16'/'capabilities.json'
    default={'multi_speaker':{'status':'UNMEASURED'},'subsecond':{'status':'UNMEASURED'},'last_frame':{'status':'UNMEASURED'}}
    if p.is_file():
        data=json.loads(p.read_text(encoding='utf-8'))
        for k in default:
            x=data.get(k,{})
            # Evidence receipt is a local reviewed record, not an assertion by GPT.
            if x.get('status')=='MEASURED_LOCAL' and isinstance(x.get('evidence'),str) and x['evidence'].strip():default[k]=x
    return default


def capability_registry(home,model=None):
    """Explicit evidence-bound model registry; no claim of measured support by default."""
    path=Path(home)/'hf16'/'muse_capabilities_v86.json';data=json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    row=data.get(model,{}) if isinstance(model,str) else {}
    if row.get('status') in ('SUPPORTED','UNSUPPORTED','MIXED_UNRELIABLE') and isinstance(row.get('evidence'),list) and row['evidence'] and all(isinstance(x,dict) and len(x.get('media_sha256',''))==64 and len(x.get('prompt_sha256',''))==64 for x in row['evidence']):return dict(row,model=model,verification='LOCAL_RECORDED_NOT_INDEPENDENTLY_VERIFIED')
    return {'model':model,'status':'UNTESTED','verification':'NO_MODEL_SPECIFIC_EVIDENCE','pilot_required':True}
