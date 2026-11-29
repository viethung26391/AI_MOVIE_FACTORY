import json,copy,shutil,subprocess
from fractions import Fraction
import pytest
from app import hf16_dynamic as dyn,hf16_p323 as core,hf16_rules as rules,hf16_skill_pro as skill,hf16_direction as direction,hf16_screenplay_review as review,hf16_revision as revision,hf16_research as research,hf16_adaptive as adaptive,dialogue_r7 as dialogue,gpt_gateway_link as link,hf15_render
from test_hf16_direction import context,plan
from test_r7_dialogue import setup,write_package,import_result

@pytest.mark.parametrize('task',['SCREENPLAY','SCRIPT_DOCTOR','SCRIPT_CRITIC','SCREENPLAY_REVISION','MASTER_QC','SHOT_DIRECTION','DIRECTION_FIX','REVIEW_SHOTS','EDIT_DECISION','MUSIC_SPOTTING','FACT_AUDIT'])
def test_route(task,tmp_path):
    c=skill.capsule(task,tmp_path);assert c['task']==rules.route(task)['task']==core.task_name(task)
    for r in c['references']:assert core.sha(r['text'].encode())==r['text_sha256']
    rec=core.skill_receipt(c,json.dumps(c,sort_keys=True,ensure_ascii=False,separators=(',',':')));assert rec['present_in_outbound_prompt']
    assert not core.skill_receipt(c,'URLs only')['present_in_outbound_prompt']
    if c['references']:
        r=c['references'][0];out=core.audit_usage({'skill_usage':[{'reference_id':r['id'],'technique':'test','applied_to':'shot','source_excerpt':r['text'][:10]},{'reference_id':'unknown','technique':'test','applied_to':'shot'}]},rec,c)
        assert [x['status'] for x in out]==['REFERENCE_DELIVERED_QUOTE_MATCH_APPLICATION_UNVERIFIED','UNSUPPORTED_REFERENCE_OR_INCOMPLETE']

def test_cached_original(tmp_path):
    repo='wuwangzhang1216/DirectorSKILL';commit='a'*40;parent=tmp_path/'github_skills'/repo.replace('/','__');root=parent/commit;root.mkdir(parents=True);(parent/'current.txt').write_text(commit)
    doc=b'Offline synthetic craft fixture, NOT upstream';lic=b'Synthetic license fixture';(root/'SKILL.md').write_bytes(doc);(root/'LICENSE.txt').write_bytes(lic);(root/'SOURCE.json').write_text(json.dumps({'repo':repo,'commit':commit,'license':'MIT','files':{'SKILL.md':core.sha(doc),'LICENSE.txt':core.sha(lic)},'status':'ORIGINAL_FETCHED','retrieved_at':'2026-11-27'}))
    assert any(x['text']==doc.decode() for x in skill.capsule('SHOT_DIRECTION',tmp_path)['references']);(root/'SKILL.md').write_bytes(b'tamper');assert all(x['text']!=doc.decode() for x in skill.capsule('SHOT_DIRECTION',tmp_path)['references'])

def test_aba():
    c=context(True,False);c['locked_dialogue'][1]['e']=700;c['locked_dialogue'].append(dict(c['locked_dialogue'][0],id='D3',s=800,e=950,text='Được'));c.pop('input_sha256');c['input_sha256']=rules.digest(c);p=plan(c);assert direction.validate(c,p)==[];assert all(x in direction.compile_prompt(c,p) for x in ('Đây','Cảm ơn','Được'))
    c['locked_dialogue']=[];c.pop('input_sha256');c['input_sha256']=rules.digest(c);assert direction.validate(c,plan(c))==[]

def test_multi_turn_import(tmp_path):
    db,pid,t,p,docs=setup(tmp_path,'en-US');s=p['scenes'][0];sh=p['shots'][0];d=s['dialogues'][0];d.update(text='Wait here while I check the watch.',shot_start_ms=0,shot_end_ms=3500);s['dialogues']=[d,dict(d,dialogue_id='D002',text='Look at how those hands move backward.',shot_start_ms=4000,shot_end_ms=7500)];sh['audio']['dialogue_ids']=['D001','D002'];sh['prompt']='Mai says Wait here while I check the watch. Then says Look at how those hands move backward.';p['dialogue_review']['coverage_exceptions']={'S01E01':'Purposeful reaction and silence'};prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop);sh=db.shots(pid)[0];assert [x['dialogue_id'] for x in dialogue.locked(sh)]==['D001','D002'];db.close()

def pilot():
    p={'project_id':'MOV_4AF69AA540','scenes':[],'shots':[]}
    for i in range(3):
        s=f'P{i}';p['scenes'].append({'key':s,'episode_id':'E01','dialogues':[]})
        for j,n in enumerate([6000,9000,8000,7000,10000,6000,7000,7000]):p['shots'].append({'key':f'S{i}_{j}','scene_key':s,'estimated_seconds':10,'continuity_in':'CUT_IN_MS=0','continuity_out':f'CUT_OUT_MS={n}','audio':{'dialogue_ids':[]}})
    return p

