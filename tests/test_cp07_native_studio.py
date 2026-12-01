"""A3B explicit fresh-project native screenplay, real local compiler, fake I/O."""
import base64,json
import pytest
from app.storage import Store
from app import gpt_gateway_link as link
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_studio_candidate import execute,read_owner,ensure_fresh,current_path
from app.cp07_native_output import VERSION,PROTOCOL,verify_result
from app.cp07_production_policy import normalize
from app.cp07_unified_router import RouteError,digest
from app.hf16_ai_router import MuseRefused
from app.hf16_ai_router import MuseText
from test_cp07_studio_candidate import Muse,REFUSAL_VI

class Native(Muse):
    def __init__(self,*a,refuse=False,**kw):
        super().__init__(*a,**kw);self.refuse=refuse;self.requests=[]
    def _request(self,method,path,**kw):
        if path.endswith('/capabilities'):
            return {'protocol':'HF16_TEXT_V1','max_prompt_bytes':512000,'native_artifact_protocol':PROTOCOL,
                    'native_artifact_formats':['JSON_OBJECT'],'native_artifact_max_bytes':1500000}
        if method=='POST':
            self.requests.append(kw['json'])
            return super()._request(method,path,**kw)
        r=super()._request(method,path,**kw)
        q=self.job;c=q['output_contract']
        r.update(fingerprint=link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode()),output_contract=c)
        if self.refuse and len(self.calls)==2:
            r.update(text=REFUSAL_VI,output_sha256=link.sha(REFUSAL_VI.encode()),response_source='CHAT_REFUSAL')
        else:
            raw=r['text'].encode()
            r.update(response_source='BROWSER_DOWNLOAD',native_artifact=dict(
                protocol=c['protocol'],filename=c['filename'],format=c['format'],
                bytes=len(raw),sha256=link.sha(raw),content_b64=base64.b64encode(raw).decode()))
        return r

def rt(home,pid,client,enabled):
    t=MuseText(client,home,pid,home/'hf16'/pid/'runtime_studio'/'muse')
    return RuntimeEndpoints.from_pool(home,pid,normalize('MUSE ONLY',creativity='FAST'),
        {'MUSE':{'connection_id':'M1','transport':t,'ready':lambda:True}}, {},native_screenplay=enabled)

@pytest.mark.parametrize('refuse',[False,True])
def test_native_owner_and_real_package(tmp_path,refuse):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New native film','An original fictional garden story.',language='en-US')
        m=Native(tmp_path,pid,refuse=refuse);r=rt(tmp_path,pid,m,True)
        out=execute(db,pid,r)
        assert out['state']==('REVIEW_REQUIRED' if refuse else 'DRAFT_READY'),out
        assert read_owner(tmp_path,pid)['native_output_version']==VERSION
        assert len(m.requests)==2 and all(q['output_contract']['format']=='JSON_OBJECT' for q in m.requests)
        assert not db.proposals(pid)
        native=tmp_path/'hf16'/pid/'native_text_v1'
        assert len(list(native.glob('*/request.json')))==2
        # Validate exact receipt semantics rather than counting unrelated JSON
        # files. P2B1 adds one hash-bound conversation event per terminal job
        # and a durable refusal receipt instead of an output artifact.
        claims=list(native.glob('*/request.json'))
        seen=set();refusals=0
        for claim in claims:
            folder=claim.parent
            saved=link.load(claim);req=saved['request']
            assert saved['sha256']==digest({k:v for k,v in saved.items() if k!='sha256'})
            seen.add(req['id'])
            status=link.load(folder/'status.json')
            assert status['id']==req['id'] and status['prompt_sha256']==req['prompt_sha256']
            assert status['state']=='COMPLETED'
            obs=status['conversation_observation']
            events=list(folder.glob('conversation_*.json'))
            assert len(events)==1
            assert events[0].name=='conversation_'+obs['event_sha256']+'.json'
            event=link.load(events[0])
            assert event['sha256']==obs['event_sha256']==digest({k:v for k,v in event.items() if k!='sha256'})
            assert event['job_id']==req['id']
            assert event['prompt_sha256']==req['prompt_sha256']
            assert event['fingerprint']==link.sha(json.dumps(req,sort_keys=True,ensure_ascii=False).encode())
            assert event['response_sha256']==status['output_sha256']==link.sha(event['text'].encode())
            assert not event['send_authorized'] and not event['approval_authorized']
            artifact=folder/req['output_contract']['filename']
            refusal_receipt=folder/'refusal_receipt.json'
            if status['semantic_state']=='REFUSED':
                refusals+=1
                assert obs['refusal_latched'] and not artifact.exists()
                receipt=link.load(refusal_receipt)
                assert receipt['output_sha256']==event['response_sha256']
                with pytest.raises(MuseRefused):verify_result(req,receipt)
            else:
                assert status['semantic_state']=='JSON_RECEIVED'
                assert not obs['refusal_latched'] and not refusal_receipt.exists()
                assert artifact.is_file() and link.sha(artifact.read_bytes())==status['artifact_sha256']
                assert json.loads(artifact.read_bytes().decode('utf-8-sig'))==json.loads(event['text'])
        assert seen=={q['id'] for q in m.requests}
        assert refusals==int(refuse)
        assert execute(db,pid,r,resume=True)==out and len(m.requests)==2
        with pytest.raises(RouteError,match='NATIVE_OUTPUT_OWNER_CHANGED'):
            execute(db,pid,rt(tmp_path,pid,m,False),resume=True)
        assert len(m.requests)==2
    finally:db.close()

