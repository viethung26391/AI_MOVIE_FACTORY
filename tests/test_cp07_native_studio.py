"""A3B explicit fresh-project native screenplay, real local compiler, fake I/O."""
import base64,json
import pytest
from app.storage import Store
from app import gpt_gateway_link as link
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_studio_candidate import execute,read_owner,ensure_fresh,current_path
from app.cp07_native_output import VERSION,PROTOCOL
from app.cp07_production_policy import normalize
from app.cp07_unified_router import RouteError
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
        assert len(list(native.glob('*/*.json')))==(5 if refuse else 6)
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
