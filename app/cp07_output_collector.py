"""CP07 SMART OUTPUT COLLECTOR V1: local, provider-neutral TEXT artifacts.

The unified router's verified JSON result remains authoritative. A generated
Markdown document is a reading copy, not a second creative answer or approval.
No provider invocation, attachment fetch, media processing or creative repair.
"""
import argparse
import json
import logging
import sys
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id

VERSION='CP07_OUTPUT_ARTIFACTS_V1'
PROVIDERS={'GPT','CLAUDE','GEMINI','MUSE'}
DRAFT_FIELDS=('story','world','characters','environments','props','voices','sound')
PACKAGE_MD={'script/screenplay.md':'screenplay.md','script/story_bible.md':'story_bible.md',
            'script/continuity.md':'continuity.md','script/audio_plan.md':'audio_plan.md'}

def contract(task):
    """Existing production inputs still require JSON. Markdown is a local view."""
    return {'task':task,'wire_format':'MARKDOWN' if task=='SCREENPLAY_MARKDOWN' else 'JSON_OBJECT','local_json':True,
            'local_markdown':task in ('SCREENPLAY','SCREENPLAY_PACKAGE'),
            'authority':'DELIVERY_ONLY_NOT_CREATIVE_APPROVAL'}

def projections(task,value):
    files={}
    status='JSON_OBJECT_RECEIVED'
    if task=='SCREENPLAY_MARKDOWN':
        # The original .md and authenticated receipt are in native_text_v1.
        # This JSON is only their source manifest, not the creative document.
        return files,'MARKDOWN_RECEIPT_METADATA_ONLY'
    if task=='SCREENPLAY':
        from .hf16_collaboration import validate_draft
        try:validate_draft(value)
        except ValueError:return files,'DRAFT_SCHEMA_REVIEW_REQUIRED'
        out=['# Screenplay draft — AI content, not approved','']
        for field in DRAFT_FIELDS:
            out.extend(['## '+field.title(),'',value['overview'][field],''])
        for scene in value['scenes']:
            out.extend(['## Scene '+scene['id'],'','Priority: '+('true' if scene['priority'] else 'false'),'',
                        '### Script','',scene['script'],'','### Continuity','',scene['continuity'],''])
        files['screenplay_draft.md']='\n'.join(out).encode('utf-8')
        status='DRAFT_SCHEMA_VALID_NOT_APPROVED'
    elif task=='SCREENPLAY_PACKAGE':
        # Only fixed known paths. Preserve returned Markdown bytes exactly.
        # The V8.6 compiler and import/fact gates remain the authority.
        source=value.get('files')
        if not isinstance(source,dict):return files,'PACKAGE_REVIEW_REQUIRED'
        for source_name,target in PACKAGE_MD.items():
            v=source.get(source_name)
            if isinstance(v,str) and v.strip():files[target]=v.encode('utf-8')
        status='PACKAGE_PREVIEW_NOT_VALIDATED'
    return files,status

def checked_path(path):
    if path.is_symlink():raise RouteError('OUTPUT_SYMLINK_REJECTED')
    if path.exists() and not path.is_file():raise RouteError('OUTPUT_FILE_INVALID')
    return path

def exact_write(path,raw):
    checked_path(path)
    if path.exists():
        if path.read_bytes()!=raw:raise RouteError('OUTPUT_ARTIFACT_CHANGED')
    else:link.atomic(path,raw)

