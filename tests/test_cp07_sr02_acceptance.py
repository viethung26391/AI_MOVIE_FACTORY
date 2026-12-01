"""SR02 exact local receipt and live-harness simulation; no provider I/O."""
import base64,json
import pytest
from app import cp07_sr02_acceptance as s,gpt_gateway_link as link
from app.cp07_unified_router import RouteError,digest
from app.cp07_conversation_integration import expected_reply_sha256
from test_cp07_native_output import InlineCapableClient,prompt

class Client(InlineCapableClient):
    def __init__(self,*,kind='ok',pre_send=False):
        super().__init__(json.dumps(s.probe_request()['conversation_policy']['facts']).encode(),source='CHAT_JSON')
        self.kind=kind;self.pre_send=pre_send;self.attempt=1;self.retry_count=0
    def accounts(self):return [{'id':'A','enabled':True}]
    def pool_health(self):
        return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[{'account_id':'A','state':'SESSION_OK_RECORDED','busy':False,'media_health':{}}]}
    def _request(self,method,path,**kw):
        if method=='POST' and path.endswith('/retry'):
            self.calls.append((method,path))
            assert kw['json']==self.req
            self.retry_count+=1;self.attempt+=1;self.pre_send=False
            q=self.req
            return {'id':q['id'],'prompt_sha256':q['prompt_sha256'],'fingerprint':link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode()),'output_contract':q['output_contract'],'attempt':self.attempt}
        r=super()._request(method,path,**kw)
        if path.endswith('capabilities'):
            r.update(conversation_protocol=s.VERSION,conversation_max_turns=3,conversation_exact_questions_v2=True,
                     conversation_review_receipt_v1=True,safe_retry_v1=True,max_attempts=3,pre_send_proxy_retry=True)
        elif method=='GET':
            r.update(cleanup_pending=False,attempt=self.attempt,send_boundary=True,safe_retry=False)
            if self.pre_send:
                for key in ('text','output_sha256','response_source','native_artifact'):r.pop(key,None)
                r.update(state='FAILED',send_boundary=False,safe_retry=True,error='MuseProxyError',
                         stage='SESSION_RENEW',requested_account_id=None,account_id='A')
                return r
            if self.kind=='unknown':
                r.update(state='UNKNOWN');return r
            q=self.req
            if self.kind!='no_turn':
                t={'prior_marker':q['output_contract']['marker'],'turn':2,'question_id':'SR02_FACTS',
                   'question_sha256':digest(s.QUESTION),'fields':s.FIELDS,'facts_sha256':digest(q['conversation_policy']['facts'])}
                t['marker']='HF16_NATIVE_'+digest(t)[:32]
                t['reply_sha256']=expected_reply_sha256(q,t) if self.kind!='tampered_reply' else 'b'*64
                r['conversation_turns']=[t]
            if self.kind=='review':
                r.pop('native_artifact',None)
                raw=json.dumps(s.QUESTION).encode()
                r.update(text=raw.decode(),output_sha256=link.sha(raw),response_source='CHAT_REVIEW',
                         review_reason='CLARIFICATION_UNRESOLVED',conversation_policy_sha256=digest(q['conversation_policy']))
            if self.kind=='wrong_facts':
                raw=b'{"language":"Other"}'
                r.update(text=raw.decode(),output_sha256=link.sha(raw),native_artifact=dict(
                    q['output_contract'],bytes=len(raw),sha256=link.sha(raw),content_b64=base64.b64encode(raw).decode()))
        return r

def test_exact_flexible_policy_and_question():
    req=s.probe_request()
    assert req['conversation_policy']['facts']['duration_policy'].startswith('FLEXIBLE: target 30 seconds; explicit final interval 25 to 40 seconds')
    assert 'target_sec' not in req['conversation_policy']['facts']
    assert req['prompt'].count(req['output_contract']['marker'])==1

