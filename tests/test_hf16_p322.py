import json,copy
from pathlib import Path
import pytest
from app import hf16_screenplay_review as r,hf14_policy as policy,gpt_gateway_link as link
from test_r8_engine import make

class FakeGPT:
    def __init__(self):self.calls=[]
    def run(self,task,ctx,instr):
        self.calls.append((task,ctx));s=ctx['plan']['scenes'][0]['key'];sh=next(x['key'] for x in ctx['plan']['shots'] if x['scene_key']==s)
        return {'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Nhận xét thử','findings':[{'scene_key':s,'shot_key':sh,'severity':'NOTE','reason_vi':'Nhận xét','suggestion_en':'Consider a pause.'}],'skill_usage':[]}

def test_applied_snapshot_no_checkpoint_and_no_mutation(tmp_path):
    db,pid=make(tmp_path);row=db.proposals(pid)[0];before=db.one('SELECT * FROM proposals WHERE id=?',(row['id'],));rev=db.project(pid)['revision'];assert rev>row['base_revision']
    s=r.snapshot(db,pid,row['id']);assert s['identity']['proposal_state']=='APPLIED' and s['identity']['current_revision']==rev
    g=FakeGPT();out=r.doctor(s,g,tmp_path);assert out['status']=='ADVISORY_NOT_APPROVAL' and len(g.calls)==1
    assert r.doctor(s,None,tmp_path)==out and db.project(pid)['revision']==rev and db.one('SELECT * FROM proposals WHERE id=?',(row['id'],))==before
    assert not policy.script_approval(db,pid)
    db.close()

def test_approved_advisory(tmp_path):
    db,pid=make(tmp_path);prop=db.proposals(pid)[0]['id'];_,sha,_=policy.screenplay(db,pid,prop);path=tmp_path/'hf14'/pid/'script_review.json';policy.write(path,{'proposal':prop,'sha256':sha});before=path.read_bytes()
    snap=r.snapshot(db,pid,prop);r.doctor(snap,FakeGPT(),tmp_path);assert policy.script_approval(db,pid) and path.read_bytes()==before;db.close()

def test_invalid_report_never_saved(tmp_path):
    db,pid=make(tmp_path);snap=r.snapshot(db,pid,db.proposals(pid)[0]['id'])
    class Bad:
        def run(self,*a):return {'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'x','findings':[{'scene_key':'wrong'}]}
    with pytest.raises(ValueError):r.doctor(snap,Bad(),tmp_path)
    assert not r.report_path(tmp_path,snap).exists();db.close()

def test_shot_mapping_and_literal_html():
    plan={'scenes':[{'key':'a','title':'<tag>','dialogues':[{'dialogue_id':'d','text':'<b>literal</b>','speaker_key':'Leo','subtitle_vi':'Dịch & giữ'}]}],'shots':[{'key':'s','scene_key':'a','estimated_seconds':10,'action':'move','audio':{'dialogue_ids':['d','absent']},'camera':{'movement':'pan'}},{'key':'s2','scene_key':'a','audio':{}}]}
    groups=r.sections(plan);assert len(groups[0][1])==2 and groups[0][1][0][1][1]['missing'];s,shots=groups[0];sh,lines=shots[0]
    html=r.shot_html(s,sh,lines,{'Leo':'Leo'});assert '&lt;b&gt;literal&lt;/b&gt;' in html and 'Dịch &amp; giữ' in html and 'pan' in html and 'absent' in html
    assert 'Không có ID thoại' in r.shot_html(s,*shots[1],{})

def test_revision_bound_cache(tmp_path):
    db,pid=make(tmp_path);s=r.snapshot(db,pid,db.proposals(pid)[0]['id']);g=FakeGPT();r.doctor(s,g,tmp_path);new=copy.deepcopy(s);new['identity']['current_revision']+=1;r.doctor(new,g,tmp_path);assert len(g.calls)==2;db.close()
