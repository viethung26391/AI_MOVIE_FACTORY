"""All evidence in these unit tests is synthetic. No provider or GPT calls."""
import copy,json,io,zipfile,hashlib
from pathlib import Path
import pytest
from app import hf16_research as r,gpt_gateway_link as link,hf16_rules,hf16_diagnostic
from app.storage import Store
from app.production import package_zip
from app import native

QUOTE='Synthetic fixture: a trial compared intervention and control among 100 participants and measured 12 events with uncertain effect estimates.'
PAGE='https://www.cdc.gov/example-test-only'

def mkreq(tmp,idea='A factual story. Verified facts required.',mode='EDUCATION'):
    p=tmp/'req.zip';m={'contract':'HUNGPV_MOVIE_ZIP','schema_version':'3.0','package_type':'REQUEST','task_type':'PRODUCTION_PACKAGE','project_id':'P1','request_id':'R1','base_revision':2}
    package_zip(p,m,{'task.json':{'project_id':'P1','request_id':'R1','base_revision':2,'task_type':'PRODUCTION_PACKAGE','user_note':'original note'},'context/project.json':{'id':'P1','title':'Fixture','idea':idea,'mode':mode},'context/scenes.json':[],'context/shots.json':[],'context/characters.json':[],'context/environments.json':[]});return p.read_bytes()

def plan(required=True,min_facts=1,study=False,query=False):
    return {'schema':'HF16_RESEARCH_PLAN_V1','required':required,'reason_vi':'Dữ liệu giả lập','topics':[{'id':'T01','scope':'Scene 1','question':'Synthetic question','min_facts':min_facts,'study_required':study,'queries':['test public subject'] if query else [],'urls':[] if query else [PAGE]}] if required else []}

def facts(src,study=False):
    f={'id':'F01','topic_id':'T01','claim':'A trial measured 12 events.','claim_vi':'Dữ liệu giả lập','source_id':src['id'],'quote':QUOTE,'kind':'STUDY' if study else 'GENERAL','limitations':'Synthetic only; no real claim.'}
    if study:f.update(population='100 participants',comparison='intervention versus control',outcome='12 events',uncertainty='uncertain effect estimates')
    return {'schema':'HF16_FACT_REVIEW_V1','facts':[f]}

def fetch(url,api=False):
    if api:return json.dumps({'resultList':{'result':[{'source':'MED','pmid':'123456','title':'Synthetic paper','firstPublicationDate':'2024-01-01','abstractText':QUOTE,'authorString':'Fixture'}]}}).encode()
    assert url==PAGE
    return ('<html><head><title>Fixture only</title><meta name="date" content="2024-01-01"/></head><main><p>'+QUOTE+'</p><script>bad fake content</script></main></html>').encode()

class Fake:
    def __init__(self,p=None,wrong=False):self.p=p or plan();self.calls=[];self.wrong=wrong
    def run(self,task,ctx,instruction):
        self.calls.append(task)
        if task=='RESEARCH_PLAN':return copy.deepcopy(self.p)
        if task=='FACT_CHECK':
            f=facts(ctx['sources'][0],self.p['topics'][0]['study_required'])
            if self.wrong:f['facts'][0]['quote']='An invented source quote that is not in the source text.'
            return f
        if task=='FACT_AUDIT':return {'schema':'HF16_DRAFT_FACT_AUDIT_V1','pass':True,'coverage_complete':True,'unsupported':[],'uses':[{'fact_id':'F01','scene_key':'S1','location':'Dialogue D1','text':'A trial measured 12 events.'}],'summary_vi':'Fixture'}
        raise AssertionError(task)

def test_source_and_metadata():
    s=r.fetch_page(PAGE,fetch);assert s['date']=='2024-01-01' and QUOTE in s['text'] and 'bad fake' not in s['text'];assert s['text_sha256']==r.digest(s['text'])
    items=r.literature('synthetic paper',fetch);assert items[0]['kind']=='INDEXED_ABSTRACT' and items[0]['metadata']['pmid']=='123456'

