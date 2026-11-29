"""Regression tests for the implemented first FIX01 slice. All network clients mocked."""
import copy,io,json,zipfile
from pathlib import Path
import pytest
from app import hf16_fix01 as f,hf16_collaboration as c,gpt_gateway_link as link,hf10_repair as pre
from app.hf11_repair import prepare_import
from test_hf16_p326 import GPT,Muse,DRAFT,ADVICE
from test_r7_dialogue import setup,write_package

def test_normalize_and_real_preflight(tmp_path):
    db,pid,t,plan,docs=setup(tmp_path)
    try:
        notes=['Một ghi chú','Giữ thoại và bối cảnh']
        plan['dialogue_review']['revision_notes']=notes
        src=Path(write_package(tmp_path/'raw.zip',plan,docs));raw=src.read_bytes()
        fixed,changes=f.normalize_draft(raw);assert changes and fixed!=raw
        with zipfile.ZipFile(io.BytesIO(raw)) as a,zipfile.ZipFile(io.BytesIO(fixed)) as b:
            old=json.loads(a.read('result.json'));new=json.loads(b.read('result.json'));old['dialogue_review']['revision_notes']='\n'.join(notes);assert old==new
            assert all(a.read(n)==b.read(n) for n in a.namelist() if n not in ('manifest.json','result.json'))
        out=Path(prepare_import(db,pid,src,'GPT2API',lambda *args,**kw:None));assert out.read_bytes()==fixed
        assert f.normalized_file(src)[0]==out and pre.preflight(db,pid,out)['ok'];assert not db.proposals(pid) and src.read_bytes()==raw
        assert f.normalize_draft(fixed)==(fixed,[])
    finally:db.close()

@pytest.mark.parametrize('notes',[[],[1],[''],{'note':'wrong'},None])
def test_unsafe_note_not_coerced(tmp_path,notes):
    db,pid,t,plan,docs=setup(tmp_path)
    try:
        plan['dialogue_review']['revision_notes']=notes;raw=Path(write_package(tmp_path/'raw.zip',plan,docs)).read_bytes();assert f.normalize_draft(raw)==(raw,[])
    finally:db.close()

def test_note_project_revision_isolation(tmp_path):
    f.save_note(tmp_path,'P1',2,'A');f.save_note(tmp_path,'P2',2,'B');assert f.read_note(tmp_path,'P1',2)=='A' and f.read_note(tmp_path,'P2',2)=='B' and f.read_note(tmp_path,'P1',3)==''
    with pytest.raises(ValueError):f.save_note(tmp_path,'../P1',2,'X')

@pytest.mark.parametrize('task,effort',[('SCREENPLAY','high'),('FACT_AUDIT','high'),('SHOT_DIRECTION','high'),('MUSIC_SPOTTING','medium'),('JSON_NORMALIZE','low')])
def test_routing(task,effort):
    assert f.choose_effort(task,'low',True)[0]==effort;assert f.choose_effort(task,'low',False)==('low','MANUAL')

def test_context_budget():
    assert f.budget_for_text('SCREENPLAY',1000)==512000
    assert f.budget_for_text('SCREENPLAY',1399999)==0
    with pytest.raises(ValueError,match='CONTEXT_PREFLIGHT'):f.budget_for_text('SCREENPLAY',1400000)

class TwoDraft(GPT):
    def run(self,task,ctx,prompt):
        draft=super().run(task,ctx,prompt);draft['scenes'].append({'id':'S02','script':'Second scene only','continuity':'Next room','priority':False});return draft

@pytest.mark.parametrize('mode,count',[('PRO',1),('CINEMA MAX',2)])
def test_specialist_sequence(mode,count,tmp_path):
    g=TwoDraft();m=Muse();ctx={'idea':'Test','user_note':'Natural acting'}
    r=c.consult(mode,g,m,tmp_path,tmp_path/'r',ctx)
    assert len(g.calls)==1 and len(m.calls)==count and len(r['muse_proposal'])==count
    for i,(_,_,kw) in enumerate(m.calls):
        prompt=kw['json']['messages'][0]['content'];assert len(prompt.encode())<=12000 and 'Natural acting' in prompt
        assert ('Second scene only' in prompt)==(i==1)
    assert c.consult(mode,g,m,tmp_path,tmp_path/'r',ctx)==r and len(g.calls)==1 and len(m.calls)==count

class RawMuse(Muse):
    def __init__(self,text):super().__init__();self.text=text
    def _request(self,*args,**kw):
        self.calls.append((args,kw));return {'id':'x','choices':[{'finish_reason':'stop','message':{'content':self.text}}]}