def publish(root,pid,task_id,receipt):
    """Caller holds the existing router task lock. No mutation of source receipt."""
    root=Path(root);pid=require_id(pid);task_id=require_id(task_id)
    if (root.name!='unified_text_v1' or root.parent.name!=pid or root.parent.parent.name!='hf16'
        or root.resolve()!=root.absolute()):
        raise RouteError('OUTPUT_SCOPE_INVALID')
    if (receipt.get('schema')!='CP07_UNIFIED_TEXT_V1' or receipt.get('task_id')!=task_id
        or receipt.get('state')!='COMPLETED' or receipt.get('provider') not in PROVIDERS):
        raise RouteError('OUTPUT_COMPLETED_RECEIPT_REQUIRED')
    plan=receipt.get('plan')
    if not isinstance(plan,dict) or plan.get('kind')!='TEXT' or receipt['provider'] not in plan.get('order',[]):
        raise RouteError('OUTPUT_PLAN_INVALID')
    task=require_id(plan['task'])
    if link.load(checked_path(root/(task_id+'.json')))!=receipt:
        raise RouteError('OUTPUT_RECEIPT_CHANGED')
    raw=checked_path(root/(task_id+'.result.json')).read_bytes()
    value=json.loads(raw)
    if not isinstance(value,dict) or digest(value)!=receipt.get('result_sha256'):
        raise RouteError('OUTPUT_RESULT_HASH_MISMATCH')
    md,status=projections(task,value)
    files={'result.json':raw,**md}
    dest=root.parent/'output_artifacts_v1'/task_id
    if dest.resolve()!=dest.absolute():raise RouteError('OUTPUT_SCOPE_INVALID')
    manifest={'schema':VERSION,'project_id':pid,'task_id':task_id,'provider':receipt['provider'],
              'task':task,'source_result_sha256':receipt['result_sha256'],
              'source_identity':receipt['identity'],'contract':contract(task),
              'validation_state':status,'production_approved':False,
              'files':{name:{'sha256':link.sha(data),'bytes':len(data)} for name,data in sorted(files.items())}}
    manifest_raw=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8')
    # Check all existing files before publishing any missing artifact. Manifest
    # is written last; interrupted exact writes can be completed without AI.
    for name,data in {**files,'manifest.json':manifest_raw}.items():
        path=checked_path(dest/name)
        if path.exists() and path.read_bytes()!=data:raise RouteError('OUTPUT_ARTIFACT_CHANGED')
    for name,data in files.items():exact_write(dest/name,data)
    exact_write(dest/'manifest.json',manifest_raw)
    return manifest

def publish_safe(root,pid,task_id,receipt):
    try:return publish(root,pid,task_id,receipt)
    except Exception as ex:
        # No raw provider data, paths or credentials in the warning.
        logging.getLogger(__name__).warning('CP07_OUTPUT_COLLECTION_PENDING %s',type(ex).__name__)
        return None

def recover_project(home,pid):
    pid=require_id(pid)
    root=Path(home).resolve()/'hf16'/pid/'unified_text_v1'
    if root.resolve()!=root.absolute():raise RouteError('OUTPUT_SCOPE_INVALID')
    collected=0;skipped=0;failed=0
    for path in sorted(root.glob('*.json')):
        if path.name.endswith('.result.json'):continue
        try:
            tid=require_id(path.stem)
            with FileLock(str(path)+'.lock',timeout=0):
                rec=link.load(checked_path(path))
                if rec.get('state')!='COMPLETED':skipped+=1;continue
                publish(root,pid,tid,rec);collected+=1
        except Exception:failed+=1
    return {'schema':VERSION,'project_id':pid,'collected':collected,'skipped_not_completed':skipped,
            'collection_errors':failed,'network_requests':0,'paid_jobs_submitted':0}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-home',required=True,type=Path)
    parser.add_argument('--project',required=True)
    a=parser.parse_args(argv)
    try:r=recover_project(a.data_home,a.project)
    except Exception:
        print('CP07_OUTPUT_COLLECTION_FAILED',file=sys.stderr);return 2
    print(json.dumps(r,indent=2))
    return 1 if r['collection_errors'] else 0

if __name__=='__main__':raise SystemExit(main())