@pytest.mark.parametrize('url',['http://www.cdc.gov/x','https://127.0.0.1/x','https://www.cdc.gov@evil.test/x','https://www.cdc.gov.evil.test/x','https://www.cdc.gov:443/x','https://www.cdc.gov/x?private=data','file:///etc/passwd'])
def test_bad_url(url):
    with pytest.raises(r.ResearchError):r.public_url(url)

def test_research_then_attach_and_resume(tmp_path):
    raw=mkreq(tmp_path);g=Fake();p=r.prepare(raw,g,tmp_path/'job',get=fetch)
    assert p['status']=='EVIDENCE_READY' and g.calls==['RESEARCH_PLAN','FACT_CHECK']
    g2=Fake();assert r.prepare(raw,g2,tmp_path/'job',get=lambda *_:pytest.fail('no new fetch'))==p and not g2.calls
    out=r.attach(raw,p);assert link.inspect(out,'REQUEST')['request_id']=='R1'
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        e=json.loads(z.read('context/research_evidence.json'));assert e['facts'][0]['quote']==QUOTE and 'text' not in e['sources'][0]
    with pytest.raises(r.ResearchError):r.attach(out,p)

def test_fiction_does_not_fetch(tmp_path):
    raw=mkreq(tmp_path,'A fictional dragon.','ANIMATION');g=Fake(plan(False));p=r.prepare(raw,g,tmp_path/'job',get=lambda *a:pytest.fail('fiction fetched'));assert p['status']=='NOT_REQUIRED' and g.calls==['RESEARCH_PLAN'];r.attach(raw,p)

def test_explicit_facts_cannot_be_skipped(tmp_path):
    with pytest.raises(r.ResearchError,match='RESEARCH_REQUIRED'):r.prepare(mkreq(tmp_path),Fake(plan(False)),tmp_path/'job',get=fetch)

def test_part_coverage_guard():
    c={'idea':'PART 1 – Crime. PART 2 – Investigation. PART 3 – Evidence. 2–4 dữ kiện khoa học mỗi phần.'}
    with pytest.raises(r.ResearchError,match='PART_COVERAGE'):r.validate_plan(plan(),c)

def test_citation_warning_does_not_block(tmp_path):
    raw=mkreq(tmp_path);g=Fake(wrong=True);p=r.prepare(raw,g,tmp_path/'job',get=fetch)
    assert p['status']=='EVIDENCE_READY' and g.calls==['RESEARCH_PLAN','FACT_CHECK'];assert p['facts'][0]['status']=='AI_REVIEWED_CITATION_WARNING'
    assert 'FACT_QUOTE_UNVERIFIED' in p['facts'][0]['citation_warnings'];r.attach(raw,p)

def test_fetch_failure_no_biography_fabrication(tmp_path):
    raw=mkreq(tmp_path);g=Fake();p=r.prepare(raw,g,tmp_path/'job',get=lambda *a:(_ for _ in ()).throw(TimeoutError()))
    assert p['status']=='INSUFFICIENT' and not p['facts'] and len(p['errors'])==2

def test_study_gate_and_numeric():
    s=r.literature('synthetic paper',fetch)[0];p=plan(study=True,query=True);review=facts(s,True)
    assert not r.validate_facts(p,[s],review)[2]
    bad=copy.deepcopy(review);bad['facts'][0]['population']='';assert 'STUDY_DETAILS_MISSING' in r.validate_facts(p,[s],bad)[0][0]['citation_warnings']
    bad=copy.deepcopy(review);bad['facts'][0]['claim']='A trial measured 99 events.';assert 'FACT_NUMERIC_CLAIM_NOT_IN_QUOTE' in r.validate_facts(p,[s],bad)[0][0]['citation_warnings']

def test_hash_tamper(tmp_path):
    raw=mkreq(tmp_path);pack=r.prepare(raw,Fake(),tmp_path/'job',get=fetch);pack['sources'][0]['text']+=' altered'
    with pytest.raises(r.ResearchError,match='SOURCE_CHANGED'):r.attach(raw,pack)

