"""UFS local publication derivatives from verified CP06 delivery; no uploads."""
import io
import os
import subprocess
from pathlib import Path
from PIL import Image, ImageOps, ImageDraw, ImageFont
from filelock import FileLock
from . import gpt_gateway_link as link, media
from .cp07_unified_router import RouteError, digest, require_id, UnifiedTextRouter

VERSION='UFS_PUBLICATION_V1'
TASK='UFS_PUBLICATION_COPY'
SIZES={'tiktok':(900,1200),'facebook':(900,1600),'youtube':(1280,720)}
COPY_FIELDS=('facebook_caption','tiktok_caption','youtube_title','youtube_description','premiere_caption','poster_hook')
INSTRUCTION=('Prepare non-spoiler publication copy from the actual approved episode script, not hypothetical scenes. '
             'Return exactly the six supplied copy fields as nonempty strings in the project language. '
             'Use truthful, restrained language, lowercase hashtags, no policy evasion, guarantees, fake credits or financial details in Facebook captions. '
             'Do not invent or include dates, times, channel names or scheduling promises; the Tool appends supplied values. '
             'Poster hook must be short, four to eight words. No upload or approval.')


def schedule_for(inputs,episode,episodes):
    raw=inputs.get('lich_chieu','')
    if not isinstance(raw,str):raise RouteError('UFS_PUBLICATION_SCHEDULE_TYPE')
    raw=raw.strip()
    if not raw:return None
    matches=[v.strip() for row in raw.splitlines() if '=' in row
             for k,v in [row.split('=',1)] if k.strip()==episode and v.strip()]
    if len(matches)>1:raise RouteError('UFS_PUBLICATION_SCHEDULE_AMBIGUOUS')
    if matches:return matches[0]
    if episodes==1 and '=' not in raw:return raw
    return None


def validate_copy(value):
    if not isinstance(value,dict) or set(value)!=set(COPY_FIELDS):raise RouteError('UFS_PUBLICATION_COPY_SCHEMA')
    if any(not isinstance(v,str) or not v.strip() or len(v)>4000 or '\x00' in v for v in value.values()):
        raise RouteError('UFS_PUBLICATION_COPY_FIELD')
    if not 4<=len(value['poster_hook'].split())<=8 or len(value['youtube_title'])>100:
        raise RouteError('UFS_PUBLICATION_COPY_LENGTH')
    return value


def source_path(delivery):
    p=Path(delivery['primary']['path'])
    if not p.is_absolute() or p.resolve()!=p or not p.is_file() or p.suffix.lower()!='.mp4':
        raise RouteError('UFS_PUBLICATION_SOURCE_SCOPE')
    if media.file_sha256(p)!=delivery['primary']['sha256']:raise RouteError('UFS_PUBLICATION_SOURCE_HASH')
    return p


def frame(p,ms):
    proc=subprocess.run([media._tool('ffmpeg'),'-v','error','-ss',str(ms/1000),'-i',str(p),
                         '-frames:v','1','-threads','1','-f','image2pipe','-vcodec','png','pipe:1'],
                        capture_output=True,timeout=90)
    if proc.returncode or not proc.stdout or len(proc.stdout)>40_000_000:raise RouteError('UFS_PUBLICATION_FRAME_FAILED')
    with Image.open(io.BytesIO(proc.stdout)) as image:return image.convert('RGB')


def fit(image,size):
    return ImageOps.pad(image,size,method=Image.Resampling.LANCZOS,color=(18,18,22))


