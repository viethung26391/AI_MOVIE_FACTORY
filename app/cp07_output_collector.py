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