def test_crossref_only_abstract():
    def get(url,api=False):return json.dumps({'message':{'items':[{'DOI':'10.1234/fixture','title':['Synthetic paper'],'published':{'date-parts':[[2024,1,1]]},'abstract':QUOTE},{'DOI':'10.1234/noabstract','title':['Metadata only'],'published':{'date-parts':[[2024]]}}]}}).encode()
    rows=r.crossref('synthetic paper',get);assert len(rows)==1 and rows[0]['kind']=='CROSSREF_ABSTRACT'

def test_audit_actual_scene_and_binding(tmp_path):
    raw=mkreq(tmp_path);g=Fake();pack=r.prepare(raw,g,tmp_path/'job',get=fetch)
    dest=tmp_path/'res.zip';m=link.inspect(raw,'REQUEST');m.pop('files');m['package_type']='PRODUCTION_PACKAGE'
    obj={'scenes':[{'key':'S1','script':'A trial measured 12 events.','dialogues':[]}],'shots':[]}
    package_zip(dest,m,{'result.json':obj,'script/story_bible.md':'A trial measured 12 events.'});a=r.audit(dest.read_bytes(),pack,g,tmp_path/'job');assert a['state']=='AI_REVIEWED_PASS' and a['result_sha256']==link.sha(dest.read_bytes())
    obj['scenes'][0]['script']='Unrelated scene';package_zip(dest,m,{'result.json':obj,'script/story_bible.md':'A trial measured 12 events.'});a=r.audit(dest.read_bytes(),pack,g,tmp_path/'job');assert a['state']=='AI_REVIEWED_PASS' and any(x['code']=='DRAFT_COVERAGE_HEURISTIC' for x in a['warnings'])

def test_source_hash_and_request_wrong_identity(tmp_path):
    raw=mkreq(tmp_path);p=r.prepare(raw,Fake(),tmp_path/'job',get=fetch);p['project_id']='OTHER'
    with pytest.raises(r.ResearchError,match='EVIDENCE_ID'):r.attach(raw,p)

def test_research_classification_and_rules():
    assert r.incomplete_is_research('{"incomplete":"Need source evidence"}') and not r.incomplete_is_research('{"incomplete":"Duration overflow"}')
    assert hf16_rules.route('RESEARCH_PLAN')['version'].startswith('8.3') and hf16_rules.route('SHOT_DIRECTION')['version'].startswith('8.1')

def test_diagnostic_includes_unapplied_and_scope(tmp_path):
    db=Store(tmp_path/'studio.db');pid=db.create_project('Fixture','Idea test');folder=tmp_path/'gpt2api_link'/pid/('a'*32);folder.mkdir(parents=True)
    native.export_request(db,pid,folder/'REQUEST.zip',workflow='V7',skill_v8=True)
    link.save(folder/'SCREENPLAY_JOB_test.json',{'state':'REVIEW_REQUIRED','error':'GPT_INCOMPLETE','answer':'Missing evidence'})
    other=tmp_path/'gpt2api_link'/'OTHER'/('b'*32);other.mkdir(parents=True);(other/'REQUEST.zip').write_text('OTHER')
    link.save(folder.parent/'current.json',{'project_id':pid,'state':'REVIEW_REQUIRED','account':'DO_NOT_EXPORT','request_path':'DO_NOT_EXPORT'})
    dest=hf16_diagnostic.export(db,tmp_path,pid,tmp_path/'diag.zip');db.close()
    with zipfile.ZipFile(dest) as z:
        assert any(n.endswith('/REQUEST.zip') for n in z.namelist()) and any(n.endswith('/SCREENPLAY_JOB_test.json') for n in z.namelist())
        assert b'DO_NOT_EXPORT' not in z.read('screenplay_jobs/current_status.json');assert json.loads(z.read('project.json'))['idea']=='Idea test'
        assert not any('b'*32 in n for n in z.namelist())