# Film projection: use existing CP06 and final-mix receipts, no new render or
# approval. Separate an objectively playable artifact from creative acceptance.
def film_delivery(home,pid,ep,revision,rec,*,music_requested=False,burn=False):
    from . import media
    from .cp07_final_preview import current_mix,load_verified,technical_match
    home=Path(home).resolve();pid=require_id(pid);ep=require_id(ep)
    if type(revision) is not int or revision<0:raise RouteError('FILM_DELIVERY_REVISION')
    ref=home/'fix01j'/pid/'edit'/ep/str(revision)/'draft_ref.json'
    if ref.resolve()!=ref or not ref.is_file() or link.load(ref)!=rec:
        raise RouteError('FILM_DELIVERY_DRAFT_CHANGED')
    if (rec.get('project_id'),rec.get('episode'),rec.get('revision'))!=(pid,ep,revision):
        raise RouteError('FILM_DELIVERY_IDENTITY')
    if rec.get('editorial_engine')!='SCRIPT_FIRST_FINAL_EDITOR_V1':
        raise RouteError('FILM_DELIVERY_SCRIPT_FIRST_REQUIRED')
    picture_root=home/'hf12'/pid/'drafts'/ep
    def checked(item,root,ext):
        path=Path(item['path'])
        if not path.is_absolute() or path.resolve()!=path or root not in path.parents or path.suffix.lower()!=ext or not path.is_file():
            raise RouteError('FILM_DELIVERY_ARTIFACT_SCOPE')
        if not isinstance(item.get('sha256'),str) or media.file_sha256(path)!=item['sha256']:
            raise RouteError('FILM_DELIVERY_ARTIFACT_HASH')
        return {'path':str(path),'sha256':item['sha256']}
    picture=checked({'path':rec['picture'],'sha256':rec['sha256']},picture_root,'.mp4')
    meta=media.probe_media(picture['path'])
    ms=round(meta['duration_seconds']*1000)
    if ms<=0 or abs(ms-rec['duration_ms'])>120:raise RouteError('FILM_DELIVERY_DURATION')
    picture.update(kind='PICTURE_DRAFT',duration_ms=ms)
    primary=dict(picture);variants=[];subs={};notes=[]
    warnings=list(rec.get('warnings',[]))
    for lang,item in rec.get('subtitles',{}).items():
        if lang not in ('vi','en'):notes.append('SUBTITLE_LANGUAGE_UNVERIFIED');continue
        try:
            sub=checked(item,picture_root,'.srt');sub['formats']={}
            for ext,alt in item.get('formats',{}).items():
                if ext not in ('ass','vtt'):raise RouteError('FILM_DELIVERY_SUBTITLE_FORMAT')
                sub['formats'][ext]=checked(alt,picture_root,'.'+ext)
            subs[lang]=sub
        except (ValueError,KeyError,TypeError,OSError):notes.append('SUBTITLE_UNVERIFIED_'+lang.upper())
    if music_requested:
        try:
            mix,cue=current_mix(home,pid,rec)
            root=home/'hf16'/pid/'post_pilot'/rec['sha256']
            mixed=checked(mix,root,'.mp4')
            tech=technical_match(picture['path'],mixed['path'])
            mixed.update(kind='MIXED_INTERNAL_PREVIEW',duration_ms=tech['duration_ms'])
            primary=mixed;variants.append(picture)
            try:
                final=load_verified(home,pid,ep,rec,mix,cue,burn)
                if final is None:notes.append('FINAL_MIX_REVIEW_MISSING')
                else:
                    if final['state']!='INTERNAL_PREVIEW_READY':notes.append('FINAL_MIX_REVIEW_WITH_NOTES')
                    warnings.extend(final.get('warnings',[]))
                    for lang,item in final['burned_subtitles'].items():
                        variant=checked(item,root,'.mp4')
                        tech=technical_match(picture['path'],variant['path'])
                        variants.append(dict(variant,kind='MIXED_BURNED_'+lang.upper(),duration_ms=tech['duration_ms']))
                    if burn and any(lang not in final['burned_subtitles'] for lang in subs):notes.append('MIXED_BURNED_SUBTITLE_MISSING')
            except (ValueError,KeyError,TypeError,OSError,RuntimeError):
                notes.append('FINAL_MIX_REVIEW_UNVERIFIED')
        except (ValueError,KeyError,TypeError,OSError,RuntimeError):
            notes.append('MUSIC_MIX_UNAVAILABLE_KEEP_PICTURE')
    if primary['kind']=='PICTURE_DRAFT':
        for lang,item in rec.get('burned_subtitles',{}).items():
            try:
                if lang not in subs or item['subtitle_sha256']!=subs[lang]['sha256']:raise RouteError('FILM_DELIVERY_SUBTITLE_IDENTITY')
                variant=checked(item,picture_root,'.mp4')
                tech=technical_match(picture['path'],variant['path'])
                variants.append(dict(variant,kind='PICTURE_BURNED_'+lang.upper(),duration_ms=tech['duration_ms']))
            except (ValueError,KeyError,TypeError,OSError,RuntimeError):notes.append('BURNED_SUBTITLE_UNVERIFIED_'+str(lang))
        if burn and any(not any(v['kind']=='PICTURE_BURNED_'+lang.upper() for v in variants) for lang in subs):notes.append('PICTURE_BURNED_SUBTITLE_MISSING')
    if rec.get('completion')!='DRAFT_REVIEWED' or rec.get('muse_review',{}).get('status')!='PASS' or rec.get('muse_review',{}).get('issues'):
        notes.append('PICTURE_REVIEW_WITH_NOTES')
    if rec.get('cp07_post_review',{}).get('status')!='REVIEW_PASS':notes.append('POST_REVIEW_NOT_CLEAN_PASS')
    if rec.get('p1_notes'):notes.append('SHOT_NOTES_PRESENT')
    timing=rec.get('smart_duration_report')
    if timing and timing.get('status')=='OUTSIDE_RANGE':notes.append('SMART_DURATION_OUTSIDE_RANGE')
    body={'schema':'CP07_FILM_DELIVERY_V1','project_id':pid,'episode':ep,'revision':revision,
          'draft_sha256':digest(rec),'primary':primary,'variants':variants,'subtitles':subs,
          'timing':timing,'notes':list(dict.fromkeys(notes)),'warnings':list(dict.fromkeys(warnings)),
          'state':'INTERNAL_PREVIEW_WITH_NOTES' if notes or warnings else 'INTERNAL_PREVIEW_READY',
          'approval':'NOT_GRANTED','rights':'INTERNAL_PREVIEW_ONLY'}
    return dict(body,sha256=digest(body))


