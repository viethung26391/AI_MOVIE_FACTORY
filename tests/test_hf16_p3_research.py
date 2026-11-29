"""P3 offline tests, synthetic network responses; no GPT or network calls."""
import copy,json,zipfile,hashlib,urllib.request,urllib.error
from pathlib import Path
import pytest
from app import hf16_research as r,hf16_research_v2 as v2,hf16_rules as rules,gpt_gateway_link as link
from test_hf16_research import plan,facts,fetch,Fake,mkreq,QUOTE,PAGE

def test_official_undated_quote_and_study_gate():
    src=r.source(PAGE,'Synthetic official page','',QUOTE,'OFFICIAL_PAGE')
    review=facts(src);valid,rej,missing=r.validate_facts(plan(),[src],review)
    assert not rej and not missing and valid[0]['source_date_status']=='PUBLICATION_DATE_NOT_REPORTED'
    bad=copy.deepcopy(src);bad['retrieved_at']='invalid';assert 'FACT_ACCESS_DATE_INVALID' in r.validate_facts(plan(),[bad],review)[0][0]['citation_warnings']
    assert 'STUDY_DETAILS_MISSING' in r.validate_facts(plan(study=True),[src],facts(src,True))[0][0]['citation_warnings']
    p=plan();p['topics'][0]['publication_date_required']=True;assert 'FACT_SOURCE_DATE_REQUIRED' in r.validate_facts(p,[src],review)[0][0]['citation_warnings']
    bad=copy.deepcopy(src);bad['text']+=' extra';assert r.validate_facts(plan(),[bad],review)[2]

def test_rank_title_abstract_not_recent_noise():
    a=r.source(PAGE,'Rhinovirus nasal inflammation','2005',QUOTE+' Rhinovirus inflammation in nasal epithelium.','OFFICIAL_PAGE')
    b=r.source(PAGE+'2','Avian influenza poultry biosecurity','2026',QUOTE+' Poultry population respiratory infection.','OFFICIAL_PAGE')
    assert v2.rank([b,a],'rhinovirus nasal inflammation')==[a]

def test_merge_keeps_old_and_renumbers_collision():
    a=facts({'id':'SRC_1'})['facts'][0];b=dict(a,claim='Other supported proposition',source_id='SRC_2');out=v2.merge_facts([a],[a,b])
    assert len(out)==2 and out[0]==a and out[1]['id']!=a['id']

def test_two_rounds_keep_first_admitted_fact(tmp_path):
    p=plan(min_facts=2);g=Fake(p)
    class Review(Fake):
        def run(self,task,ctx,instruction):
            if task!='FACT_CHECK':return super().run(task,ctx,instruction)
            self.calls.append(task);f=facts(ctx['sources'][0])['facts'][0]
            if ctx.get('prior_admitted_facts'):f['claim']='The synthetic comparison involved 100 participants.'
            return {'schema':'HF16_FACT_REVIEW_V1','facts':[f]}
    obj=r.prepare(mkreq(tmp_path),Review(p),tmp_path/'job',get=fetch)
    assert obj['status']=='EVIDENCE_READY' and len(obj['facts'])==2 and obj['facts'][0]['claim']=='A trial measured 12 events.'
    assert link.load(tmp_path/'job/research_status.json')['fact_count']==2

def test_seed_scope_and_source_reuse(tmp_path):
    raw=mkreq(tmp_path);old=tmp_path/'old';old.mkdir();(old/'REQUEST.zip').write_bytes(raw)
    p=r.prepare(raw,Fake(),old,get=fetch);assert p['status']=='EVIDENCE_READY'
    new=tmp_path/'new';g=Fake();p2=r.prepare(raw,g,new,get=lambda *a,**k:pytest.fail('should not fetch valid seed'),seed_folder=old)
    assert p2['status']=='EVIDENCE_READY' and p2['facts']==p['facts'] and not g.calls
    assert (new/'research_seed.json').is_file()
    # Changed story must not inherit facts automatically.
    raw2=mkreq(tmp_path,idea='Another factual story. Verified facts required.')
    g2=Fake();r.prepare(raw2,g2,tmp_path/'different',get=fetch,seed_folder=old);assert g2.calls==['RESEARCH_PLAN','FACT_CHECK']

