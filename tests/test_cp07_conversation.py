import json
from app.cp07_conversation import observe,propose,receipt_projection
from app import gpt_gateway_link as link
def question(kind='CLARIFICATION',fields=None):
    return json.dumps({'schema':'CP07_CONVERSATION_QUESTION_V1','kind':kind,'question_id':'Q1','fields':['language'] if fields is None else fields,'question':'Which language?'})
def test_refusal_sticky_and_late_artifact():
    r=observe("Sorry, I can’t help you with this request right now. Is there anything else I can help you with?")
    assert r['kind']=='REFUSED' and propose(r,{},turns=1)['action']=='STOP'
    x=observe('Draft is ready',prior_refused=True,attachments=[{'name':'draft.md','bytes':20,'sha256':'a'*64}])
    assert x['kind']=='REFUSED_WITH_SUPPLEMENT_REVIEW' and not x['send_authorized']
def test_known_facts_only():
    r=observe(question())
    assert propose(r,{'language':'vi-VN'},turns=1)['facts']=={'language':'vi-VN'}
    assert propose(r,{},turns=1)['action']=='REVIEW'
    assert not propose(r,{'language':'vi-VN'},turns=1)['send_authorized']
def test_limit_and_duplicate():
    r=observe(question());assert propose(r,{},turns=3)['reason']=='TURN_LIMIT'
    assert propose(r,{},turns=2,seen_questions=['Q1'])['reason']=='DUPLICATE_QUESTION'
def test_creative_and_gate():
    assert propose(observe(question('OPTIONS',[])),{},turns=1,delegated_creative=True)['action']=='REFER_TO_SELECTED_CREATIVE_AI'
    assert propose(observe(question('CONFIRMATION',[])),{},turns=1)['action']=='REVIEW'
    assert observe('Bạn muốn chọn phương án nào?')['kind']=='POSSIBLE_QUESTION_REVIEW'
def test_receipt_hash():
    t='{"hello":1}';r={'state':'COMPLETED','text':t,'output_sha256':link.sha(t.encode())}
    assert receipt_projection(r)['kind']=='JSON_RECEIVED'
    r['text']='changed';assert receipt_projection(r)['kind']=='UNVERIFIED_RECEIPT'


def test_untrusted_json_fragment_and_duplicate_keys_do_not_propose():
    for raw in ('Here is a question: '+question(),question().replace('"question_id": "Q1"', '"question_id": "Q1", "question_id": "Q2"')):
        observed=observe(raw)
        assert observed['kind']!='CLARIFICATION'
        assert not observed['send_authorized']
        assert propose(observed,{'language':'vi-VN'},turns=1)['action']=='REVIEW'
