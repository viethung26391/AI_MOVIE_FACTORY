"""Task-scoped reading of the operator's pinned UFS archive, never executable skill code.

Source passages are reference data, not commands. Do not copy the archive into
the repository or invent an upstream license or source-access claim.
"""
import io,re,zipfile,unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET
from . import film_skill_recipe as recipe

VERSION='UFS_SOURCE_RETRIEVAL_V1'
TOPICS={
 'INTENT':'story scene purpose intention goal stakes conflict audience viewpoint narrative emotion hook concept diagnosis',
 'SHOT_FUNCTION':'shot coverage beat pacing composition scene breakdown function cut',
 'CAMERA':'camera framing angle lens optics focus perspective movement composition axis cinematography',
 'BLOCKING':'blocking position geography layout spatial eyeline hands props storyboard staging occlusion reference',
 'PERFORMANCE':'performance acting facial expression dialogue reaction gesture body emotion voice delivery',
 'LIGHT_COLOR':'lighting light colour color palette shadow exposure visual mood',
 'MOTION_VFX':'motion action movement physics contact effects vfx execution',
 'SOUND':'sound audio music foley dialogue ambience silence rhythm',
 'EDIT':'editing edit cut pacing transition montage timing rhythm',
 'REVIEW':'review quality qc continuity revision handoff state consistency validation evidence',
}
STAGE_TOPICS={
 'concept':('INTENT',),'bible':('INTENT','BLOCKING','LIGHT_COLOR'),
 'screenplay':('INTENT','SHOT_FUNCTION','PERFORMANCE','SOUND'),
 'script_review':('INTENT','REVIEW'),'masters':('BLOCKING','LIGHT_COLOR','PERFORMANCE'),
 'shot_direction':('SHOT_FUNCTION','CAMERA','BLOCKING','PERFORMANCE','LIGHT_COLOR','MOTION_VFX','SOUND'),
 'keyframe':('CAMERA','BLOCKING','LIGHT_COLOR'),'video':('CAMERA','MOTION_VFX','PERFORMANCE','SOUND'),
 'qc':('REVIEW',),'edit':('EDIT','SOUND'),'continuity':('BLOCKING','REVIEW'),
 'publishing':(),
}
def words(s):
    t=''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold()) if not unicodedata.combining(c))
    return set(re.findall(r'[a-z0-9]{3,}',t))
def text_of(path,raw):
    if path.endswith(('.md','.txt')):return raw.decode('utf-8-sig')
    if not path.endswith('.docx'):return ''
    # Read only Word document text. No relationship dereference, macros or execution.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=[i for i in z.infolist() if i.filename=='word/document.xml']
        recipe.require(len(infos)==1 and 0<infos[0].file_size<=2_000_000,'UFS_DOCX_TEXT_LIMIT')
        xml=z.read(infos[0])
    recipe.require(b'<!DOCTYPE' not in xml.upper() and b'<!ENTITY' not in xml.upper(),'UFS_DOCX_XML_DECLARATION')
    root=ET.fromstring(xml);ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    return '\n\n'.join(''.join(t.text or '' for t in p.findall('.//w:t',ns)) for p in root.findall('.//w:p',ns))
def classify(path,recipe_id,stages):
    p=path.casefold().replace('\\','/')
    if '/02_nguon_goc_may/' in '/'+p:return 'B'
    if '/01_skill_goc/gocmay/' in '/'+p:return 'B'
    if '/01_skill_goc/'+recipe_id.casefold()+'/' in '/'+p and recipe_id!='GENERAL_FILM':return 'A'
    if '/01_skill_goc/congchieu/' in '/'+p and 'publishing' in stages:return 'C'
    if '/01_skill_goc/kiemduyet_fb/' in '/'+p and set(stages)&{'script_review','qc','publishing','concept','screenplay'}:return 'D'
    return None
def sections(text):
    # Preserve exact source offsets and complete paragraphs/heading blocks.
    # Long blocks are bounded excerpts; never claim the whole document was supplied.
    for m in re.finditer(r'\S[\s\S]*?(?=\n\s*\n|\Z)',text):
        a,b=m.span();part=text[a:b].rstrip()
        if len(part)>=45:
            part=part[:1800]
            yield a,a+len(part),part
def useful(part):
    # Strictly omit document-routing boilerplate and incompatible legacy
    # prescriptions rather than ask the model to resolve a contradiction.
    t=' '.join(part.casefold().split())
    if t.startswith(('load this file','owns:','---','name:','description:','metadata:')):return False
    if re.search(r'\b(?:one|single|only one)\s+speaker\s+per\s+(?:clip|shot)\b',t):return False
    if re.search(r'\b(?:mandatory|must|always|fixed|required)\b.{0,60}\b(?:dialogue percentage|speech quota|[0-9]+ seconds per (?:shot|clip))\b',t):return False
    return len(words(t))>=10

