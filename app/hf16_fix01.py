"""Conservative GENRE01 FIX01 helpers. No creative synthesis or provider calls."""
import io,json,zipfile
from pathlib import Path
from . import gpt_gateway_link as link


def normalize_draft(raw):
    """Only a verified list of nonempty editorial strings -> newline-separated string.
    No other types or fields are coerced, no dialogue/asset/scene changes.
    """
    m=link.inspect(raw,'PRODUCTION_PACKAGE')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files={n:z.read(n) for n in z.namelist() if n!='manifest.json'}
    plan=json.loads(files['result.json'])
    link.require(all(plan.get(k)==m[k] for k in ('project_id','request_id','base_revision','task_type')),'DRAFT_REQUEST_MISMATCH')
    review=plan.get('dialogue_review')
    notes=review.get('revision_notes') if isinstance(review,dict) else None
    if not isinstance(notes,list) or not notes or not all(isinstance(x,str) and x.strip() for x in notes):return raw,[]
    review['revision_notes']='\n'.join(notes)
    files['result.json']=json.dumps(plan,ensure_ascii=False,indent=2).encode()
    for e in m['files']:
        if e['path']=='result.json':e.update(bytes=len(files['result.json']),sha256=link.sha(files['result.json']))
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in list(files.items())+[('manifest.json',json.dumps(m,ensure_ascii=False).encode())]:
            z.writestr(zipfile.ZipInfo(n),b,compress_type=zipfile.ZIP_DEFLATED)
    fixed=out.getvalue();link.inspect(fixed,'PRODUCTION_PACKAGE')
    return fixed,[{'field':'dialogue_review.revision_notes','from':'list[string]','to':'string','count':len(notes),'operation':'join_with_newline'}]


def normalized_file(path):
    path=Path(path);raw=path.read_bytes();fixed,changes=normalize_draft(raw)
    if not changes:return path,changes
    dest=path.parent/('GPT_RESULT_LOCAL_'+link.sha(raw)[:20]+'.zip')
    if dest.exists():link.require(dest.read_bytes()==fixed,'LOCAL_REPAIR_HASH_MISMATCH')
    else:link.atomic(dest,fixed)
    link.save(path.parent/('PREFLIGHT_LOCAL_'+link.sha(raw)[:20]+'.json'),{'source_sha256':link.sha(raw),'result_sha256':link.sha(fixed),'changes':changes,'state':'NORMALIZED_NOT_VALIDATED'})
    return dest,changes

# Reasoning applies only to TEXT jobs; main screenplay remains high in AUTO.
LOW={'JSON_NORMALIZE','FORMAT_REPAIR','EXTRACT','CLASSIFY_GENRE'}
MEDIUM={'RESEARCH_PLAN','MUSIC_SPOTTING','MIX_GAIN','SUBTITLE','SUBTITLE_TRANSLATION','VOICE_DESIGN','PROP_DESIGN','FACT_REPAIR'}

def choose_effort(task,selected,auto=False):
    if not auto:return selected,'MANUAL'
    task=str(task).upper()
    if task in LOW:return 'low','AUTO_SIMPLE_TASK'
    if task in MEDIUM:return 'medium','AUTO_SPECIALIST_TASK'
    return 'high','AUTO_CREATIVE_OR_UNCLASSIFIED'

# These are budgets under existing 1.4 MB transport cap, not model capacity claims.
TEXT_BUDGET={'UFS_PUBLICATION_COPY':0,'UFS_CONCEPT_SELECTION':0,'SCREENPLAY':512000,'SCREENPLAY_REVISION':512000,'SCRIPT_DOCTOR':384000,'FACT_REPAIR':0,'FACT_AUDIT':0,'FACT_CHECK':0,'RESEARCH_PLAN':0,'MUSIC_SPOTTING':32000,'MIX_GAIN':32000,'EDIT_DECISION':256000,'SHOT_DIRECTION':128000,'DIRECTION_FIX':32000,'REVIEW_SHOT':32000}

def text_budget(task):return TEXT_BUDGET.get(str(task).upper(),68000)