PUBXML=('''<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123456</PMID><Article><ArticleTitle>Rhinovirus nasal inflammation</ArticleTitle><Journal><JournalIssue><PubDate><Year>2020</Year></PubDate></JournalIssue></Journal><Abstract><AbstractText>'''+QUOTE+''' Rhinovirus nasal inflammation.</AbstractText></Abstract><PublicationTypeList><PublicationType>Review</PublicationType></PublicationTypeList></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>''').encode()

def test_exact_pmid_and_search_fallback():
    p=plan(query=True);p['topics'][0]['queries']=['rhinovirus nasal inflammation'];calls=[]
    def get(url,api=False):
        calls.append(url)
        if 'www.ebi.ac.uk' in url:raise TimeoutError()
        if 'esearch.fcgi' in url:return b'{"esearchresult":{"idlist":["123456"]}}'
        if 'efetch.fcgi' in url:return PUBXML
        raise AssertionError(url)
    rows,err=r.collect(p,lambda _:None,get);assert len(rows)==1 and rows[0]['metadata']['pmid']=='123456' and err[0]['provider']=='EUROPE_PMC'
    p['topics'][0]['queries']=[];p['topics'][0]['urls']=['https://pubmed.ncbi.nlm.nih.gov/123456/'];calls.clear();rows,err=r.collect(p,lambda _:None,get);assert len(rows)==1 and not err and len(calls)==1 and 'efetch.fcgi' in calls[0]

def test_pmc_exact_open_access_xml():
    raw=('''<article article-type="review-article"><front><article-meta><article-id pub-id-type="pmc">123456</article-id><title-group><article-title>Rhinovirus nasal inflammation</article-title></title-group><pub-date><year>2020</year></pub-date></article-meta></front><body><sec><p>'''+QUOTE+''' Rhinovirus nasal inflammation.</p></sec></body></article>''').encode()
    p=plan();p['topics'][0]['urls']=['https://pmc.ncbi.nlm.nih.gov/articles/PMC123456/'];p['topics'][0]['queries']=[]
    rows,err=r.collect(p,lambda _:None,lambda *a,**k:raw);assert not err and rows[0]['kind']=='INDEXED_FULLTEXT' and rows[0]['metadata']['pmcid']=='PMC123456'

def test_exact_doi_lookup():
    p=plan();p['topics'][0]['urls']=['https://api.crossref.org/works/10.1234/fixture'];p['topics'][0]['queries']=[]
    def get(url,api=False):
        assert url.endswith('/works/10.1234/fixture') and api
        return json.dumps({'message':{'DOI':'10.1234/fixture','title':['Synthetic paper'],'published':{'date-parts':[[2024]]},'abstract':QUOTE}}).encode()
    rows,err=r.collect(p,lambda _:None,get);assert not err and rows[0]['metadata']['doi']=='10.1234/fixture'

def test_safe_redirect_and_api_path():
    assert r.api_url('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed')
    with pytest.raises(r.ResearchError):r.api_url('https://eutils.ncbi.nlm.nih.gov/other?db=pubmed')
    req=urllib.request.Request(PAGE)
    with pytest.raises(r.ResearchError):r.SafeRedirect().redirect_request(req,None,302,'',{},'https://evil.example/x')
    assert r.SafeRedirect().redirect_request(req,None,302,'',{},'https://medlineplus.gov/commoncold.html').full_url.endswith('commoncold.html')

def test_v83_package_hash_and_direction_unchanged():
    root=Path(__file__).resolve().parents[1];p=root/'workflows/GPT2API_V83.zip';assert p.read_bytes()==(root/'gateway_gpt2api/workflow_v83.zip').read_bytes()
    with zipfile.ZipFile(p) as z:
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            h,n=line.split(None,1);assert hashlib.sha256(z.read(n)).hexdigest()==h
    assert rules.route('RESEARCH_PLAN')['version'].startswith('8.3');assert rules.route('SHOT_DIRECTION')['version'].startswith('8.1')
