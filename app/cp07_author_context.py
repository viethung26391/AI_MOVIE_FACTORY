"""Stage-specific screenplay author context. Never mutates a request or resubmits.

Only the new Markdown author payload is projected. The original request and
full Skill Capsule remain available to the downstream production compiler.
"""
from copy import deepcopy
import json

VERSION='CP07_AUTHOR_CONTEXT_V1'
RULE='context/hf16_rule_bundle.json'
LEGACY_AUTHORITY='GPT is final creative authority, Muse advice is not approval or capability evidence.'
AUTHOR_AUTHORITY='Muse is the selected creative authority for this Markdown draft. Draft delivery is not approval or capability evidence.'
DEFER_TASK=('dialogue_review_schema_note',)
DEFER_REQUIREMENTS=('master_lock_rule','package_schema_version','production_package_must_include_real_images','production_modes','scene_gates')

def strict_json(text):
    def pairs(items):
        obj={}
        for k,v in items:
            if k in obj:raise ValueError('duplicate JSON key')
            obj[k]=v
        return obj
    def invalid(_):raise ValueError('nonfinite JSON')
    return json.loads(text,object_pairs_hook=pairs,parse_constant=invalid)

def same_document(text,value):
    if not isinstance(text,str):return False
    try:
        return json.dumps(strict_json(text),sort_keys=True,ensure_ascii=False,allow_nan=False)==json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False)
    except (ValueError,TypeError):return False

def project_author(context,rules):
    if not isinstance(context,dict) or 'author_stage' in context:raise ValueError('AUTHOR_CONTEXT_INVALID')
    out=deepcopy(context)
    stage={'schema':VERSION,'authority':'MUSE','delivery':'MARKDOWN_DRAFT_NOT_APPROVED',
           'deferred_to_production':[],'equivalent_documents':{},
           'note':'Only the screenplay draft is requested here. The complete original production contract remains in the Tool for subsequent stages. Preserve all user locks, facts, scope, identities and creative requirements.'}
    task=out.get('task_contract')
    if isinstance(task,dict):
        if task.get('task_type')=='PRODUCTION_PACKAGE':
            task['task_type']='SCREENPLAY_MARKDOWN'
        authority=task.get('creative_authority_v326')
        if isinstance(authority,str):
            task['creative_authority_v326']=authority.replace(LEGACY_AUTHORITY,AUTHOR_AUTHORITY)
        for k in DEFER_TASK:
            if k in task:
                del task[k];stage['deferred_to_production'].append('task_contract.'+k)
        req=task.get('requirements')
        if isinstance(req,dict):
            for k in DEFER_REQUIREMENTS:
                if k in req:
                    del req[k];stage['deferred_to_production'].append('task_contract.requirements.'+k)
        duration=task.get('hf12_duration_contract')
        if isinstance(duration,dict) and isinstance(duration.get('instruction'),str):
            duration['instruction']=duration['instruction'].replace('Include concise story bible, continuity and music plan in existing workflow documents. No extra files outside the existing schema.','Include concise story bible, continuity and music plan in the Markdown draft. Deliver only the requested Markdown document.')
    docs=out.get('request_documents')
    if isinstance(docs,dict):
        for name,value,alias in ((RULE,rules,'curated_rules'),('context/project.json',out.get('project'),'input.project'),('context/scenes.json',out.get('existing_scenes'),'input.existing_scenes')):
            if same_document(docs.get(name),value):
                del docs[name];stage['equivalent_documents'][name]=alias
    out['author_stage']=stage
    return out
