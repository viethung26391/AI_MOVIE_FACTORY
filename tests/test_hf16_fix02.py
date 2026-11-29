import copy,json,hashlib,zipfile
from pathlib import Path
import pytest
from app import hf16_direction as d,hf16_continuity as c,hf16_readable as view,hf16_rules as r,hf16_diagnostic as diag
from test_hf16_direction import context,plan,prop,state
from test_r8_engine import make

def incoming():
    ctx=context();prev=plan(ctx);prev['actors']['A']['right_hand'][0]['v']='Two fingertips touch the upper face of the brass handle.'
    prev['props']=[prop([state(0,1000,'A')],'PROP_SLATE_DRAWER')]
    nxt=copy.deepcopy(ctx);nxt['shot_id']='SH2';nxt['continuity_contract']={'mode':'CONTINUOUS','boundary':c.boundary(prev,'CUT_OUT_MS=850')};nxt['input_sha256']=r.digest({k:v for k,v in nxt.items() if k!='input_sha256'})
    obj=plan(nxt)
    for aid,tracks in nxt['continuity_contract']['boundary']['actors'].items():
        for part,v in tracks.items():obj['actors'][aid][part][0]['v']=v
    obj['props']=copy.deepcopy(prev['props']);return nxt,obj

def test_reproduce_q23_q24_hand_and_alias():
    ctx,obj=incoming();assert not d.validate(ctx,obj)
    bad=copy.deepcopy(obj);bad['actors']['A']['right_hand'][0]['v']='Two fingertips touch the lower face of the brass handle.';bad['props'][0]['id']='PROP_NEIGHBORING_SLATE_DRAWER'
    issues=d.validate(ctx,bad);assert any('right_hand' in e['path'] for e in issues);assert any('PROP_SLATE_DRAWER' in e['message'] for e in issues)
    with pytest.raises(ValueError,match='invalid direction'):d.compile_prompt(ctx,bad)
    assert 'INCOMING PLANNED SEAM' in d.compile_prompt(ctx,obj)

def test_then_and_physical_contact():
    ctx,obj=incoming();obj['actors']['A']['right_hand'][0]['v']+='\nTHEN: Close fingers around the same handle.'
    assert not d.validate(ctx,obj)
    obj['props'][0]['tracks'][0]['v']['contacts'][0]['part']='left_hand';assert any('contacts' in e['path'] for e in d.validate(ctx,obj))

def test_cut_sampling_and_discontinuous():
    x=context();o=plan(x);o['actors']['A']['head']=[{'s':0,'e':800,'v':'down'},{'s':800,'e':1000,'v':'up'}]
    assert c.boundary(o,'CUT_OUT_MS=800')['actors']['A']['head']=='down';assert c.boundary(o,'')['basis']=='SOURCE_END_FALLBACK_NOT_VERIFIED_SEAM'
    assert c.mode('seam','[DISCONTINUOUS: time jump]')=='DISCONTINUOUS'
    assert c.mode('seam','starts')=='CONTINUOUS';assert c.mode('end','start')=='UNCLASSIFIED'
    with pytest.raises(ValueError):c.boundary(o,'CUT_OUT_MS=1001')

def test_no_production_without_predecessor():
    with pytest.raises(ValueError,match='predecessor'):d.require_production_boundary({'continuity_contract':{'mode':'CONTINUOUS','boundary':None,'previous_shot_id':'SH1'}})
    d.require_production_boundary({'continuity_contract':{'mode':'DISCONTINUOUS','boundary':None}})

def test_repair_cross_shot_and_resume(tmp_path):
    ctx,obj=incoming();bad=copy.deepcopy(obj);bad['actors']['A']['right_hand'][0]['v']='Wrong hand state'
    class Fake:
        def __init__(self):self.calls=[]
        def run(self,t,p,i):
            self.calls.append((t,p));return bad if p['attempt']==0 else obj
    g=Fake();j=d.DirectionJournal(tmp_path);assert j.run(ctx,g)[0]==obj
    assert len(g.calls)==2 and g.calls[1][0]=='DIRECTION_FIX' and g.calls[1][1]['findings'][0]['rule_id']=='CROSS_SHOT.01'
    g2=Fake();assert d.DirectionJournal(tmp_path).run(ctx,g2)[0]==obj;assert not g2.calls

def test_readable_partial_and_direction():
    raw='prefix '+json.dumps({'key':'Q01','scene_key':'S','prompt':'x','estimated_seconds':10,'action':'walk','camera':'medium'})+' , {"key":"Q02"'
    result=view.readable_output(raw);assert 'Q01' in result and 'Q02' not in result and 'chưa kiểm định' in result
    assert 'Tay phải' in view.readable_output(json.dumps(plan(context())))

def test_workflow_v81_hashes_and_routing():
    root=Path(__file__).resolve().parents[1];a=root/'workflows/GPT2API_V81.zip';assert a.read_bytes()==(root/'gateway_gpt2api/workflow_v81.zip').read_bytes()
    with zipfile.ZipFile(a) as z:
        for l in z.read('SHA256SUMS.txt').decode().splitlines():
            h,n=l.split(None,1);assert hashlib.sha256(z.read(n)).hexdigest()==h
        assert b'[CONTINUOUS]' in z.read('WORKFLOW.md')
        assert b'PENDING_SOURCE_CONFIRMATION' in z.read('PRODUCTION_RELIABILITY.md')
    assert {'SCRIPT.DOCTOR.01','FACT.01'}<={x['id'] for x in r.route('SCREENPLAY')['rules']}
    assert 'CROSS_SHOT.01' in {x['id'] for x in r.route('SHOT_DIRECTION')['rules']}

def test_project_export_no_raw_db(tmp_path):
    db,pid=make(tmp_path);ctx=d.context_for(db,pid,db.shots(pid)[0]);o=plan(ctx);j=d.DirectionJournal(tmp_path);j.start(ctx,0);j.finish(ctx,0,o,[])
    other=copy.deepcopy(ctx);other['input_sha256']='a'*64;other['project_id']='OTHER';j.start(other,0)
    dest=diag.export(db,tmp_path,pid,tmp_path/'out.zip')
    with zipfile.ZipFile(dest) as z:
        rows=json.loads(z.read('direction/attempts.json'));assert len(rows)==1 and rows[0]['project']==pid
        status=json.loads(z.read('production/cp07_recovery_status.json'))
        assert status['checkpoint']['action'] in ('REVIEW_BLOCKING_ERRORS','CONTINUE_PRODUCTION','NO_SHOTS')
        assert 'sync_transactions' in status
        assert not any('sqlite' in n for n in z.namelist())
        for e in json.loads(z.read('manifest.json'))['files']:assert hashlib.sha256(z.read(e['path'])).hexdigest()==e['sha256']
    db.close()

def test_registry_reuse_exact_descriptor_not_fuzzy():
    ctx,obj=incoming();ctx['continuity_contract']['mode']='DISCONTINUOUS';ctx['known_prop_registry']=[{'id':'PROP_ORIGINAL','description':obj['props'][0]['description'],'source_shot':'SH1'}]
    assert any('PROP_ORIGINAL' in e['message'] for e in d.validate(ctx,obj))
    obj['props'][0]['description']='A second distinct brown wallet with silver clasp';assert not d.validate(ctx,obj)
