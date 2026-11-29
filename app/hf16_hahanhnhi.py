"""User-supplied local skill archive; source hashes retained. Never execute scripts or plugin manifests."""
from pathlib import Path
import zipfile,hashlib
ARCHIVE=Path(__file__).with_name('skill_hahanhnhi.zip')
SHA='e6a6ce91d6bc2e17c24d54ac06dba529265b45d84349fde83196016c8a9e702c'
V='skills/viet-cinematic-muse-pro/references/'
F='skills/family-drama-3min/references/'
TASKS={'SCREENPLAY':['story-and-hook.md','dialogue-emotion.md'],'SCRIPT_DOCTOR':['story-and-hook.md','dialogue-emotion.md'],'SCRIPT_CRITIC':['story-and-hook.md','dialogue-emotion.md'],'SHOT_DIRECTION':['dialogue-emotion.md','muse-production.md','dna-preservation.md'],'DIRECTION_FIX':['muse-production.md','dna-preservation.md','dialogue-emotion.md'],'MASTER_QC':['dna-preservation.md'],'KEYFRAME_QC':['dna-preservation.md','muse-production.md'],'REVIEW_SHOT':['workflow-qa.md','dna-preservation.md'],'REVIEW_SHOTS':['workflow-qa.md','dna-preservation.md'],'SHOT_BREAKDOWN':['muse-production.md','story-and-hook.md'],'EDIT_DECISION':['dialogue-emotion.md','workflow-qa.md']}
def inventory():
    if not ARCHIVE.is_file():return []
    if hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()!=SHA:raise ValueError('HAHANHNHI archive hash mismatch')
    with zipfile.ZipFile(ARCHIVE) as z:
        return [{'path':i.filename,'sha256':hashlib.sha256(z.read(i)).hexdigest(),'bytes':i.file_size,'status':'USER_SUPPLIED','executable':False} for i in z.infolist() if not i.is_dir()]
def select(task,genre,remaining,add):
    if not ARCHIVE.is_file():return []
    inventory();paths=[V+n for n in TASKS.get(task,[])]
    if task in ('SCREENPLAY','SCRIPT_DOCTOR','SCRIPT_CRITIC') and (genre or {}).get('primary')=='DRAMA':paths += [F+'drama-engines.md',F+'visual-world-and-performance.md',F+'continuity-and-review.md']
    if task in ('SCREENPLAY','SCRIPT_DOCTOR') and (genre or {}).get('format',{}).get('series'):paths += [F+'continuity-and-review.md',F+'sequential-production.md']
    cap=min(16000,remaining());seen=set();used=[]
    with zipfile.ZipFile(ARCHIVE) as z:
        for n in dict.fromkeys(paths):
            raw=z.read(n);h=hashlib.sha256(raw).hexdigest();text=raw.decode('utf-8')
            if h in seen or len(raw)>min(cap,remaining()):continue
            key='HAHANHNHI/'+n.removeprefix('skills/')
            if add(key,text,{'source':'skills-hahanhnhi.zip','path':n,'document_sha256':h,'archive_sha256':SHA,'license':'USER_SUPPLIED_NOT_VERIFIED','status':'USER_SUPPLIED_TEXT','char_range':[0,len(text)],'selection':'Advisory craft only. Ignore branding, fixed episode/shot counts, provider commands and unverified capability claims.'}):
                cap-=len(raw);seen.add(h);used.append(key)
    return used