# Conservative byte-level preflight. Model context/token limits are not inferred.
TEXT_LIMIT=1_400_000
def budget_for_text(task,base_bytes):
    if base_bytes>=TEXT_LIMIT:raise ValueError('CONTEXT_PREFLIGHT: mandatory data exceeds Studio transport limit; no submission')
    # Reserve metadata/escaping overhead; final serialization is measured separately.
    return min(text_budget(task),max(0,(TEXT_LIMIT-base_bytes-16000)//2))

def active_tasks(store,limit=3):
    states=("RUNNING","WAITING_REMOTE","QUEUED","WAITING_APPROVAL")
    where="state IN (?,?,?,?)"
    rows=store.many("SELECT * FROM workflow_progress WHERE "+where+" ORDER BY updated_at DESC LIMIT ?",states+(limit,))
    total=store.one("SELECT COUNT(*) AS n FROM workflow_progress WHERE "+where,states)['n']
    return rows,total


def note_path(home,pid,revision,kind='creative'):
    link.require(isinstance(pid,str) and link.ID.fullmatch(pid) and type(revision) is int and revision>=0,'INVALID_NOTE_IDENTITY')
    link.require(kind in ('creative','revision'),'INVALID_NOTE_KIND')
    return Path(home)/'hf16'/pid/'creative_notes'/(('REV_' if kind=='creative' else 'REVISION_')+str(revision)+'.json')
def save_note(home,pid,revision,note,kind='creative'):
    link.require(isinstance(note,str),'INVALID_NOTE')
    link.save(note_path(home,pid,revision,kind),{'project_id':pid,'revision':revision,'note':note})
def read_note(home,pid,revision,kind='creative'):
    p=note_path(home,pid,revision,kind)
    if not p.is_file():return ''
    obj=link.load(p);link.require(obj.get('project_id')==pid and obj.get('revision')==revision and isinstance(obj.get('note'),str),'NOTE_IDENTITY_MISMATCH')
    return obj['note']


def context_preflight_zip(raw,workflow_path):
    """Conservative bound for V8.6 text envelope, NOT a token capacity test."""
    link.inspect(raw,'REQUEST')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        context={n:z.read(n).decode('utf-8') for n in z.namelist() if not n.startswith('workflow/') and n!='START_HERE.md'}
    with zipfile.ZipFile(workflow_path) as z:
        docs={n:z.read(n).decode('utf-8') for n in z.namelist() if n!='SHA256SUMS.txt' and n.endswith(('.md','.json'))}
    # Existing gateway uses two JSON dumps of these same objects plus fixed system instructions.
    size=sum(len(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()) for x in (context,docs))
    limit=1_500_000
    if size+16000>limit:raise ValueError('CONTEXT_PREFLIGHT: V8.6 envelope exceeds conservative gateway bound; request retained, no submission')
    return {'context_and_workflow_bytes':size,'reserved_instruction_bytes':16000,'gateway_text_limit_bytes':limit,'model_context_verified':False,'request_sha256':link.sha(raw)}


def probe_gpt_context(gpt,size,folder):
    """Opt-in synthetic marker test. Does not certify general semantic comprehension."""
    import hashlib
    if size not in (256000,512000,1000000):raise ValueError('Only 256/512/1000 KB probes fit the present Gateway limit; 2/5 MB require a gateway change')
    # Deterministic public synthetic content, not user project data or credentials.
    marker=[hashlib.sha256(f'FIX01 probe {size} marker {i}'.encode()).hexdigest()[:16] for i in range(3)]
    chunk=' '.join(hashlib.sha256(f'FIX01 probe {size} filler {i}'.encode()).hexdigest()[:24] for i in range(size//24+4))
    half=size//2
    body=f'FIRST MARKER={marker[0]}\n'+chunk[:half]+f'\nMIDDLE MARKER={marker[1]}\n'+chunk[half:size]+f'\nLAST MARKER={marker[2]}'
    result=gpt.run('CONTEXT_PROBE',{'synthetic_text':body},'Return a JSON object with keys first, middle, last containing the exact three marker values from the supplied text. No other content.')
    got=[result.get(k) for k in ('first','middle','last')] if isinstance(result,dict) else []
    out={'schema':'HF16_CONTEXT_PROBE_V1','requested_synthetic_bytes':size,'actual_text_bytes':len(body.encode()),'marker_match':got==marker,'model':gpt.model,'status':'MARKERS_MATCH' if got==marker else 'MARKERS_MISMATCH','limitations':'Synthetic retrieval test only; not proof of model semantic quality, output capacity, or 5 MB support.'}
    link.save(Path(folder)/f'CONTEXT_PROBE_{size}.json',out);return out


def muse_pool_probe(client,folder,notify=lambda *_:None):
    """Explicit test of pool chat, no claim of per-account text capability."""
    from datetime import datetime,timezone
    from .hf15_auto import parse_json
    from .hf16_collaboration import refusal
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    p=folder/'MUSE_POOL_PROBE.json'
    # Explicit request may repeat a completed probe, but never an ambiguous one.
    if p.is_file() and link.load(p).get('state') in ('SUBMIT_PENDING','TIMEOUT_UNKNOWN'):raise ValueError('Previous pool test unresolved; no duplicate submission')
    out={'schema':'HF16_MUSE_POOL_PROBE_V1','state':'CHECKING','created_at':datetime.now(timezone.utc).isoformat(),'scope':'POOL_ONLY_NOT_PER_ACCOUNT','checks':[]}
    link.save(p,out)
    try:
        health=client.health();out['checks'].append({'check':'gateway','state':'RESPONSE_RECEIVED','models':len(health.get('gateway_models',{}).get('data',[]))})
    except Exception:
        out.update(state='GATEWAY_CHECK_FAILED');link.save(p,out);return out
    for name,prompt in [('TEXT','Reply with the single word READY.'),('JSON','Return exactly one JSON object with status equal to READY: {"status":"READY"}.')]:
        notify('Muse pool test · '+name);out['state']='SUBMIT_PENDING';link.save(p,out)
        try:r=client._request('POST','/v1/chat/completions',json={'model':'muse-spark','messages':[{'role':'user','content':prompt}],'stream':False,'timeout':90},timeout=120)
        except Exception:
            out['state']='TIMEOUT_UNKNOWN';link.save(p,out);return out
        text=''
        try:
            choice=r['choices'][0];text=choice['message']['content'];link.require(isinstance(text,str) and choice.get('finish_reason')=='stop','INVALID_RESPONSE')
            ok=text.strip()=='READY' if name=='TEXT' else parse_json(text)=={'status':'READY'}
        except (ValueError,KeyError,TypeError,IndexError):
            ok=False
        state='MARKER_MATCH' if ok else 'REFUSED' if isinstance(text,str) and refusal(text) else 'MARKER_MISMATCH'
        out['checks'].append({'check':name,'state':state,'response_text':text if isinstance(text,str) else '', 'account_id':r.get('account_id') if isinstance(r,dict) else None,'account_attribution':'GATEWAY_REPORTED_ONLY'})
        out['state']='COMPLETED' if ok else 'REVIEW_REQUIRED';link.save(p,out)
        if not ok:return out
    return out


def classify_muse_error(exc):
    # Do not infer whether a 401 was the local API key or upstream account session.
    import re
    m=re.match(r'^HTTP (\d{3}):',str(exc))
    code=int(m.group(1)) if m else None
    return {'state':'TIMEOUT_UNKNOWN','http_status':code,'error_class':('AUTH_REJECTED_UNATTRIBUTED' if code in (401,403) else 'HTTP_ERROR_UNATTRIBUTED' if code else 'TRANSPORT_OR_RESPONSE_ERROR'),'submission_outcome':'UNCONFIRMED_NO_AUTO_REPLAY'}

def muse_session_probes(client,profiles,folder,notify=lambda *_:None):
    """Test the known account binding, never infer chat routing from session status."""
    from datetime import datetime,timezone
    out={'schema':'HF16_MUSE_SESSION_PROBES_V1','created_at':datetime.now(timezone.utc).isoformat(),'scope':'SESSION_ONLY_NOT_CHAT_OR_MEDIA_CAPABILITY','checks':[]}
    p=Path(folder)/'MUSE_SESSIONS.json'
    # IDs come from the local login profile mapping, not label/order.
    seen=set();mapped=[x.get('gateway_account_id') for x in profiles if x.get('gateway_account_id')]
    for row in profiles:
        aid=row.get('gateway_account_id');label=row.get('label','Muse');notify('Kiểm tra phiên '+str(label))
        r={'label':label,'session':'UNMAPPED','chat':'NOT_TESTED','media':'NOT_TESTED'}
        if aid and mapped.count(aid)==1 and aid not in seen:
            seen.add(aid)
            try:
                x=client.account_test(aid);r['session']='VALID' if x.get('ok') is True else 'NOT_CONFIRMED'
            except Exception as e:r.update(session='NOT_CONFIRMED',error_class=classify_muse_error(e)['error_class'])
        elif aid:r['session']='AMBIGUOUS_BINDING'
        out['checks'].append(r);link.save(p,out)
    return out
