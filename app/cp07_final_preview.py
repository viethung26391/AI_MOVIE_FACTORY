"""Final mixed INTERNAL preview, not a release authorization.

Uses exact CP06 picture and mix, existing conditional Muse review, and
source-aligned sidecars. Manifest is immutable for a given artifact/config.
No replacement EDL, no promotion into approved R8 output registry.
"""
from pathlib import Path
from fractions import Fraction
from filelock import FileLock
from . import gpt_gateway_link as link,hf15_auto as auto
from . import media
from .cp07_unified_router import RouteError,digest,require_id
from .cp07_cp06_review import frame_ranges,map_notes

def need(ok,code):
    if not ok:raise RouteError(code)

def check_file(item,root=None):
    p=Path(item['path']).resolve()
    need((root is None or root in p.parents) and p.is_file() and
         link.SHA.fullmatch(item['sha256']) and media.file_sha256(p)==item['sha256'],'CP07_FINAL_ARTIFACT_HASH')
    return p

def technical_match(picture,path):
    original=media.probe_media(picture);m=media.probe_media(path)
    counts=auto.frame_count(picture);other=auto.frame_count(path)
    need(int(counts['nb_read_frames'])>0 and counts['nb_read_frames']==other['nb_read_frames'] and
         Fraction(counts['avg_frame_rate'])==Fraction(other['avg_frame_rate']) and
         (original['width'],original['height'])==(m['width'],m['height']) and m['has_audio'] and
         abs(original['duration_seconds']-m['duration_seconds'])<=.12,'CP07_FINAL_TIMELINE_MISMATCH')
    return {'frames':int(other['nb_read_frames']),'fps':other['avg_frame_rate'],
            'duration_ms':round(m['duration_seconds']*1000),'has_audio':True}

def subtitle_entries(rec):
    out={}
    for lang,v in rec.get('subtitles',{}).items():
        need(lang in ('vi','en'),'CP07_FINAL_SUBTITLE_LANGUAGE')
        p=check_file(v)
        need(p.suffix.lower()=='.srt','CP07_FINAL_SUBTITLE_FORMAT')
        entry={'path':str(p),'sha256':v['sha256'],'formats':{}}
        for ext,item in v.get('formats',{}).items():
            need(ext in ('ass','vtt'),'CP07_FINAL_SUBTITLE_FORMAT')
            q=check_file(item)
            need(q.suffix.lower()=='.'+ext,'CP07_FINAL_SUBTITLE_FORMAT')
            entry['formats'][ext]={'path':str(q),'sha256':item['sha256']}
        out[lang]=entry
    return out

def manifest_root(home,pid,ep,rec,mix):
    return Path(home).resolve()/'hf16'/require_id(pid)/'final_internal_preview'/require_id(ep)/str(rec['revision'])/mix['sha256']

def validate_mix(home,pid,rec,mix,cue):
    need(rec.get('editorial_engine')=='SCRIPT_FIRST_FINAL_EDITOR_V1' and rec.get('project_id')==pid and
         rec.get('cp07_post_review',{}).get('picture_sha256')==rec['sha256'] and
         mix.get('picture_sha256')==rec['sha256'] and cue.get('rights_scope')=='INTERNAL_PREVIEW_ONLY',
         'CP07_FINAL_PREVIEW_IDENTITY')
    picture=check_file({'path':rec['picture'],'sha256':rec['sha256']})
    root=Path(home).resolve()/'hf16'/pid/'post_pilot'/rec['sha256']
    path=check_file(mix,root)
    need(path!=picture and path.suffix.lower()=='.mp4','CP07_FINAL_MIX_PATH')
    check_file({'path':cue['path'],'sha256':cue['music_sha256']},root)
    return picture,path

