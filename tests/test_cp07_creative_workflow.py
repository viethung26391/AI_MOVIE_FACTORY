"""Real Studio owner, compiler and simulated Gateway; no network."""
import base64,json
import pytest
from app import gpt_gateway_link as link
from app.storage import Store
from app.cp07_runtime import RuntimeEndpoints
from app.cp07_production_policy import normalize
from app.hf16_ai_router import MuseText
from app.cp07_studio_candidate import execute,read_owner
from app.cp07_unified_router import RouteError
from app.cp07_creative_workflow import VERSION,AUTHOR,MAP
from app.cp07_native_monitor import rows
from test_cp07_native_studio import Native
from test_cp07_studio_candidate import REFUSAL_VI
from test_cp07_markdown_draft_bridge import example
from test_hf16_p326 import ADVICE

class Creative(Native):
    def __init__(self,*a,refuse=False,**kw):
        super().__init__(*a,**kw);self.reject=refuse;self.source=None
    def _request(self,method,path,**kw):
        if path.endswith('/capabilities'):
            return dict(super()._request(method,path,**kw),native_artifact_formats=['JSON_OBJECT','MARKDOWN'])
        if method=='POST':return super()._request(method,path,**kw)
        q=self.job;c=q['output_contract'];name=c['filename']
        if name.startswith(AUTHOR.lower()+'_'):
            _,r,m,_=example();raw=r['text'].encode();self.source=m
            if self.reject:return self.receipt(q,REFUSAL_VI,None,'CHAT_REFUSAL')
            return self.receipt(q,raw.decode(),raw)
        if name.startswith(MAP.lower()+'_'):
            assert self.source is not None
            return self.receipt(q,json.dumps(self.source))
        if name.startswith('scene_consultation_'):return self.receipt(q,json.dumps(ADVICE))
        return super()._request(method,path,**kw)
    def receipt(self,q,text,raw=None,source='BROWSER_DOWNLOAD'):
        c=q['output_contract'];r={'id':q['id'],'prompt_sha256':q['prompt_sha256'],
           'fingerprint':link.sha(json.dumps(q,sort_keys=True,ensure_ascii=False).encode()),
           'state':'COMPLETED','cleanup_pending':False,'output_contract':c,'text':text,
           'output_sha256':link.sha(text.encode()),'response_source':source}
        if source!='CHAT_REFUSAL':
            if raw is None:raw=text.encode()
            r['native_artifact']=dict(protocol=c['protocol'],format=c['format'],filename=c['filename'],
                bytes=len(raw),sha256=link.sha(raw),content_b64=base64.b64encode(raw).decode())
        return r

def runtime(home,pid,c,enabled=True,level='CINEMA MAX',native=True):
    t=MuseText(c,home,pid,home/'hf16'/pid/'runtime_studio'/'muse')
    return RuntimeEndpoints(home,pid,normalize('MUSE ONLY',creativity=level),
        {'MUSE':{'connection_id':'M1','transport':t,'ready':lambda:True}},
        native_screenplay=native,creative_markdown=enabled)

@pytest.mark.parametrize('reject',[False,True])
def test_creative_studio(tmp_path,reject):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('New original bird story','An original fictional bird finds a home.',language='en-US')
        c=Creative(tmp_path,pid,refuse=reject);rt=runtime(tmp_path,pid,c)
        out=execute(db,pid,rt)
        assert read_owner(tmp_path,pid)['creative_output_version']==VERSION
        assert out['state']==('REVIEW_REQUIRED' if reject else 'DRAFT_READY'),out
        assert [q['output_contract']['format'] for q in c.requests]==(['JSON_OBJECT','MARKDOWN'] if reject else ['JSON_OBJECT','MARKDOWN','JSON_OBJECT','JSON_OBJECT','JSON_OBJECT'])
        if reject:assert out['terminal_refusal']['job_id']==c.requests[-1]['id']
        else:
            assert out['collaboration']['source_mapping']['status']=='TECHNICALLY_MAPPED_NOT_APPROVED'
            assert out['collaboration']['gpt_draft']['scenes'][0]['script']=='Scene one: Bird lands.\n'
            assert any(x['semantic_state']=='MARKDOWN_RECEIVED' for x in rows(tmp_path,pid))
        assert not db.proposals(pid)
        count=len(c.requests)
        assert execute(db,pid,rt,resume=True)==out and len(c.requests)==count
        with pytest.raises(RouteError,match='CREATIVE_OUTPUT_OWNER_CHANGED'):
            execute(db,pid,runtime(tmp_path,pid,c,False),resume=True)
        assert len(c.requests)==count
    finally:db.close()

def test_native_and_level_required(tmp_path):
    c=Creative(tmp_path,'P')
    for kwargs in ({'native':False},{'level':'FAST'}):
        with pytest.raises(RouteError,match='CREATIVE_OUTPUT_REQUIRES'):
            runtime(tmp_path,'P',c,**kwargs)
    assert not c.requests

def test_old_owner_cannot_adopt_creative(tmp_path):
    db=Store(tmp_path/'studio.db')
    try:
        pid=db.create_project('Prior project','A prior story.',language='en-US')
        c=Native(tmp_path,pid,refuse=True)
        from test_cp07_native_studio import rt
        assert execute(db,pid,rt(tmp_path,pid,c,True))['state']=='REVIEW_REQUIRED'
        before=len(c.requests)
        with pytest.raises(RouteError,match='CREATIVE_OUTPUT_OWNER_CHANGED'):
            execute(db,pid,runtime(tmp_path,pid,c),resume=True)
        assert len(c.requests)==before
    finally:db.close()


def test_format_router_and_collector_metadata():
    from app.cp07_native_output import output_format,make_request
    from app.cp07_output_collector import contract,projections
    assert output_format(AUTHOR)=='MARKDOWN' and output_format(MAP)=='JSON_OBJECT'
    assert contract(AUTHOR)['wire_format']=='MARKDOWN'
    assert projections(AUTHOR,{'source_manifest':{}})==({},'MARKDOWN_RECEIPT_METADATA_ONLY')
    with pytest.raises(RouteError,match='NATIVE_TEXT_ONLY'):
        make_request('P','T',AUTHOR,{},'must use explicit creative adapter')