def font(size):
    candidates=[Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'arial.ttf',
                Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
    for p in candidates:
        if p.is_file():return ImageFont.truetype(str(p),size)
    raise RouteError('UFS_PUBLICATION_FONT_REQUIRED')


def poster(image,title,episode,hook,schedule,channel):
    out=Image.new('RGB',(1080,1350),(18,18,22));out.paste(fit(image,(1080,860)),(0,0))
    draw=ImageDraw.Draw(out);y=875
    for value,sz in [(title,48),(episode,35),(hook,35),(schedule or 'LỊCH CHIẾU: CHƯA CUNG CẤP',30),(channel,28)]:
        if not value:continue
        f=font(sz);lines=[]
        for block in value.splitlines():
            row=''
            for word in block.split():
                proposed=(row+' '+word).strip()
                if row and draw.textlength(proposed,font=f)>1000:lines.append(row);row=word
                else:row=proposed
            if row:lines.append(row)
        for line in lines:
            if y+sz+10>1330 or draw.textlength(line,font=f)>1000:raise RouteError('UFS_PUBLICATION_POSTER_TEXT_OVERFLOW')
            draw.text((540,y),line,font=f,fill='white',anchor='mt');y+=sz+12
        y+=8
    return out


def png(image):
    b=io.BytesIO();image.save(b,format='PNG');return b.getvalue()


def exact_file(path,raw):
    if path.is_symlink():raise RouteError('UFS_PUBLICATION_FILE_SCOPE')
    if path.exists():
        if path.read_bytes()!=raw:raise RouteError('UFS_PUBLICATION_FILE_CHANGED')
    else:link.atomic(path,raw)


def write_assets(root,delivery,context,copy,*,visual=None):
    p=source_path(delivery);copy=validate_copy(copy)
    ms=delivery['primary']['duration_ms']
    if type(ms) is not int or ms<1:raise RouteError('UFS_PUBLICATION_DURATION')
    still=frame(p,visual['thumbnail_ms'] if visual is not None else ms//3)
    premiere=frame(p,visual['poster_ms'] if visual is not None else ms//2)
    files={name+'_thumbnail.png':png(fit(still,size)) for name,size in SIZES.items()}
    files['premiere_poster.png']=png(poster(premiere,context['title'],context['episode'],copy['poster_hook'],
                                           context['schedule'],context['channel']))
    suffix='\n\n'+context['title']+' · '+context['episode']
    if context['channel']:suffix+='\n'+context['channel']
    if context['schedule']:suffix+='\n'+context['schedule']
    for field in COPY_FIELDS[:-1]:
        text=copy[field]+(suffix if field=='premiere_caption' else '')
        files[field+'.txt']=text.encode('utf-8')
    source_path(delivery)
    for name,data in files.items():exact_file(root/name,data)
    return {name:{'path':str(root/name),'sha256':link.sha(data),'bytes':len(data)} for name,data in files.items()}


def finish(store,home,pid,ep,delivery,runtime,notify=lambda _:None,*,muse=None,stop=None):
    from .cp07_studio_candidate import read_owner, bound_runtime
    from .film_skill_recipe import stage_reference
    home=Path(home).resolve();pid=require_id(pid);ep=require_id(ep)
    owner=read_owner(home,pid)
    if owner.get('ufs_publication_version')!=VERSION:return None
    bound_runtime(home,pid,runtime)
    project=store.project(pid);rev=project['revision'];plan=owner['ufs_recipe_plan']
    if (delivery.get('project_id'),delivery.get('episode'),delivery.get('revision'))!=(pid,ep,rev) or delivery.get('sha256')!=digest({k:v for k,v in delivery.items() if k!='sha256'}):
        raise RouteError('UFS_PUBLICATION_DELIVERY_IDENTITY')
    if delivery.get('state') not in ('INTERNAL_PREVIEW_READY','INTERNAL_PREVIEW_WITH_NOTES'):raise RouteError('UFS_PUBLICATION_DELIVERY_REQUIRED')
    source_path(delivery)
    rows=[{'id':s['id'],'title':s['title'],'script':s['script']} for s in store.scenes(pid) if s['episode_id']==ep]
    if not rows:raise RouteError('UFS_PUBLICATION_SCRIPT_REQUIRED')
    inputs=plan['preview']['recipe_inputs'];channel=inputs.get('ten_kenh','') or ''
    if not isinstance(channel,str):raise RouteError('UFS_PUBLICATION_CHANNEL_TYPE')
    context={'title':project['title'],'episode':ep,'language':project['language'],'recipe_id':plan['recipe_id'],
             'recipe_plan_sha256':plan['sha256'],'delivery_sha256':delivery['sha256'],'scenes':rows,
             'guidance':stage_reference(plan,'publishing')['contract']['guidance_en'],
             'schedule':schedule_for(inputs,ep,project['episodes']),'channel':channel,'copy_fields':list(COPY_FIELDS)}
    if len(str(context).encode())>240000:raise RouteError('UFS_PUBLICATION_CONTEXT_LIMIT')
    root=home/'hf16'/pid/'ufs_publication'/ep/str(rev)
    if root.resolve()!=root.absolute():raise RouteError('UFS_PUBLICATION_PATH_SCOPE')
    root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/'publication.lock'),timeout=0):
        body={'schema':VERSION,'context':context,'owner_sha256':owner['sha256'],'delivery_sha256':delivery['sha256']}
        intent=dict(body,sha256=digest(body));p=root/'intent.json'
        if p.exists() and link.load(p)!=intent:raise RouteError('UFS_PUBLICATION_INTENT_CHANGED_NO_RESEND')
        if p.is_symlink():raise RouteError('UFS_PUBLICATION_PATH_SCOPE')
        if not p.exists():link.save(p,intent)
        def preflight():
            if stop is not None and stop.is_set():raise RouteError('UFS_PUBLICATION_SAFE_STOP')
            if store.project(pid)['revision']!=rev or read_owner(home,pid)!=owner:raise RouteError('UFS_PUBLICATION_OWNER_CHANGED')
            source_path(delivery)
        notify('UFS · tạo nội dung xuất bản từ tập đã dựng')
        policy=owner['policy'];core=UnifiedTextRouter(home,pid,runtime.endpoints)
        tid='UFS_PUB_'+intent['sha256']
        copy=core.run(tid,TASK,context,INSTRUCTION,mode=policy['mode'],enabled_providers=policy['enabled_providers'],priority=policy['priority'],preflight=preflight)
        preflight()
        from .cp07_ufs_visual import VERSION as VISUAL_VERSION,choose
        visual=choose(root,delivery,context,muse,stop) if owner.get('ufs_publication_visual_version')==VISUAL_VERSION else None
        preflight();files=write_assets(root,delivery,context,copy,visual=visual);preflight()
        body={'schema':VERSION,'intent_sha256':intent['sha256'],'source_delivery_sha256':delivery['sha256'],
              'copy_sha256':digest(copy),'task_id':tid,'files':files,'schedule':context['schedule'],
              'state':'PUBLICATION_DRAFT_REVIEW_REQUIRED' if context['schedule'] or plan['recipe_id'] not in ('LATMAT_VN','PHIMBO_VN') else 'PREMIERE_SCHEDULE_PENDING',
              'approval':'NOT_GRANTED','visual_review':'NOT_PERFORMED','uploaded':False}
        if visual is not None:body['visual_selection']=visual
        result=dict(body,sha256=digest(body));link.save(root/'manifest.json',result);return result


def verified_publication_folder(home,pid,ep,revision,delivery):
    """Only open a manifest bound to the exact current verified delivery."""
    home=Path(home).resolve();pid=require_id(pid);ep=require_id(ep)
    if type(revision) is not int or revision<0:raise RouteError('UFS_PUBLICATION_REVISION')
    if (delivery.get('project_id'),delivery.get('episode'),delivery.get('revision'))!=(pid,ep,revision):
        raise RouteError('UFS_PUBLICATION_DELIVERY_IDENTITY')
    root=home/'hf16'/pid/'ufs_publication'/ep/str(revision);path=root/'manifest.json'
    if root.resolve()!=root or path.is_symlink() or not path.is_file():
        raise RouteError('UFS_PUBLICATION_MANIFEST_REQUIRED')
    rec=link.load(path)
    if (rec.get('schema')!=VERSION or rec.get('source_delivery_sha256')!=delivery.get('sha256')
        or rec.get('sha256')!=digest({k:v for k,v in rec.items() if k!='sha256'})):
        raise RouteError('UFS_PUBLICATION_MANIFEST_CHANGED')
    files=rec.get('files',{})
    required={name+'_thumbnail.png' for name in SIZES}|{'premiere_poster.png'}|{k+'.txt' for k in COPY_FIELDS[:-1]}
    if set(files)!=required:raise RouteError('UFS_PUBLICATION_FILE_SET')
    for name,item in files.items():
        p=root/name
        if str(p)!=item.get('path') or p.is_symlink() or not p.is_file() or p.stat().st_size!=item.get('bytes') or media.file_sha256(p)!=item.get('sha256'):
            raise RouteError('UFS_PUBLICATION_FILE_CHANGED')
    return root


def verify_completion(home,pid,ep,revision,delivery,expected=None):
    """One final artifact gate for parallel, serial and whole-batch production.

    A publication draft with NOTES is valid; missing or changed files are not.
    This is technical completion only, never release or upload approval.
    """
    if (delivery.get('state') not in ('INTERNAL_PREVIEW_READY','INTERNAL_PREVIEW_WITH_NOTES')
        or delivery.get('sha256')!=digest({k:v for k,v in delivery.items() if k!='sha256'})):
        raise RouteError('UFS_PUBLICATION_DELIVERY_REQUIRED')
    source_path(delivery)
    root=verified_publication_folder(home,pid,ep,revision,delivery)
    rec=link.load(root/'manifest.json')
    if rec.get('approval')!='NOT_GRANTED' or rec.get('uploaded') is not False:
        raise RouteError('UFS_PUBLICATION_COMPLETION_SCOPE')
    if expected is not None and rec!=expected:
        raise RouteError('UFS_PUBLICATION_COMPLETION_CHANGED')
    if rec.get('state') not in ('PUBLICATION_DRAFT_REVIEW_REQUIRED','PREMIERE_SCHEDULE_PENDING'):
        raise RouteError('UFS_PUBLICATION_COMPLETION_STATE')
    return rec