def load_verified(home,pid,ep,rec,mix,cue,burn):
    picture,path=validate_mix(home,pid,rec,mix,cue)
    root=manifest_root(home,pid,ep,rec,mix);p=root/'preview.json'
    if not p.is_file():return None
    obj=link.load(p);body={k:v for k,v in obj.items() if k!='manifest_sha256'}
    need(obj.get('schema')=='CP07_FINAL_INTERNAL_PREVIEW_V1' and digest(body)==obj.get('manifest_sha256') and
         obj['project_id']==pid and obj['episode']==ep and obj['revision']==rec['revision'] and
         obj['picture_sha256']==rec['sha256'] and obj['mix']==mix and
         obj['cue']==cue and obj['subtitles']==subtitle_entries(rec) and
         obj['burn_setting']==burn and obj['approval']=='NOT_GRANTED' and
         obj['rights']=='INTERNAL_PREVIEW_ONLY','CP07_FINAL_MANIFEST_MISMATCH')
    for lang,item in obj['burned_subtitles'].items():
        need(lang in obj['subtitles'] and item['subtitle_sha256']==obj['subtitles'][lang]['sha256'] and
             item['mix_sha256']==mix['sha256'],'CP07_FINAL_BURN_IDENTITY')
        check_file(item,path.parent)
    return obj

def finalize(home,pid,ep,rec,mix,cue,client,muse,inv,*,burn=False,notify=lambda _:None,stop=None):
    need(client.home==Path(home).resolve() and client.pid==pid and client.internal_preview,'CP07_FINAL_RUNTIME_SCOPE')
    need(type(burn) is bool and rec.get('episode')==ep and inv['project_id']==pid and
         inv['episode']==ep and inv['revision']==rec['revision'],'CP07_FINAL_SCOPE')
    picture,path=validate_mix(home,pid,rec,mix,cue)
    ranges=frame_ranges(rec,inv)
    root=manifest_root(home,pid,ep,rec,mix);root.mkdir(parents=True,exist_ok=True)
    with FileLock(str(root/'final.lock'),timeout=0):
        if stop is not None and stop.is_set():raise RouteError('SAFE_STOP')
        cached=load_verified(home,pid,ep,rec,mix,cue,burn)
        if cached is not None:
            need(cached['policy']==client.policy,'CP07_FINAL_POLICY_CHANGED')
            return cached
        tech=technical_match(picture,path);subs=subtitle_entries(rec)
        identity={'picture_sha256':rec['sha256'],'mix_sha256':mix['sha256'],
                  'project_id':pid,'episode':ep,'revision':rec['revision'],'policy':client.policy,
                  'subtitles':subs,'burn':burn,'ranges_sha256':digest(ranges),'cue':cue}
        marker=root/'owner.json'
        if marker.exists():need(link.load(marker)==identity,'CP07_FINAL_OWNER_CHANGED')
        else:link.save(marker,identity)
        notes=[];warnings=list(rec.get('warnings',[]));status='NOT_COMPLETED'
        report=None
        try:
            notify('Muse · QC bản phim đã phối nhạc')
            context={'project_id':pid,'episode':ep,'revision':rec['revision'],'source_picture_sha256':rec['sha256'],
                     'mix_sha256':mix['sha256'],'mix_signal':auto.loudness(path),
                     'prior_picture_qc':rec.get('muse_review',{}),'rights':'INTERNAL_PREVIEW_ONLY'}
            folder=Path(home).resolve()/'hf16'/pid/'post_review_pilot'/'FINAL_REVIEW'/mix['sha256']
            muse.notify=notify
            observed,advice=auto.review_video(muse,client,str(path),context,folder,'FINAL_REVIEW')
            report=link.load(folder/'review.json')
            need(report['picture_sha256']==mix['sha256'] and report['muse']==observed and report['advisory']==advice,'CP07_FINAL_REVIEW_IDENTITY')
            notes=map_notes(observed['issues'],ranges,report['duration_ms'],'MUSE_FINAL_MIX')
            notes+=map_notes(advice['notes'],ranges,report['duration_ms'],advice.get('provider') or 'TEXT_ADVISORY')
            status='PASS' if observed['status']=='PASS' and not notes else 'PASS_WITH_NOTE'
        except Exception as ex:
            if stop is not None and stop.is_set():raise
            validate_mix(home,pid,rec,mix,cue)
            warnings.append('QC bản phối chưa hoàn tất: '+type(ex).__name__)
        burned={}
        if burn:
            for lang,item in subs.items():
                if stop is not None and stop.is_set():raise RouteError('SAFE_STOP')
                try:
                    notify('FFmpeg · gắn phụ đề '+lang.upper()+' vào bản phối')
                    dest=media.burn_subtitles(path,item['path'],lang)
                    technical_match(picture,dest)
                    burned[lang]={'path':str(dest),'sha256':media.file_sha256(dest),
                                  'mix_sha256':mix['sha256'],'subtitle_sha256':item['sha256']}
                except Exception as ex:
                    warnings.append('Bản phối chưa gắn được phụ đề '+lang+': '+type(ex).__name__)
        if stop is not None and stop.is_set():raise RouteError('SAFE_STOP')
        validate_mix(home,pid,rec,mix,cue)
        need(subtitle_entries(rec)==subs,'CP07_FINAL_SUBTITLE_CHANGED')
        for item in burned.values():check_file(item,path.parent)
        body={'schema':'CP07_FINAL_INTERNAL_PREVIEW_V1','project_id':pid,'episode':ep,
              'revision':rec['revision'],'picture_sha256':rec['sha256'],'mix':mix,'cue':cue,'policy':client.policy,
              'technical_qc':tech,'final_qc':status,'review':report,'notes':notes,'subtitles':subs,
              'burn_setting':burn,'burned_subtitles':burned,'warnings':warnings,
              'state':'INTERNAL_PREVIEW_READY' if status=='PASS' and not warnings and not notes else 'INTERNAL_PREVIEW_WITH_NOTES',
              'approval':'NOT_GRANTED','rights':'INTERNAL_PREVIEW_ONLY'}
        obj=dict(body,manifest_sha256=digest(body));link.save(root/'preview.json',obj)
        return obj