def test_raw_advice_is_unverified_and_saved(tmp_path):
    m=RawMuse('Use a close-up after the pause.');r=c.consult('PRO',GPT(),m,tmp_path,tmp_path/'r',{'idea':'test'});a=r['muse_proposal'][0]['advice'];assert a['text']==m.text and a['status']=='UNVERIFIED_TEXT_FOR_GPT_REVIEW'
    rec=link.load(next((tmp_path/'r').glob('MUSE_*.json')));assert rec['response_text']==m.text and rec['account_id'] is None and not rec['account_verified']

def test_refusal_no_replay(tmp_path):
    m=RawMuse('Sorry, I can’t help you with this request right now.');g=GPT();ctx={'idea':'test'}
    with pytest.raises(ValueError,match='REFUSED'):c.consult('CINEMA MAX',g,m,tmp_path,tmp_path/'r',ctx)
    with pytest.raises(ValueError,match='không tự gửi lại'):c.consult('CINEMA MAX',g,m,tmp_path,tmp_path/'r',ctx)
    assert len(m.calls)==1 and len(g.calls)==1

def test_large_scene_not_sent(tmp_path):
    m=Muse();ctx={'scene':{'script':'x'*13000}}
    with pytest.raises(ValueError,match='MUSE_CONTEXT_PREFLIGHT'):c.muse_advice(m,tmp_path,tmp_path/'r',ctx,'Enrich')
    assert not m.calls

def test_active_tasks_all_projects(tmp_path):
    db,pid,t,plan,docs=setup(tmp_path)
    try:
        p2=db.create_project('Other','Other idea');db.start_progress(pid,'GPT2API','Kịch bản',pid);db.start_progress(p2,'MUSE','Shot','S01')
        rows,total=f.active_tasks(db,1);assert total==2 and len(rows)==1
    finally:db.close()


def test_probe_context_real_transport_mock(tmp_path):
    from app.hf15_auto import GPTTransport
    class Client:
        def catalog(self):return {'api_submissions':True,'paused':False,'gateway_id':'g'},[{'id':'a','connected':True,'models':[['m','M']]}],[]
        def call(self,path,body=None):
            if path=='/health':return {'gateway_id':'g'}
            if path=='/jobs':
                import re
                self.body=body;marks=re.findall(r'(?:FIRST|MIDDLE|LAST) MARKER=([a-f0-9]{16})',body['prompt']);self.answer=json.dumps(dict(zip(('first','middle','last'),marks)));return {'job_id':'a'*32}
            return {'id':'a'*32,'account':'a','model':'m','project':'P','kind':'TEXT','state':'COMPLETED','answer':self.answer}
    client=Client();g=GPTTransport(client,'a','m','high','P',tmp_path/'gpt');result=f.probe_gpt_context(g,256000,tmp_path);assert result['marker_match'] and len(client.body['prompt'].encode())<1400000
    with pytest.raises(ValueError,match='require a gateway change'):f.probe_gpt_context(g,5000000,tmp_path)


def test_pool_probe_and_sessions(tmp_path):
    class Client:
        def __init__(self):self.calls=0;self.sessions=[]
        def health(self):return {'gateway_models':{'data':[{}]}}
        def _request(self,*a,**kw):
            self.calls+=1;return {'choices':[{'finish_reason':'stop','message':{'content':'READY' if self.calls==1 else '{"status":"READY"}'}}]}
        def account_test(self,aid):self.sessions.append(aid);return {'ok':True}
    x=Client();r=f.muse_pool_probe(x,tmp_path);assert r['state']=='COMPLETED' and x.calls==2 and r['scope']=='POOL_ONLY_NOT_PER_ACCOUNT'
    r=f.muse_session_probes(x,[{'label':'Muse 1','gateway_account_id':'a'},{'label':'Muse 2','gateway_account_id':'b'},{'label':'Muse 3','gateway_account_id':'b'},{'label':'Muse 4'}],tmp_path)
    assert x.sessions==['a'] and [v['session'] for v in r['checks']]==['VALID','AMBIGUOUS_BINDING','AMBIGUOUS_BINDING','UNMAPPED']
    assert all(v['chat']=='NOT_TESTED' for v in r['checks'])


def test_zip_context_bound(tmp_path):
    from app import native,hf16_research
    db,pid,t,p,docs=setup(tmp_path)
    try:
        req=tmp_path/'v86.zip';native.export_request(db,pid,req,workflow='V7',skill_v8=True);r=f.context_preflight_zip(req.read_bytes(),Path(__file__).resolve().parents[1]/'workflows'/'GPT2API_V86.zip')
        assert r['gateway_text_limit_bytes']==1500000 and not r['model_context_verified']
    finally:db.close()
