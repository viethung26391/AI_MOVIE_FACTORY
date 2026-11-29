"""P3.1 regression: synthetic receipts only, no network/GPT calls."""
import copy,json
from pathlib import Path
import pytest
from app import hf16_numeric as n,hf16_research as r,gpt_gateway_link as link
from test_hf16_research import mkreq,plan,facts,Fake

@pytest.mark.parametrize('claim,quote',[
 ('RR 0.86, 95% CI 0.83 to 0.89','RR 0·86, 95% CI 0·83-0·89'),
 ('16,908 people','16908 people'),('RR .86','RR 0·86'),
 ('51 percent','51%'),('0.0001','1e-4'),('−0.86','-0·86'),
])
def test_equivalent_notation(claim,quote):assert n.supported(claim,quote)

@pytest.mark.parametrize('claim,quote',[
 ('RR 0.87','RR 0·86'),('RR 86','RR 0·86'),('RR 0.86','RR 86'),
 ('51%','51 participants'),('51 participants','51%'),('RR 1','RR 0.81 to 1.09'),
 ('RR -0.86','RR 0·86'),('RR 0.86','RR -0·86'),('RR 0,86','RR 0.86'),
 ('1,23 participants','123 participants'),('14%','RR 0.86'),('0.86mg','0.85mg'),
])
def test_no_unstated_conversion_or_changed_value(claim,quote):assert not n.supported(claim,quote)

QUOTE='Synthetic trial in 100 adults: 51% versus 59% reported an infection (risk ratio 0·86, 95% CI 0·83-0·89). The estimate is uncertain.'

def fixture(tmp_path):
    raw=mkreq(tmp_path);old=tmp_path/'old';old.mkdir();(old/'REQUEST.zip').write_bytes(raw)
    p=plan(study=True);src=r.source('https://pubmed.ncbi.nlm.nih.gov/123456/','Synthetic example','2015',QUOTE,'INDEXED_ABSTRACT')
    f=facts(src,True)['facts'][0];f.update(claim='RR 0.86, 95% CI 0.83 to 0.89.',quote=QUOTE,population='100 adults',comparison='intervention versus control',outcome='51% versus 59% reported an infection',uncertainty='RR 0.86, 95% CI 0.83 to 0.89')
    review={'schema':'HF16_FACT_REVIEW_V1','facts':[f]}
    pack={'schema':r.SCHEMA,'project_id':'P1','request_id':'R1','base_revision':2,'request_sha256':link.sha(raw),'status':'INSUFFICIENT','plan':p,'sources':[src],'facts':[],'missing':['T01'],'errors':[{'topic':'T01','error':'TimeoutError'}],'rejected':[{'id':'F01','error':'FACT_NUMERIC_CLAIM_NOT_IN_QUOTE'}]}
    link.save(old/'research_pack.json',pack);link.save(old/'research_review2.json',review)
    link.save(old/'research_status.json',{'state':'RESEARCH_BLOCKED','round':2,'missing':pack['missing'],'fact_count':0,'source_count':1,'rejected':pack['rejected']})
    link.save(old/'research_gpt/hf15_fixture.json',{'result':{'project':'P1','state':'COMPLETED','kind':'TEXT','answer':json.dumps(review)},'rule_bundle':{'task':'FACT_CHECK'}})
    return raw,old,pack,review

def test_recover_without_fetch_or_gpt(tmp_path):
    raw,old,pack,review=fixture(tmp_path);g=Fake();new=tmp_path/'new';old_hash=link.sha((old/'research_pack.json').read_bytes())
    p=r.prepare(raw,g,new,get=lambda *a,**k:pytest.fail('No source retrieval needed'),seed_folder=old)
    assert p['status']=='EVIDENCE_READY' and len(p['facts'])==1 and not g.calls
    assert p['facts'][0]['quote']==QUOTE and p['sources']==pack['sources']
    assert link.sha((old/'research_pack.json').read_bytes())==old_hash
    s=link.load(new/'research_status.json');assert s['round']==0 and s['inherited_error_count']==1 and s['new_error_count']==0 and s['revalidated_count']==1
    assert link.load(new/'research_revalidation.json')['results'][0]['accepted_ids']==['F01']
    assert link.inspect(r.attach(raw,p),'REQUEST')['request_id']=='R1'
    assert r.prepare(raw,g,new)==p and not g.calls

def test_edited_review_not_recovered(tmp_path):
    raw,old,pack,review=fixture(tmp_path);review['facts'][0]['claim']='RR 0.83';link.save(old/'research_review2.json',review)
    accepted,log=r.replay_numeric_rejections(old,pack,'P1');assert not accepted and log[0]['status']=='SKIPPED'

def test_wrong_project_receipt_not_recovered(tmp_path):
    raw,old,pack,review=fixture(tmp_path);assert not r.replay_numeric_rejections(old,pack,'OTHER')[0]

def test_non_numeric_rejection_not_recovered(tmp_path):
    raw,old,pack,review=fixture(tmp_path);pack['rejected'][0]['error']='FACT_QUOTE_UNVERIFIED';assert not r.replay_numeric_rejections(old,pack,'P1')[0]

def test_invalid_study_numbers_warn(tmp_path):
    raw,old,pack,review=fixture(tmp_path);review['facts'][0]['population']='999 adults'
    assert 'FACT_NUMERIC_CLAIM_NOT_IN_QUOTE' in r.validate_facts(pack['plan'],pack['sources'],review)[0][0]['citation_warnings']

def test_changed_source_still_block(tmp_path):
    raw,old,pack,review=fixture(tmp_path);pack['sources'][0]['text']+=' altered'
    with pytest.raises(r.ResearchError,match='SOURCE_CHANGED'):r.validate_pack(pack,r.request_data(raw)[0])

def test_recovery_does_not_replay_another_revision(tmp_path):
    raw,old,pack,review=fixture(tmp_path);raw2=mkreq(tmp_path,idea='New research topic; verified facts required.');g=Fake()
    from test_hf16_research import fetch
    p=r.prepare(raw2,g,tmp_path/'new',get=fetch,seed_folder=old)
    assert p['status']=='EVIDENCE_READY' and g.calls==['RESEARCH_PLAN','FACT_CHECK']


def test_missing_terminal_review_never_falls_back(tmp_path):
    raw,old,pack,review=fixture(tmp_path);(old/'research_review2.json').rename(old/'research_review1.json')
    accepted,log=r.replay_numeric_rejections(old,pack,'P1');assert not accepted and log[0]['reason']=='MISSING_TERMINAL_REVIEW'