def test_no_switch_for_existing_legacy_owner(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Old','Original fiction')
        m=Muse(tmp_path,pid);r=rt(tmp_path,pid,m,False)
        assert execute(db,pid,r)['state']=='DRAFT_READY'
        assert 'native_output_version' not in read_owner(tmp_path,pid)
        with pytest.raises(RouteError,match='NATIVE_OUTPUT_OWNER_CHANGED'):
            execute(db,pid,rt(tmp_path,pid,m,True),resume=True)
        assert len(m.calls)==2
    finally:db.close()

def test_native_only_screenplay_endpoint(tmp_path):
    r=rt(tmp_path,'P',Native(tmp_path,'P'),True)
    e=r.screenplay()
    assert e.native_output_version==VERSION
    assert e.core.endpoints['MUSE'].run_with_id is not None
    assert r.endpoints['MUSE'].run_with_id is None
    assert not list((tmp_path/'hf16'/'P').glob('native_text_v1'))

def test_native_history_not_fresh(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New','Original fiction')
        root=tmp_path/'hf16'/pid/'native_text_v1';root.mkdir(parents=True)
        (root/'receipt.json').write_text('{}')
        with pytest.raises(RouteError,match='EXISTING_HISTORY'):ensure_fresh(db,pid)
    finally:db.close()


class ConversationNative(Native):
    def _request(self,method,path,**kw):
        r=super()._request(method,path,**kw)
        if path.endswith('/capabilities'):
            from app.cp07_conversation_integration import VERSION as CV
            r.update(conversation_protocol=CV,conversation_max_turns=3,
                     conversation_exact_questions_v2=True,conversation_review_receipt_v1=True,
                     inline_json_receipt_v1=True)
        return r

def test_fresh_native_owner_negotiates_conversation_only_once(tmp_path,monkeypatch):
    from app.cp07_conversation_integration import VERSION as CV,EXACT_MODE
    monkeypatch.delenv('HUNGPV_CP07_FACT_CONVERSATION_PILOT',raising=False)
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New native film','An original fictional garden story.',language='en-US')
        m=ConversationNative(tmp_path,pid);runtime=rt(tmp_path,pid,m,True)
        out=execute(db,pid,runtime)
        assert out['state']=='DRAFT_READY',out
        owner=read_owner(tmp_path,pid)
        assert owner['conversation_version']==CV and owner['conversation_question_mode']==EXACT_MODE
        assert any(q.get('conversation_policy',{}).get('question_mode')==EXACT_MODE for q in m.requests)
        count=len(m.requests)
        assert execute(db,pid,runtime,resume=True)==out and len(m.requests)==count
        assert read_owner(tmp_path,pid)==owner
    finally:db.close()

def test_older_native_gateway_does_not_enable_conversation(tmp_path,monkeypatch):
    monkeypatch.delenv('HUNGPV_CP07_FACT_CONVERSATION_PILOT',raising=False)
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Old native gateway','An original fictional garden story.',language='en-US')
        m=Native(tmp_path,pid);runtime=rt(tmp_path,pid,m,True)
        assert execute(db,pid,runtime)['state']=='DRAFT_READY'
        assert 'conversation_version' not in read_owner(tmp_path,pid)
        assert all('conversation_policy' not in q for q in m.requests)
    finally:db.close()
