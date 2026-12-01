import copy,json,zipfile,hashlib
from pathlib import Path
import pytest
from app import hf16_direction as d,hf16_rules as r,native,dialogue_r7
from app.storage import Store
from test_r8_engine import make,FakeMuse
from app.r8_engine import Engine


def context(multi=False,measured=False):
    c={'project_id':'P','shot_id':'SH','duration_ms':1000,'environment_id':'ENV','environment':{'name':'stall','description':'counter'},'style':'3D','actors':{'A':{'name':'A','description':'boy'},'B':{'name':'B','description':'woman'}},'locked_dialogue':[{'id':'D1','actor':'A','text':'Đây','language':'vi-VN','s':0,'e':300,'delivery':'gentle'}], 'capabilities':{'multi_speaker':{'status':'MEASURED_LOCAL' if measured else 'UNMEASURED','supported':measured}},'required_tracks':list(d.PARTS)}
    if multi:c['locked_dialogue'].append({'id':'D2','actor':'B','text':'Cảm ơn','language':'vi-VN','s':400,'e':950,'delivery':'gentle'})
    c['input_sha256']=r.digest(c);return c

def plan(c):
    dur=c['duration_ms'];obj={'schema':d.SCHEMA,**{k:c[k] for k in ('project_id','shot_id','duration_ms','environment_id','input_sha256')},'purpose':'Return the wallet','actors':{},'props':[],'camera':[{'s':0,'e':dur,'v':'Medium two-shot, fixed'}],'dialogue':copy.deepcopy(c['locked_dialogue']),'constraints':['Only one wallet; preserve the exact wardrobe and dialogue.']}
    for a in c['actors']:
        tracks={p:[{'s':0,'e':dur,'v':'Stable explicit planned '+p}] for p in d.PARTS}
        mouth=[];end=0
        for line in c['locked_dialogue']:
            if line['actor']!=a:continue
            if line['s']>end:mouth.append({'s':end,'e':line['s'],'v':'SILENT'})
            mouth.append({'s':line['s'],'e':line['e'],'v':'SPEAKING:'+line['id']});end=line['e']
        if end<dur:mouth.append({'s':end,'e':dur,'v':'SILENT'})
        tracks['mouth']=mouth;obj['actors'][a]=tracks
    return obj

def prop(segments,id='PROP_WALLET'):
    return {'id':id,'description':'brown wallet','tracks':segments}
def state(s,e,actor=None,st='held',part='right_hand'):
    return {'s':s,'e':e,'v':{'state':st,'contacts':[{'actor':actor,'part':part}] if actor else [],'location':'counter','cause':'planned action'}}


def test_subsecond_and_multiple_speakers():
    c=context(True,True);p=plan(c);p['actors']['A']['right_hand']=[{'s':0,'e':125,'v':'Reach'},{'s':125,'e':1000,'v':'Rest'}]
    assert d.validate(c,p)==[];assert '0–125 ms Reach' in d.compile_prompt(c,p)
    c2=context(True,False);assert d.validate(c2,plan(c2))==[]  # V8.6: untested is advisory, not a hard cap

def test_gap_and_exact_dialogue():
    c=context();p=plan(c);p['actors']['A']['left_foot'][0]['s']=100;p['dialogue'][0]['text']='changed';p['actors']['B']['mouth'][0]['v']='SPEAKING:D1'
    e=d.validate(c,p);assert {'TIME.01','VOICE.01'}<={x['rule_id'] for x in e}

def test_contact_overlap_supported_and_free_motion():
    c=context();p=plan(c);p['props']=[prop([state(0,200,'A'),state(200,400,None,'supported'),state(400,1000,'B')])];assert not d.validate(c,p)
    p['props']=[prop([state(0,500,'A'),state(500,1000,'B')])];assert any('Direct holder' in e['message'] for e in d.validate(c,p))
    p['props']=[prop([state(0,200,'A'),state(200,400,None,'free_motion'),state(400,1000,'B')])];assert not d.validate(c,p)
    p['props']*=2;assert any('Duplicate prop ID' in x['message'] for x in d.validate(c,p))

def test_contact_empty_and_consumed():
    c=context();p=plan(c);p['actors']['A']['right_hand'][0]['v']='EMPTY';p['props']=[prop([state(0,500,'A'),state(500,700,None,'consumed'),state(700,1000,None,'supported')])];e=d.validate(c,p);assert any('empty' in x['message'] for x in e);assert any('reappear' in x['message'] for x in e)

class FakeGPT:
    def __init__(self,pass_at=None,interrupt_at=None):self.calls=[];self.pass_at=pass_at;self.interrupt_at=interrupt_at
    def run(self,task,payload,instruction):
        self.calls.append((task,payload));i=payload['attempt']
        if i==self.interrupt_at:raise RuntimeError('transport unknown')
        if i==self.pass_at:return plan(payload['direction_input'])
        return {'bad':True}

