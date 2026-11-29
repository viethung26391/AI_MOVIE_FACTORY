import copy,json,zipfile
import pytest
from app import dialogue_r7 as d,native
from app.contracts import ContractError,sha256
from app.storage import Store
from app.bridge import import_result
from app.media import file_sha256
from examples.create_demo_r7_package import demo_r7
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

def set_line(plan,text,rate=3.5):
    line=plan['scenes'][0]['dialogues'][0];line['text']=text;line['units_per_second']=rate
    plan['shots'][0]['prompt']='Exact dialogue: '+text
    return line

def test_short_text_cannot_claim_long_timecode(tmp_path):
    db,pid,t,p,docs=setup(tmp_path)
    set_line(p,'Chào em.',1.5)
    with pytest.raises(ContractError,match='SMART DIALOGUE.*S01E01'):import_result(db,write_package(tmp_path/'bad.zip',p,docs))
    assert not db.proposals(pid);db.close()

def test_above_max_rejected(tmp_path):
    db,pid,t,p,docs=setup(tmp_path)
    set_line(p,'Khoan đã. Mình vừa sửa nó xong mà. Sao kim đồng hồ lại chạy ngược thế này? Lạ thật đấy! Đừng chạm vào.',3.5)
    with pytest.raises(ContractError,match='SMART DIALOGUE'):import_result(db,write_package(tmp_path/'bad.zip',p,docs))
    db.close()

def test_custom_policy_roundtrip_and_explicit_exception(tmp_path):
    db=Store(tmp_path/'studio.db');pid=db.create_project('test','test',language='vi-VN');rev=db.project(pid)['revision']
    d.set_policy(db,pid,'rich',65,72,True);assert db.project(pid)['revision']==rev+1
    db.close();db=Store(tmp_path/'studio.db');native.export_request(db,pid,tmp_path/'req.zip',workflow='V7')
    with zipfile.ZipFile(tmp_path/'req.zip') as z:t=json.loads(z.read('task.json'))
    assert t['dialogue_policy']['target_percent']==[65,72] and t['dialogue_policy']['allow_coverage_exception'] is True
    p,docs=demo_r7(t);set_line(p,'Chào em.',3.)
    with pytest.raises(ContractError,match='SMART DIALOGUE'):d.validate_plan(copy.deepcopy(p),t['dialogue_policy'])
    p['dialogue_review']['coverage_exceptions']={'S01E01':'Mai im lặng nhìn đồng hồ vỡ, khoảng lặng cần cho cú sốc.'}
    prop=import_result(db,write_package(tmp_path/'valid.zip',p,docs));db.apply_proposal(pid,prop)
    sh=db.shots(pid)[0];assert json.loads(sh['production_json'])['speech_budget']['estimated_percent']<65
    assert 'Do not stretch vowels' in d.prompt_for(sh)
    db.close()

@pytest.mark.parametrize('mode,lang,bounds',[('auto','vi-VN',[0,100]),('silent','vi-VN',[0,0]),('rich','none',[0,0])])
def test_fixed_modes(tmp_path,mode,lang,bounds):
    db=Store(tmp_path/'studio.db');pid=db.create_project('test','test',language=lang);d.set_policy(db,pid,mode,20,90,True)
    pol=d.policy(db,pid);assert pol['target_percent']==bounds and not pol['allow_coverage_exception'];db.close()

def test_invalid_range_no_revision_change(tmp_path):
    db=Store(tmp_path/'studio.db');pid=db.create_project('test','test');rev=db.project(pid)['revision']
    with pytest.raises(ContractError):d.set_policy(db,pid,'rich',90,20)
    assert db.project(pid)['revision']==rev;db.close()

def test_per_episode_not_global(tmp_path):
    db,pid,t,p,docs=setup(tmp_path)
    sc=copy.deepcopy(p['scenes'][0]);sh=copy.deepcopy(p['shots'][0]);sc['key']='other_scene';sc['episode_id']='S01E02';sc['dialogues']=[];sh['key']='other_shot';sh['scene_key']=sc['key'];sh['audio']['dialogue_ids']=[];p['scenes'].append(sc);p['shots'].append(sh)
    with pytest.raises(ContractError,match='S01E02'):d.validate_plan(p,t['dialogue_policy'])
    db.close()

def test_legacy_policy_semantics_preserved(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);pol={k:v for k,v in t['dialogue_policy'].items() if k not in ('coverage_engine','allow_coverage_exception')};p['dialogue_policy']=pol;set_line(p,'Chào em.',1.5)
    p['shots'][0]['speech_budget']={'fake':True};d.validate_plan(p,pol);assert 'speech_budget' not in p['shots'][0] and p['planned_speech_percent']>80
    db.close()

def test_estimated_and_measured_separate(tmp_path):
    db,pid,t,p,docs=setup(tmp_path);prop=import_result(db,write_package(tmp_path/'res.zip',p,docs));db.apply_proposal(pid,prop)
    sh=db.shots(pid)[0];report=lambda:d.project_coverage(db.scenes(pid),db.shots(pid),db.many('SELECT * FROM r7_audio WHERE project_id=?',(pid,)))[0]
    r=report();assert 70<=r['estimated_percent']<=80 and r['declared_percent']>80 and r['asr_percent'] is None
    media=tmp_path/'mock.mp4';media.write_bytes(b'fake media test only');db.set_shot_media(pid,sh['id'],media,file_sha256(media));sh=db.shot(pid,sh['id'])
    qc=d.compare(d.locked(sh),[{'start':0.2,'end':1.2,'text':'Khoan đã.'}],8,'vi',d.COVERAGE_ENGINE)
    assert 'SHORT_SPEECH_ESTIMATE' in qc['flags'];qc.update(media_hash=file_sha256(media),prompt_hash=sha256(sh['prompt'].encode()),created_at='2026-01-01T00:00:00Z');d.record(db,pid,sh['id'],qc)
    assert report()['asr_percent']==12.5 and report()['qc_count']==1
    media.write_bytes(b'changed');assert report()['asr_percent'] is None and report()['qc_count']==0
    db.close()

def test_qc_empty_or_outside_segments():
    r=d.compare([], [{'start':7.9,'end':8.2,'text':''},{'start':8.1,'end':8.2,'text':'hi'}],8,'en')
    assert r['speech_span_seconds']==0

def test_old_request_import_and_revision_preserved(tmp_path,monkeypatch):
    db=Store(tmp_path/'studio.db');pid=db.create_project('test','test');real=d.policy
    def legacy(store,pid):return {k:v for k,v in real(store,pid).items() if k not in ('coverage_engine','allow_coverage_exception')}
    with monkeypatch.context() as m:
        m.setattr(d,'policy',legacy);native.export_request(db,pid,tmp_path/'old_req.zip',workflow='V7')
    with zipfile.ZipFile(tmp_path/'old_req.zip') as z:t=json.loads(z.read('task.json'))
    assert 'coverage_engine' not in t['dialogue_policy']
    p,docs=demo_r7(t);set_line(p,'Chào em.',1.5)
    prop=import_result(db,write_package(tmp_path/'old_result.zip',p,docs));db.apply_proposal(pid,prop)
    assert 'coverage_engine' not in json.loads(db.shots(pid)[0]['production_json']);db.close()
