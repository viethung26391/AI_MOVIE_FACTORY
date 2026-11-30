"""Review receipt is evidence, never a production output or permission to resend."""
import json
import pytest
from app import cp07_native_output as n,cp07_conversation_integration as c,gpt_gateway_link as link
from app.cp07_unified_router import RouteError,digest
from test_cp07_native_output import Client,prompt

POLICY={'protocol':c.VERSION,'facts':{'language':'vi-VN'},'max_turns':3}
Q={'schema':'CP07_CONVERSATION_QUESTION_V1','kind':'CLARIFICATION','question_id':'Q1','fields':['aspect'],'question':'Which aspect?'}

class ReviewClient(Client):
    def _request(self,method,path,**kw):
        r=super()._request(method,path,**kw)
        if path.endswith('capabilities'):
            return dict(r,conversation_protocol=c.VERSION,conversation_max_turns=3)
        if method=='GET' and self.req:
            r.pop('native_artifact',None)
            r.update(response_source='CHAT_REVIEW',review_reason='CLARIFICATION_UNRESOLVED',
                     conversation_policy_sha256=digest(POLICY))
        return r

def test_review_receipt_durable_without_result_or_resend(tmp_path,monkeypatch):
    monkeypatch.setattr(c,'verified_policy',lambda *_:POLICY)
    client=ReviewClient(json.dumps(Q).encode());a=n.NativeMuseJSON(client,tmp_path,'P')
    for _ in range(2):
        with pytest.raises(RouteError,match='CHAT_REVIEW_REQUIRED_NO_RESEND'):
            a.run('T','SCREENPLAY',{},'schema')
    folder=a.root/'T'
    req=link.load(folder/'request.json')['request']
    s=link.load(folder/'status.json')
    assert s['semantic_state']=='RESPONSE_REVIEW_REQUIRED'
    assert s['review_reason']=='CLARIFICATION_UNRESOLVED'
    event=link.load(folder/('conversation_'+s['conversation_observation']['event_sha256']+'.json'))
    assert event['observation']['kind']=='CLARIFICATION'
    assert event['review_reason']==s['review_reason']
    assert event['conversation_policy_sha256']==digest(POLICY)
    assert not event['send_authorized'] and not event['approval_authorized']
    assert not (folder/req['output_contract']['filename']).exists()
    assert sum(m=='POST' for m,p in client.calls)==1

@pytest.mark.parametrize('mutation',[{'conversation_policy_sha256':'a'*64},{'review_reason':'BAD'},{'native_artifact':{}},{'output_sha256':'b'*64}])
def test_reject_invalid_review(tmp_path,mutation):
    ident,q=n.make_request('P','T','SCREENPLAY',{},'schema')
    q=c.decorate(q,ident,POLICY,{'conversation_protocol':c.VERSION,'conversation_max_turns':3})
    client=ReviewClient(json.dumps(Q).encode());client.req=q
    r=client._request('GET','result');r.update(mutation)
    with pytest.raises(RouteError,match='CHAT_REVIEW_INTEGRITY'):n.verify_review(q,r)