def test_repair_five_and_restart(tmp_path):
    c=context();g=FakeGPT(5);j=d.DirectionJournal(tmp_path);obj,prompt=j.run(c,g);assert len(g.calls)==6 and len(j.rows(c['input_sha256']))==6;assert g.calls[-1][0]=='DIRECTION_FIX';assert g.calls[-1][1]['findings'];assert g.calls[-1][1]['max_corrections']==5
    g2=FakeGPT();assert d.DirectionJournal(tmp_path).run(c,g2)[0]==obj;assert not g2.calls

def test_exhaustion_and_no_reset(tmp_path):
    c=context();g=FakeGPT();j=d.DirectionJournal(tmp_path)
    with pytest.raises(ValueError,match='5 corrections'):j.run(c,g)
    assert len(g.calls)==6 and j.rows(c['input_sha256'])[-1]['state']=='BLOCKED'
    g2=FakeGPT(0)
    with pytest.raises(ValueError,match='5 corrections'):d.DirectionJournal(tmp_path).run(c,g2)
    assert not g2.calls

def test_interrupted_same_attempt(tmp_path):
    c=context();j=d.DirectionJournal(tmp_path);g=FakeGPT(interrupt_at=2)
    with pytest.raises(RuntimeError):j.run(c,g)
    assert [x['state'] for x in j.rows(c['input_sha256'])]==['REJECTED','REJECTED','REQUESTED']
    g2=FakeGPT(2);assert d.DirectionJournal(tmp_path).run(c,g2)[0]['shot_id']=='SH';assert len(g2.calls)==1 and g2.calls[0][1]['attempt']==2

def test_route_all_current_tasks_and_manifest():
    for task in ('SCREENPLAY','SHOT_DIRECTION','DIRECTION_FIX','REVIEW_SHOTS','EDIT_DECISION','PICTURE_REVIEW','MUSIC_SPOTTING','MIX_GAIN','FINAL_REVIEW'):
        b=r.route(task);assert len(b['rules'])>=2;h=b.pop('bundle_sha256');assert h==r.digest(b)
    with pytest.raises(ValueError):r.route('NOT_A_TASK')
    root=Path(__file__).resolve().parents[1];a=root/'workflows/GPT2API_V80.zip';assert a.read_bytes()==(root/'gateway_gpt2api/workflow_v80.zip').read_bytes()
    with zipfile.ZipFile(a) as z:
        for row in z.read('SHA256SUMS.txt').decode().splitlines():
            h,n=row.split(None,1);assert hashlib.sha256(z.read(n)).hexdigest()==h
        assert b'HF16' in z.read('HF16_CORE.md') or b'V8.0' in z.read('HF16_CORE.md')

def test_actual_store_gate_no_muse(tmp_path):
    db,pid=make(tmp_path);sh=db.shots(pid)[0];c=d.context_for(db,pid,sh);assert c['locked_dialogue'][0]['actor'] in c['actors'];assert not d.validate(c,plan(c))
    g=FakeGPT();m=FakeMuse();e=Engine(db,tmp_path,pid,'','film',m,direction_gpt=g)
    state,errors=e.step();assert state=='BLOCKED' and len(g.calls)==6 and not m.calls;assert '5 corrections' in ' '.join(errors);db.close()

def test_new_request_real_bundle_and_legacy_contract(tmp_path):
    db=Store(tmp_path/'studio.db');pid=db.create_project('HF16','Idea',language='vi-VN');p=tmp_path/'request.zip';native.export_request(db,pid,p,workflow='V7',skill_v8=True)
    with zipfile.ZipFile(p) as z:
        t=json.loads(z.read('task.json'));assert t['workflow_version']=='7.0' and t['dialogue_policy']['multi_speaker_verified'] is False;assert 'context/hf16_rule_bundle.json' in z.namelist();assert 'context/github_sources.json' not in z.namelist()
    db.close()



def test_recipe_direction_context_pins_guidance_without_changing_locks(tmp_path,monkeypatch):
    from app import gpt_gateway_link as link
    from app.cp07_studio_candidate import owner_path
    from test_ufs_curated_recipe import production_owner
    db,pid=make(tmp_path)
    try:
        sh=db.shots(pid)[0];baseline=d.context_for(db,pid,sh)
        owner=production_owner()
        old={k:v for k,v in owner.items() if k!='ufs_production_reference_version'}
        link.save(owner_path(tmp_path,pid),old)
        assert d.context_for(db,pid,sh)==baseline
        link.save(owner_path(tmp_path,pid),owner)
        monkeypatch.setattr('app.cp07_studio_candidate.read_owner',lambda *_:owner)
        current=d.context_for(db,pid,sh)
        assert set(current['ufs_recipe_reference']['stage_guidance'])=={'shot_direction','keyframe','video','continuity'}
        assert current['ufs_recipe_reference']['dispatch_authorized'] is False
        assert current['input_sha256']!=baseline['input_sha256']
        assert {k:v for k,v in current.items() if k not in ('ufs_recipe_reference','input_sha256')}=={k:v for k,v in baseline.items() if k!='input_sha256'}
        assert current['input_sha256']==r.digest({k:v for k,v in current.items() if k!='input_sha256'})
        assert not d.validate(current,plan(current))
        assert d.context_for(db,pid,sh)==current
        assert not db.jobs(pid)
    finally:db.close()
