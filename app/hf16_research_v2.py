"""P3 retrieval adapters. Public bibliographic queries only; no credentials.
Candidates are not evidence until the existing excerpt/semantic gate admits them.
"""
import re, json, hashlib, urllib.parse, urllib.error, time
from xml.etree import ElementTree as ET
from datetime import datetime, timezone

NCBI='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/'
STOP=set('the and for with from into about study studies review systematic trial trials effects effect evidence mechanism mechanisms health source article research title abstract publication common'.split())

def words(text):
    return {w.rstrip('s') for w in re.findall(r'[a-z]{3,}',str(text).lower()) if w not in STOP and not w.isdigit()}

def rank(items,query):
    terms=words(query)
    def score(s):
        title=words(s['title']);body=words(s['text']);hits=terms&(title|body)
        return (len(terms&title)*4+len(hits),len(hits))
    ranked=sorted(items,key=score,reverse=True)
    # Ignore lexical filtering on precise identifiers; otherwise require overlap with actual subject.
    if not terms or re.fullmatch(r'(?i)(?:EXT_ID:)?\d+|PMC\d+|10\.\S+',query):return ranked[:4]
    return [s for s in ranked if score(s)[1]>=min(2,len(terms)) and (terms&words(s['title']))][:4]

def query_ok(q):
    return isinstance(q,str) and 0<len(q)<=220 and not re.search(r'(?i)\n|https?://|@|bearer |api[_ -]?key|password|token=',q)

def xml(raw):
    if re.search(br'<!ENTITY',raw,re.I):raise ValueError('RESEARCH_XML_ENTITY')
    return ET.fromstring(raw)

def pubmed(ids_or_query,get,source,by_id=False):
    if by_id:ids=[ids_or_query] if isinstance(ids_or_query,str) else ids_or_query
    else:
        if not query_ok(ids_or_query):raise ValueError('RESEARCH_QUERY_INVALID')
        url=NCBI+'esearch.fcgi?'+urllib.parse.urlencode({'db':'pubmed','term':ids_or_query,'sort':'relevance','retmax':8,'retmode':'json','tool':'hungpv_movie_research'})
        result=json.loads(get(url,api=True));ids=result['esearchresult']['idlist']
    ids=[i for i in ids[:8] if re.fullmatch(r'\d{1,12}',str(i))]
    if not ids:return []
    url=NCBI+'efetch.fcgi?'+urllib.parse.urlencode({'db':'pubmed','id':','.join(ids),'retmode':'xml','tool':'hungpv_movie_research'})
    raw=get(url,api=True);out=[]
    for row in xml(raw).findall('.//PubmedArticle'):
        pmid=row.findtext('./MedlineCitation/PMID');a=row.find('./MedlineCitation/Article')
        if pmid not in ids or a is None:continue
        types=[x.text or '' for x in a.findall('./PublicationTypeList/PublicationType')]
        if any(re.search(r'(?i)retract|expression of concern',v) for v in types):continue
        if any(x.get('RefType') in ('RetractionIn','ExpressionOfConcernIn') for x in row.findall('.//CommentsCorrections')):continue
        title=' '.join(a.find('ArticleTitle').itertext()) if a.find('ArticleTitle') is not None else ''
        text=' '.join(' '.join(x.itertext()) for x in a.findall('./Abstract/AbstractText'))
        date=a.find('./ArticleDate');date=date if date is not None else a.find('./Journal/JournalIssue/PubDate')
        dt='-'.join(x for x in [date.findtext('Year'),date.findtext('Month'),date.findtext('Day')] if x) if date is not None else ''
        if date is not None and not dt:dt=date.findtext('MedlineDate') or ''
        if len(text)<100 or not title:continue
        authors=', '.join(' '.join(y for y in [x.findtext('ForeName'),x.findtext('LastName')] if y) for x in a.findall('./AuthorList/Author')[:12])
        out.append(source('https://pubmed.ncbi.nlm.nih.gov/'+pmid+'/',title,dt,text,'INDEXED_ABSTRACT',authors,{'pmid':pmid,'publication_types':types,'provider':'NCBI_EUTILS','retrieval_url':url,'response_sha256':hashlib.sha256(raw).hexdigest()}))
    return out if by_id else rank(out,ids_or_query)