def current_preview_rows(home,pid,revision,episodes):
    """Lightweight list of current-revision CP06 candidates, not verification.
    Never hash or probe MP4 on the periodic GUI thread.
    """
    home=Path(home).resolve();pid=require_id(pid)
    if type(revision) is not int or revision<0:return []
    out=[]
    for ep in dict.fromkeys(episodes):
        ep=require_id(ep)
        ref=home/'fix01j'/pid/'edit'/ep/str(revision)/'draft_ref.json'
        try:
            if ref.resolve()!=ref or not ref.is_file() or not 0<ref.stat().st_size<=32_000_000:continue
            rec=link.load(ref)
            if (rec.get('project_id'),rec.get('episode'),rec.get('revision'))!=(pid,ep,revision) or rec.get('editorial_engine')!='SCRIPT_FIRST_FINAL_EDITOR_V1':continue
            p=Path(rec['picture'])
            if p.resolve()!=p or home/'hf12'/pid/'drafts'/ep not in p.parents or p.suffix.lower()!='.mp4' or not p.is_file():continue
            out.append({'episode':ep,'revision':revision,'path':str(p),'sha256':rec['sha256'],
                        'state':'CANDIDATE_VERIFY_ON_OPEN','has_notes':bool(rec.get('warnings') or rec.get('p1_notes') or rec.get('completion')!='DRAFT_REVIEWED')})
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    return out

def open_current_preview(store,home,pid,ep,revision,expected_sha):
    """Recheck current project and exact candidate before opening any file."""
    from .hf16_fix01j import settings
    home=Path(home).resolve();pid=require_id(pid);ep=require_id(ep)
    project=store.project(pid)
    if Path(store.path).resolve().parent!=home or not project:
        raise RouteError('FILM_DELIVERY_CURRENT_REVISION_CHANGED')
    if ep not in {s['episode_id'] for s in store.scenes(pid)}:raise RouteError('FILM_DELIVERY_EPISODE_SCOPE')
    if project['revision']!=revision:
        from .cp07_ufs_serial import read_receipt,verify_delivery
        from .cp07_studio_candidate import read_owner
        serial=read_receipt(home,pid,ep)
        if serial is None or serial['render_revision']!=revision or serial['draft_sha256']!=expected_sha:
            raise RouteError('FILM_DELIVERY_CURRENT_REVISION_CHANGED')
        return verify_delivery(store,home,pid,ep,read_owner(home,pid),serial)
    ref=home/'fix01j'/pid/'edit'/ep/str(revision)/'draft_ref.json'
    if ref.resolve()!=ref or not ref.is_file() or not 0<ref.stat().st_size<=32_000_000:raise RouteError('FILM_DELIVERY_DRAFT_CHANGED')
    rec=link.load(ref)
    if rec.get('sha256')!=expected_sha:raise RouteError('FILM_DELIVERY_DRAFT_CHANGED')
    cfg=settings(home,pid)
    mix_ref=home/'hf16'/pid/'post_pilot'/expected_sha/'mix_ref.json'
    if not isinstance(expected_sha,str) or not link.SHA.fullmatch(expected_sha):raise RouteError('FILM_DELIVERY_ARTIFACT_HASH')
    delivery=film_delivery(home,pid,ep,revision,rec,music_requested=cfg['cp07_auto_music_preview'] or mix_ref.is_file(),burn=cfg['burn_subtitles'])
    if store.project(pid)['revision']!=revision or link.load(ref)!=rec:raise RouteError('FILM_DELIVERY_DRAFT_CHANGED')
    return delivery