def current_mix(home,pid,rec):
    ref=Path(home)/'hf16'/pid/'post_pilot'/rec['sha256']/'mix_ref.json'
    need(ref.is_file(),'CP07_FINAL_MIX_REQUIRED')
    saved=link.load(ref)
    validate_mix(home,pid,rec,saved['result'],saved['cue'])
    return saved['result'],saved['cue']

def current_preview(store,pid,ep,rec):
    from .hf16_fix01j import root,settings
    home=store.path.parent;revision=store.project(pid)['revision']
    saved=link.load(root(home,pid)/'edit'/ep/str(revision)/'draft_ref.json')
    need(saved==rec and rec['revision']==revision,'CP07_FINAL_CURRENT_DRAFT_REQUIRED')
    mix,cue=current_mix(home,pid,rec)
    return load_verified(home,pid,ep,rec,mix,cue,settings(home,pid)['burn_subtitles'])

def finalize_current(store,pid,ep,runtime,rec,notify=lambda _:None,*,stop=None):
    from .cp07_studio_candidate import authorize_production
    from .hf16_fix01j import root,settings
    from .hf12_director import inventory
    rt=authorize_production(store,pid,runtime,'film')
    home=store.path.parent;revision=store.project(pid)['revision']
    saved=link.load(root(home,pid)/'edit'/ep/str(revision)/'draft_ref.json')
    need(saved==rec and rec['revision']==revision,'CP07_FINAL_CURRENT_DRAFT_REQUIRED')
    mix,cue=current_mix(home,pid,rec)
    inv=inventory(store,pid,ep,editorial=True)
    muse=auto.MuseTransport(rt.muse_transport.client.fork(),scope=pid+'/'+ep+'/CP07_FINAL_MIX',stop=stop)
    try:return finalize(home,pid,ep,rec,mix,cue,rt.post(internal_preview=True),muse,inv,
                         burn=settings(home,pid)['burn_subtitles'],notify=notify,stop=stop)
    finally:muse.client.session.close()