def test_budget():
    p=pilot();b=dyn.budget(p,180000,True);assert (b['source_ms'],b['keep_ms'],b['reserve_ms'])==(240000,180000,60000);assert all(x['keep_ms']==60000 for x in b['parts'].values());p['shots'][0]['continuity_out']='CUT_OUT_MS=7000';p['shots'][8]['continuity_out']='CUT_OUT_MS=5000'
    with pytest.raises(ValueError,match='part duration'):dyn.budget(p,180000,True)

@pytest.mark.parametrize('n,state',[(110,'PASS'),(111,'WARNING'),(120,'WARNING'),(121,'REVIEW_REQUIRED'),(130,'REVIEW_REQUIRED'),(131,'FAIL')])
def test_tolerance(n,state):assert adaptive.timing(n,100,0,1000)['status']==state

def test_frames(tmp_path,monkeypatch):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):pytest.skip('FFmpeg unavailable')
    f=tmp_path/'source.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=64x64:r=10:d=10','-c:v','libx264','-threads','1',str(f)],check=True,timeout=30)
    p=pilot();h=core.sha(f.read_bytes());inv={'schema':'test','project_id':p['project_id'],'episode':'E01','revision':2,'target_ms':180000,'part_targets':{s['key']:60000 for s in p['scenes']},'shots':[]};edl={k:inv[k] for k in ('schema','project_id','episode','revision')};edl['clips']=[]
    for s in p['shots']:
        inv['shots'].append({'shot_id':s['key'],'scene_id':s['scene_key'],'duration_ms':10000,'path':str(f),'sha256':h,'uncertain_audio':False,'locked_dialogue':[],'aligned_dialogue':[]});edl['clips'].append({'shot_id':s['key'],'sha256':h,'in_ms':0,'out_ms':dyn.interval(s)['keep_ms'],'reason':'offline test'})
    fps,n,w,hh=hf15_render.probe_frames(f);assert (fps,n)==(Fraction(10),100);monkeypatch.setattr(hf15_render,'probe_frames',lambda _: (fps,n,w,hh));norm,frames,*_=hf15_render.prepare(inv,edl,'STRICT');assert sum(x['end_frame_exclusive']-x['start_frame'] for x in frames)==1800;r=dyn.cut_evidence(frames[:1],fps,tmp_path/'seams');assert [x['frame_index'] for x in r['frames']]==[0,59]
    inv['shots'][0]['aligned_dialogue']=[{'start_ms':100,'end_ms':6500}]
    with pytest.raises(ValueError,match='chạm thoại'):hf15_render.prepare(inv,edl,'STRICT')

def test_revision(tmp_path):
    db,pid,t,p,docs=setup(tmp_path,'en-US');prop=import_result(db,write_package(tmp_path/'result.zip',p,docs));db.apply_proposal(pid,prop);snap=review.snapshot(db,pid,prop);ids=[x['id'] for x in db.shots(pid)];old=revision.original_docs(db,pid,prop);src=tmp_path/'gpt2api_link'/pid/('a'*32);src.mkdir(parents=True);raw=(tmp_path/'req.zip').read_bytes();(src/'REQUEST.zip').write_bytes(raw);link.save(src/'research_pack.json',{'schema':research.SCHEMA,**{k:snap['identity'][k] for k in ('project_id','request_id','base_revision')},'request_sha256':link.sha(raw),'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]})
    sc=snap['plan']['scenes'][0];sh=snap['plan']['shots'][0];r={'schema':revision.SCHEMA,'parent_sha256':review.digest(snap),'changes':{'scenes':{sc['key']:{'script':sc['script']+' New reaction.'}},'shots':{sh['key']:{'prompt':sh['prompt']+' A reaction.','continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(sh['estimated_seconds']*1000)}},'voices':{},'documents':{'script/screenplay.md':old['script/screenplay.md']+'\nNew reaction.'}}};report={'snapshot_sha256':review.digest(snap),'identity':snap['identity'],'review':{'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Test','findings':[{'scene_key':sc['key'],'shot_key':sh['key'],'severity':'NOTE','reason_vi':'Test','suggestion_en':'Reaction'}]}}
    class G:
        def run(self,*a):return r
    path,rec=revision.create(db,snap,report,[0],'test',G());assert rec['audit']['state']=='NOT_REQUIRED' and db.project(pid)['revision']==snap['identity']['current_revision'];new=revision.apply(db,path);assert [x['id'] for x in db.shots(pid)]==ids and len(db.proposals(pid))==2
    with pytest.raises((ValueError,link.LinkError)):revision.apply(db,path)
    back=revision.rollback(db,pid,new);assert revision.original_docs(db,pid,back)==old;db.close()
