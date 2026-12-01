"""HF14 local preferences and source-bound review. No credential storage or API calls."""
import json, os, tempfile, hashlib
from pathlib import Path
from .workspace_paths import same_existing_file

DEFAULT_MODEL='gpt-6-astra'
DEFAULT_EFFORT='high'

def read(path):
    try:
        value=json.loads(Path(path).read_text(encoding='utf-8'))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}

def write(path,value):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.hf14_')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    finally:Path(tmp).unlink(missing_ok=True)

def muse_scope(url,token):
    if url.strip().rstrip('/')!='http://127.0.0.1:18610' or not token.strip():return ''
    return hashlib.sha256(('HF14-consent:'+token.strip()).encode()).hexdigest()

def restore_muse(prefs,url,token):
    scope=muse_scope(url,token)
    if not scope or prefs.get('scope')!=scope:return False,False
    return prefs.get('confirmed') is True,prefs.get('reference') is True

def screenplay(store,pid,proposal):
    row=store.one('SELECT data,status FROM proposals WHERE project_id=? AND id=?',(pid,proposal))
    if not row:raise ValueError('Không tìm thấy kịch bản')
    src=json.loads(row['data']).get('_production_source') or {}
    root=Path(src.get('staging_dir') or '').resolve();allowed=(store.path.parent/'packages'/'incoming'/pid).resolve()
    doc=(root/'script/screenplay.md').resolve()
    if allowed not in root.parents or root not in doc.parents or not doc.is_file() or doc.stat().st_size>3*1024*1024:raise ValueError('Không có tài liệu kịch bản gốc trong workspace; mở kỹ thuật nâng cao để kiểm tra.')
    raw=doc.read_bytes()
    return raw.decode('utf-8'),hashlib.sha256(raw).hexdigest(),row['status']

def script_approval(store,pid):
    rows=[r for r in store.proposals(pid) if r['status']=='APPLIED']
    if not rows:return False
    try:
        _,digest,_=screenplay(store,pid,rows[0]['id'])
        rec=read(store.path.parent/'hf14'/pid/'script_review.json')
        return rec=={'proposal':rows[0]['id'],'sha256':digest}
    except (OSError,ValueError,KeyError):return False

def sheet_prompt(role,prompt,source=None):
    # An authored sheet already specifies its artistic composition. Local
    # validation does not invent poses, expressions, counts or locations.
    if source=='GPT':return prompt
    rules={
      'pro_character_expression':'OUTPUT FORMAT IS MANDATORY: one 2-row by 3-column contact sheet, exactly SIX separate head-and-shoulders panels. Top row neutral, happy, sad; bottom row angry, afraid, surprised. Each panel must visibly differ in expression; same character, crop and neutral background. Do not return one portrait or a cinematic scene.',
      'pro_character_turnaround':'OUTPUT FORMAT: exactly five separated full-body views, front, left, right, rear, three-quarter. No duplicate angles; keep patch and accessories on the correct anatomical side.',
      'pro_environment_views':'OUTPUT FORMAT: exactly four separate panels of the same location with spatially distinct viewpoints; preserve fixed landmarks.',
      'pro_environment_layout':'OUTPUT FORMAT: readable elevated isometric cutaway spatial reference showing the spatial relationships between existing fixed landmarks of the referenced location. Not an eye-level beauty shot.'}
    return prompt+('\n\n'+rules[role] if role in rules else '')

def draft_versions(home,pid,episode):
    """List local draft metadata only, rehash on explicit playback. Never promote to final."""
    base=(Path(home)/'hf12'/pid/'drafts'/episode).resolve();out=[]
    if not base.is_dir():return out
    for d in sorted(base.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
        if not d.is_dir() or base not in d.resolve().parents:continue
        r=read(d/'draft.json')
        if r.get('project_id')!=pid or r.get('episode')!=episode or r.get('schema')!='HF12_DRAFT_V1':continue
        picture=(d/'picture.mp4').resolve()
        if d.resolve() not in picture.parents or not picture.is_file() or not same_existing_file(r.get('picture'),picture):continue
        out.append({'path':str(picture),'sha256':r.get('sha256'),'label':'Bản dựng '+d.name[:8],'revision':r.get('revision'),'duration_ms':r.get('duration_ms')})
        for f in sorted(d.glob('music_*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
            m=read(f);mp=f.with_suffix('.mp4').resolve()
            if d.resolve() not in mp.parents or not mp.is_file() or not same_existing_file(m.get('path'),mp) or m.get('picture_sha256')!=r.get('sha256'):continue
            out.append({'path':str(mp),'sha256':m.get('sha256'),'label':'Phối nhạc '+mp.stem,'revision':r.get('revision'),'duration_ms':m.get('duration_ms')})
    return out