def complete_sections(doc):
    for m in re.finditer(r'\S[\s\S]*?(?=\n\s*\n|\Z)',doc):
        a,b=m.span();part=doc[a:b].rstrip()
        if len(part)>2400:
            # Choose complete list items or sentences, never a mid-word slice.
            for match in re.finditer(r'[^\n]+(?:\n(?![-*] |\d+\. )[^\n]+)*',part):
                value=match.group().rstrip()
                if len(value)<=2400 and useful(value):
                    start=a+match.start();yield start,start+len(value),value
        elif useful(part):yield a,a+len(part),part

def select(source,recipe_id,stages,genre,*,budget=24000,quality=False):
    recipe.require(type(budget) is int and 4000<=budget<=48000,'UFS_RETRIEVAL_BUDGET')
    topics=list(dict.fromkeys(n for s in stages for n in STAGE_TOPICS[s]))
    relevant=words(genre.get('retrieval_terms',''))
    groups={};inventory=[]
    for path,raw in sorted(source.items()):
        group=classify(path,recipe_id,stages)
        if group is None or not path.endswith(('.md','.txt','.docx')):continue
        # License/provenance files are not creative reference passages.
        if Path(path).name.casefold().startswith(('license','licence','sha256','notice')):continue
        doc=text_of(path,raw)
        inventory.append({'path':path,'sha256':recipe.sha(raw),'group':group})
        for a,b,part in (complete_sections(doc) if quality else sections(doc)):
            terms=words(part);path_terms=words(path)
            row={'group':group,'path':path,'source_sha256':recipe.sha(raw),'extracted_text_sha256':recipe.sha(doc.encode()),
                 'start_char':a,'end_char':b,'text':part,'text_sha256':recipe.sha(part.encode()),
                 'provenance':'SUPPLIED_ARCHIVE_EXCERPT_NOT_UPSTREAM_ACCESS_OR_LICENSE_VERIFICATION'}
            for topic in (topics if group=='B' else (group,)):
                key=words(TOPICS.get(topic,' '.join(stages)))
                hits=len(key&terms)+2*len(key&path_terms)
                if group=='B' and (not hits or (quality and not key&terms)):continue
                score=hits*4+len(relevant&terms)
                groups.setdefault(topic,[]).append((score,path,a,row))
    rows=[];seen=set();used=0
    # Round-robin topics avoids one long camera document displacing other craft.
    keys=[k for k in ('A',*topics,'D','C') if k in groups]
    for key in keys:groups[key].sort(key=lambda x:(-x[0],x[1],x[2]))
    for depth in range(3):
        for key in keys:
            for _,path,a,row in groups[key]:
                ident=row['text_sha256'] if quality else (path,a)
                if ident in seen:continue
                cost=len(recipe.strict_json.__name__)+len(row['text'].encode())+len(path.encode())+650
                if used+cost>budget:continue
                rows.append(dict(row,topic=key));seen.add(ident);used+=cost;break
    if topics:recipe.require(any(x['group']=='B' for x in rows),'UFS_SOURCE_B_NO_RELEVANT_PASSAGE')
    if recipe_id!='GENERAL_FILM' and any(s in stages for s in ('concept','bible','screenplay')):
        recipe.require(any(x['group']=='A' for x in rows),'UFS_SOURCE_A_NO_RELEVANT_PASSAGE')
    return {'schema':VERSION,'indexed_documents':len(inventory),'selected_sections':len(rows),
            'inventory_sha256':recipe.digest(inventory),'sections':rows,
            'topic_coverage':{k:sum(x['topic']==k for x in rows) for k in keys},
            'budget_bytes':budget,'estimated_delivery_bytes':used,
            'limitations':'Selected passages only. Not verified creative application, upstream license, or full-document delivery.'}
def from_bundle(raw,recipe_id,stages,genre,*,budget=24000,quality=False):
    report=recipe.audit_bundle(raw)['report']
    outer=recipe.archive(raw,('.md','.txt','.zip'))
    source=recipe.archive(outer[recipe.SOURCE],('.md','.txt','.json','.docx'))
    output=select(source,recipe_id,stages,genre,budget=budget,quality=quality)
    output['bundle_sha256']=report['bundle_sha256'];output['source_archive_sha256']=report['source_sha256']
    return output
def load(home,plan,task,stages,context,pid,*,quality=False):
    from .cp07_ufs_setup import cache_path,scoped
    from .hf16_genres import profile
    p=scoped(cache_path(home));raw=recipe.read_pinned_bundle(p)
    genre=profile(context,home,pid)
    out=from_bundle(raw,plan['recipe_id'],stages,genre,budget=36000 if task=='SCREENPLAY_PACKAGE' else 16000,quality=quality)
    recipe.require(out['source_archive_sha256']==plan['source_archive_sha256'],'UFS_SOURCE_PLAN_MISMATCH')
    return genre,out
