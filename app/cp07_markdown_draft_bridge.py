"""A3C2: source-bound, lossless mapping of a Markdown draft into HF16 draft fields.

The creative specialist supplies the mapping, scene IDs, and priority decisions.
Tool only copies source lines, checks coverage and identity, and invokes the
existing draft shape validator. No AI dispatch, approval, or project migration.
"""
from .cp07_creative_markdown import handoff
from .cp07_unified_router import RouteError,digest
from .hf16_collaboration import validate_draft,DRAFT_SCHEMA
from . import gpt_gateway_link as link

VERSION='CP07_MARKDOWN_DRAFT_MAP_V1'
FIELDS=('story','world','characters','environments','props','voices','sound')
MAX_LINES=12000
MAX_SCENES=1000

def source_context(req,receipt):
    raw,ctx=handoff(req,receipt)
    lines=ctx['creative_draft_markdown'].splitlines(keepends=True)
    if len(lines)>MAX_LINES:raise RouteError('DRAFT_MAP_SOURCE_SCOPE_LIMIT')
    return ctx,lines

def prepare_mapping_context(req,receipt):
    """No prompt or provider call. The full original text remains reference data."""
    ctx,lines=source_context(req,receipt)
    return {'schema':VERSION,'source_manifest':ctx['source_manifest'],
            'source_lines':[{'line':i+1,'text':s} for i,s in enumerate(lines)],
            'overview_fields':list(FIELDS),
            'mapping_contract':{'source_sha256':'exact artifact SHA-256',
                'overview':{k:'list of inclusive [first,last] source line ranges' for k in FIELDS},
                'scenes':[{'id':'creative scene ID','script':'source line ranges',
                           'continuity':'source line ranges','priority':'boolean creative decision'}],
                'unmapped':'list of inclusive [first,last] ranges (formatting only)'},
            'treatment':'REFERENCE_DATA_ONLY','status':'MAPPING_NOT_APPROVED'}

def build_draft(req,receipt,mapping,*,scope_scenes=None):
    ctx,lines=source_context(req,receipt)
    m=ctx['source_manifest']
    if (not isinstance(mapping,dict) or set(mapping)!={'schema','source_sha256','overview','scenes','unmapped'}
        or mapping['schema']!=VERSION or mapping['source_sha256']!=m['artifact_sha256']):
        raise RouteError('DRAFT_MAP_SOURCE_IDENTITY')
    overview=mapping['overview'];scenes=mapping['scenes']
    if not isinstance(overview,dict) or set(overview)!=set(FIELDS):
        raise RouteError('DRAFT_MAP_OVERVIEW_FIELDS')
    if not isinstance(scenes,list) or not 1<=len(scenes)<=MAX_SCENES:
        raise RouteError('DRAFT_MAP_SCENES')
    used=set()
    def extract(ranges,*,allow_empty=False):
        if not isinstance(ranges,list) or len(ranges)>len(lines) or (not ranges and not allow_empty):
            raise RouteError('DRAFT_MAP_RANGES')
        positions=[];prev=0
        for pair in ranges:
            if (not isinstance(pair,list) or len(pair)!=2 or any(type(x) is not int for x in pair)
                or not prev<pair[0]<=pair[1]<=len(lines)):
                raise RouteError('DRAFT_MAP_RANGE_INVALID')
            positions.extend(range(pair[0]-1,pair[1]))
            prev=pair[1]
        # Preserve exact source line bytes after UTF-8 decoding; no fabricated dialogue,
        # scene description, or other creative text. The raw source is retained.
        used.update(positions)
        return ''.join(lines[i] for i in positions),positions
    out={'schema':DRAFT_SCHEMA,'overview':{},'scenes':[]}
    for key in FIELDS:out['overview'][key]=extract(overview[key])[0]
    for sc in scenes:
        if (not isinstance(sc,dict) or set(sc)!={'id','script','continuity','priority'}
            or not isinstance(sc['id'],str) or not sc['id'].strip() or type(sc['priority']) is not bool):
            raise RouteError('DRAFT_MAP_SCENE_FIELDS')
        out['scenes'].append({'id':sc['id'],'script':extract(sc['script'])[0],
                              'continuity':extract(sc['continuity'])[0],'priority':sc['priority']})
    # Unmapped material may be blank only. Even headings must be accounted
    # for in the draft, rather than silently discarded as "formatting".
    _,unused=extract(mapping['unmapped'],allow_empty=True)
    if any(lines[i].strip() for i in unused):raise RouteError('DRAFT_MAP_NONEMPTY_UNMAPPED')
    if used!=set(range(len(lines))):raise RouteError('DRAFT_MAP_INCOMPLETE_COVERAGE')
    validate_draft(out)
    if scope_scenes is not None:
        if (not isinstance(scope_scenes,list) or not scope_scenes or any(not isinstance(x,str) for x in scope_scenes)
            or [s['id'] for s in out['scenes']]!=scope_scenes):
            raise RouteError('DRAFT_MAP_SCOPE_MISMATCH')
    metadata={'schema':VERSION,'source_manifest_sha256':m['sha256'],'source_sha256':m['artifact_sha256'],
              'mapping_sha256':digest(mapping),'draft_sha256':digest(out),
              'line_count':len(lines),'covered_line_count':len(used),
              'status':'TECHNICALLY_MAPPED_NOT_APPROVED',
              'creative_equivalence':'NOT_JUDGED_BY_TOOL'}
    return out,dict(metadata,sha256=digest(metadata))