def test_live_and_get_only_resume(tmp_path):
    c=Client()
    r=s.live_probe(c,tmp_path,allow_new=True)
    assert r['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS' and r['get_only_reuse']
    assert s.live_probe(c,tmp_path)==r
    assert sum(m=='POST' for m,p in c.calls)==1
    assert (tmp_path/'verified_result.json').is_file()

@pytest.mark.parametrize('kind,state',[('no_turn','FOLLOWUP_NOT_VERIFIED_NO_RESEND'),('wrong_facts','RESULT_FACT_MISMATCH_NO_RESEND'),('review','REVIEW_REQUIRED_NO_RESEND'),('unknown','UNKNOWN_NO_RESEND')])
def test_nonpass_does_not_resend(tmp_path,kind,state):
    c=Client(kind=kind)
    assert s.live_probe(c,tmp_path,allow_new=True)['state']==state
    assert s.live_probe(c,tmp_path,allow_new=True)['state']==state
    assert sum(m=='POST' for m,p in c.calls)==1
    assert not (tmp_path/'verified_result.json').exists()

def test_reply_hash_tamper_rejected(tmp_path):
    c=Client(kind='tampered_reply')
    with pytest.raises(RouteError,match='REPLY_HASH'):
        s.live_probe(c,tmp_path,allow_new=True)

def test_safe_pre_send_resume_same_logical_job(tmp_path):
    c=Client(pre_send=True)
    assert s.live_probe(c,tmp_path,allow_new=True,allow_pre_send_recovery=True)['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS'
    assert c.retry_count==1
    assert sum(m=='POST' and p=='/v1/hf16/text/jobs' for m,p in c.calls)==1

def test_no_new_without_authorization(tmp_path):
    c=Client()
    with pytest.raises(RouteError,match='AUTHORIZATION_REQUIRED'):s.live_probe(c,tmp_path)
    assert c.calls==[]

def test_ambiguous_retry_not_repeated(tmp_path,monkeypatch):
    c=Client(pre_send=True)
    orig=c._request
    def broken(method,path,**kw):
        if method=='POST' and path.endswith('/retry'):
            c.retry_count+=1
            raise TimeoutError()
        return orig(method,path,**kw)
    monkeypatch.setattr(c,'_request',broken)
    with pytest.raises(TimeoutError):s.live_probe(c,tmp_path,allow_new=True,allow_pre_send_recovery=True)
    assert s.live_probe(c,tmp_path,allow_pre_send_recovery=True)['state']=='PRE_SEND_RETRY_ALREADY_CLAIMED_NO_RESEND'
    assert c.retry_count==1


def test_successor_probe_is_distinct_and_keeps_old_identity():
    old=s.probe_request()
    new=s.probe_request('BOUNDARY_FIX')
    assert old['id']=='ac6d43cf1da0d9aa83c695fd55568281a68f56b4de49225eb0db1e362490acb9'
    assert new['id']!=old['id'] and new['output_contract']!=old['output_contract']
    assert new['conversation_policy']['facts']['language']=='English'
    assert '30 to 45 seconds' in new['conversation_policy']['facts']['duration_policy']


def test_successor_no_new_without_authorization(tmp_path):
    c=Client()
    with pytest.raises(RouteError,match='AUTHORIZATION_REQUIRED'):
        s.live_probe(c,tmp_path,generation='BOUNDARY_FIX')
    assert not c.calls


def test_successor_live_and_get_only_reuse(tmp_path):
    c=Client()
    c.raw=json.dumps(s.probe_request('BOUNDARY_FIX')['conversation_policy']['facts']).encode()
    r=s.live_probe(c,tmp_path,allow_new=True,generation='BOUNDARY_FIX')
    assert r['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS'
    assert s.live_probe(c,tmp_path,generation='BOUNDARY_FIX')==r
    assert sum(m=='POST' for m,p in c.calls)==1


def test_terminal_diagnostic_no_raw_response_or_secret(tmp_path):
    c=Client(kind='unknown')
    s.live_probe(c,tmp_path,allow_new=True)
    r=link.load(tmp_path/'terminal_diagnostic.json')
    assert r['state']=='UNKNOWN' and r['send_boundary'] is True
    assert r['safe_retry'] is False and r['followup_claims']==0
    assert 'text' not in r and 'prompt' not in r and 'native_artifact' not in r


def test_terminal_diagnostic_malformed_details_are_bounded():
    c=Client(kind='unknown')
    q=s.probe_request()
    c._request('POST','/v1/hf16/text/jobs',json=q)
    r=c._request('GET','/v1/hf16/text/jobs/'+q['id'])
    r.update(error='raw secret with spaces',error_detail={'frames':[None,{'module':'engine.py','function':'ensure_page','line':874,'raw':'secret'}],'file':'C:\\private\\secret'})
    d=s.terminal_diagnostic(q,r)
    assert d['error'] is None and d['error_detail']['file'] is None
    assert d['frames']==[{'module':'engine.py','function':'ensure_page','line':874}]


def test_readiness_probe_identity_distinct():
    ids={s.probe_request(g)['id'] for g in ('ORIGINAL','BOUNDARY_FIX','READINESS_RECHECK')}
    assert len(ids)==3

def test_readiness_recheck_probe_get_only_reuse(tmp_path):
    c=Client()
    c.raw=json.dumps(s.probe_request('READINESS_RECHECK')['conversation_policy']['facts']).encode()
    r=s.live_probe(c,tmp_path,allow_new=True,generation='READINESS_RECHECK')
    assert r['state']=='SAME_THREAD_FACTS_AND_RESULT_PASS'
    assert s.live_probe(c,tmp_path,generation='READINESS_RECHECK')==r
    assert sum(m=='POST' for m,p in c.calls)==1
