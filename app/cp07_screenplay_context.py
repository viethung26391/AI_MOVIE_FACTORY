"""Versioned semantic deduplication of new Muse-only draft contexts.

No creative edits, truncation, retries, network or provider switching. Only
known, exactly equal JSON values can share a reference. Original ZIP is retained.
"""
from copy import deepcopy
import json
from .hf15_auto import canonical,hash_obj
from .hf16_muse_contract import build
from . import hf16_rules
from .cp07_unified_router import RouteError

VERSION='CP07_MUSE_DRAFT_DEDUP_V1'
KEY='context_aliases_v1'
DOCS={'context/project.json':'project','context/scenes.json':'existing_scenes'}
RULE='context/hf16_rule_bundle.json'
FIELDS=('title','mode','idea')

def strict_json(text):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('duplicate key')
            d[k]=v
        return d
    def invalid(v):raise ValueError('nonfinite')
    return json.loads(text,object_pairs_hook=pairs,parse_constant=invalid)

def equivalent(a,b):return canonical(a)==canonical(b)

def restore(ctx,rules):
    """Reconstruct all semantic JSON values; original document formatting is not reproduced."""
    out=deepcopy(ctx)
    aliases=out.pop(KEY,None)
    if aliases is None:return out
    if aliases.get('version')!=VERSION:raise RouteError('DRAFT_CONTEXT_ALIAS_VERSION')
    docs=out.get('request_documents')
    # Project-field aliases do not require any document container. Preserve
    # missing, empty and non-mapping document values exactly unless a document
    # alias actually needs reconstruction. Never create an artificial field.
    if (aliases['documents'] or aliases['rule_list']) and not isinstance(docs,dict):
        raise RouteError('DRAFT_CONTEXT_ALIAS_DOCUMENT_CONTAINER')
    for field in aliases['project_fields']:
        if field not in FIELDS or field in out:raise RouteError('DRAFT_CONTEXT_ALIAS_FIELD')
        out[field]=deepcopy(out['project'][field])
    for name,field in aliases['documents'].items():
        if DOCS.get(name)!=field or name in docs:raise RouteError('DRAFT_CONTEXT_ALIAS_DOCUMENT')
        docs[name]=canonical(out[field])
    if aliases['rule_list']:
        if aliases['rule_list_sha256']!=hash_obj(rules):raise RouteError('DRAFT_CONTEXT_RULE_HASH')
        d=strict_json(docs[RULE])
        if 'rules' in d:raise RouteError('DRAFT_CONTEXT_RULE_ALIAS')
        d['rules']=deepcopy(rules)
        docs[RULE]=canonical(d)
    return out

def compact(ctx,instruction):
    if not isinstance(ctx,dict) or KEY in ctx:raise RouteError('DRAFT_CONTEXT_INPUT_INVALID')
    original=deepcopy(ctx)
    out=deepcopy(ctx)
    docs=out.get('request_documents')
    rules=hf16_rules.route('SCREENPLAY')['rules']
    alias={'version':VERSION,'project_fields':[],'documents':{},'rule_list':False,
           'rule_list_sha256':None,
           'meaning':'Equivalent JSON aliases: project_fields refer to input.project; documents map to input fields; if rule_list is true, the rule bundle document uses the complete outer TASK DATA.rules list. All original constraints remain applicable.'}
    if isinstance(docs,dict):
        for name,field in DOCS.items():
            if not isinstance(docs.get(name),str) or field not in out:continue
            try:equal=equivalent(strict_json(docs[name]),out[field])
            except (ValueError,TypeError):equal=False
            if equal:
                del docs[name]
                alias['documents'][name]=field
        if isinstance(docs.get(RULE),str):
            try:d=strict_json(docs[RULE])
            except (ValueError,TypeError):d=None
            if isinstance(d,dict) and 'rules' in d and equivalent(d['rules'],rules):
                del d['rules']
                docs[RULE]=canonical(d)
                alias.update(rule_list=True,rule_list_sha256=hash_obj(rules))
    project=out.get('project')
    if isinstance(project,dict):
        for field in FIELDS:
            if field in out and field in project and equivalent(out[field],project[field]):
                del out[field]
                alias['project_fields'].append(field)
    changed=bool(alias['project_fields'] or alias['documents'] or alias['rule_list'])
    before=len(build('SCREENPLAY',original,instruction)[0].encode())
    if changed:
        out[KEY]=alias
        reconstructed=restore(out,rules)
        # All unchanged values must match exactly; only known equivalent JSON
        # documents may differ in whitespace or object key ordering.
        check=deepcopy(original)
        for name in list(alias['documents'])+([RULE] if alias['rule_list'] else []):
            check['request_documents'][name]=canonical(strict_json(check['request_documents'][name]))
        if not equivalent(reconstructed,check):raise RouteError('DRAFT_CONTEXT_NOT_EQUIVALENT')
        after=len(build('SCREENPLAY',out,instruction)[0].encode())
        if after>=before:out=original;changed=False
    if not changed:after=before
    report={'schema':VERSION,'original_context_sha256':hash_obj(original),
            'delivered_context_sha256':hash_obj(out),'instruction_sha256':hash_obj(instruction),
            'rules_sha256':hash_obj(rules),'before_prompt_bytes':before,'after_prompt_bytes':after,
            'saved_bytes':before-after,'semantic_equivalence_verified':True,
            'deduplicated_documents':sorted(alias['documents']) if changed else [],
            'deduplicated_project_fields':alias['project_fields'] if changed else [],
            'deduplicated_rule_list':bool(changed and alias['rule_list']),
            'skill_document_unchanged':True,'network_requests':0}
    return out,report