def pmc_text(pmc,get,source,query):
    if not re.fullmatch(r'PMC\d{1,12}',pmc):raise ValueError('PMC_ID_INVALID')
    url='https://www.ebi.ac.uk/europepmc/webservices/rest/'+pmc+'/fullTextXML'
    raw=get(url,api=True);tree=xml(raw);meta=tree.find('.//article-meta');body=tree.find('.//body')
    if meta is None or body is None:raise ValueError('PMC_BODY_MISSING')
    if any(re.search(r'(?i)retract|expression of concern',x.get('related-article-type','')) for x in meta.findall('.//related-article')):raise ValueError('PMC_RETRACTION_NOTICE')
    if re.search(r'(?i)retract|expression of concern',tree.get('article-type','')):raise ValueError('PMC_RETRACTION_NOTICE')
    actual=[(x.text or '') for x in meta.findall('./article-id') if x.get('pub-id-type') in ('pmc','pmcid')]
    if actual and pmc.removeprefix('PMC') not in [x.removeprefix('PMC') for x in actual]:raise ValueError('PMC_ID_MISMATCH')
    title=' '.join(meta.find('.//article-title').itertext()) if meta.find('.//article-title') is not None else ''
    dates=meta.findall('pub-date');d=next((x for x in dates if x.get('pub-type')=='epub'),dates[0] if dates else None)
    date='-'.join(x for x in [d.findtext('year'),d.findtext('month'),d.findtext('day')] if x) if d is not None else ''
    terms=words(query);paras=[' '.join(' '.join(x.itertext()).split()) for x in body.iter('p')];ranked=sorted(enumerate(paras),key=lambda x:(-len(terms&words(x[1])),x[0]))[:24]
    # Keep ranked relevant excerpts first so a byte/character limit does not drop strongest matches.
    text='\n\n'.join(p for _,p in ranked if len(p)>=60)
    return source('https://pmc.ncbi.nlm.nih.gov/articles/'+pmc+'/',title,date,text,'INDEXED_FULLTEXT',meta={'pmcid':pmc,'provider':'EUROPE_PMC_XML','retrieval_url':url,'response_sha256':hashlib.sha256(raw).hexdigest(),'body_scope':'RANKED_OPEN_ACCESS_EXCERPTS'})

def candidate_hints(ctx,topic):
    # Curated discovery only: these identifiers are NOT cached evidence. Scope to a cold pilot.
    text=(str(ctx.get('idea',''))+' '+str(ctx.get('user_note',''))).lower()
    if not ('common cold' in text or 'cảm lạnh' in text) or not ('rhino' in text):return []
    scope=topic['scope'];q=topic['question'].lower()
    if re.search(r'(?i)\b(?:part|phần)\s+1\b',scope) and re.search(r'rhino|lây|transmi|cause',q):return ['https://medlineplus.gov/commoncold.html','https://www.cdc.gov/common-cold/about/index.html']
    if re.search(r'(?i)\b(?:part|phần)\s+2\b',scope) and re.search(r'nasal|mũi|viêm|inflam|symptom',q):return ['https://pmc.ncbi.nlm.nih.gov/articles/PMC3378761/','https://pmc.ncbi.nlm.nih.gov/articles/PMC7185637/','https://pubmed.ncbi.nlm.nih.gov/16253889/']
    if re.search(r'(?i)\b(?:part|phần)\s+3\b',scope) and topic['study_required']:return ['https://pubmed.ncbi.nlm.nih.gov/36715243/','https://www.cdc.gov/respiratory-viruses/prevention/hygiene.html']
    return []

def merge_facts(old,new):
    """Preserve prior admitted propositions; no overwriting IDs with new facts."""
    out=[];seen=set();ids=set()
    for f in old+new:
        k=(f['topic_id'],' '.join(f['claim'].casefold().split()))
        if k in seen:continue
        if f['id'] in ids:
            f=dict(f,id=next('F%03d'%i for i in range(1,1000) if 'F%03d'%i not in ids))
        out.append(f);ids.add(f['id']);seen.add(k)
        if len(out)>=48:break
    return out
