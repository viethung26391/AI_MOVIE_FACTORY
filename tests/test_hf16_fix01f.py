"""Offline fixtures: no external AI or provider calls."""
import json, shutil, subprocess
import pytest
from app import r8_engine as r, native, dialogue_r7 as d, hf16_shot_scope as ss
from app.canvas_direct import Plan
from app.media import file_sha256
from app.hf16_direction import context_for,DirectionJournal
from app.hf16_ai_router import MuseRefused
from test_r8_engine import make,FakeMuse,pump,approve
from test_hf16_direction import plan as direction_plan


def two(tmp,cut=True):
    db,pid=make(tmp,'none');sh=db.shots(pid)[0];sid=sh['id'];sid2=db.add_shot(pid,sh['scene_id'],sh['prompt'],sh['duration_sec']);prod=json.loads(sh['production_json']);prod['continuity_in']='[DISCONTINUOUS: new angle]' if cut else '[CONTINUOUS]';slots=native.rows(db,pid);slot=next(s for s in slots if s['owner_type']=='keyframe' and s['owner_id']==sid);key='SLOT_FIX01F_SECOND';prod['native_reference_slots']=[key if k==slot['slot_id'] else k for k in prod['native_reference_slots']]
    with db.transaction():
        db.db.execute('UPDATE shots SET production_json=? WHERE project_id=? AND id=?',(json.dumps(prod),pid,sid2));db.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',(key,pid,slot['request_id'],'frame_two','keyframe',sid2,slot['role'],slot['spec'],''))
    return db,pid,sid,sid2,key

class AI:
    def __init__(self,refuse=None):self.calls=[];self.refuse=refuse
    def run(self,task,payload,instruction):
        c=payload['direction_input'];self.calls.append(c['shot_id'])
        if c['shot_id']==self.refuse:raise MuseRefused('a'*64,'Sorry, I cannot help with this request.')
        return direction_plan(c)


def test_scope_validates_ids_and_dependencies(tmp_path):
    db,pid,a,b,key=two(tmp_path);p=Plan(db,pid)
    try:
        scenes,shots,slots=ss.scope(p,'S01E01',[a]);assert [x['id'] for x in shots]==[a];assert key not in {x['slot_id'] for x in slots};assert any(x['owner_type']=='storyboard' for x in slots)
        assert [x['id'] for x in ss.scope(p,'',[b,a])[1]]==[a,b]
        for ids in ([],[a,a],['foreign']):
            with pytest.raises(ValueError):ss.scope(p,'',ids)
    finally:db.close()


def test_continuity_needs_previous_qc_and_hash(tmp_path):
    db,pid,a,b,key=two(tmp_path,False)
    try:
        sh=db.shot(pid,b);ctx=context_for(db,pid,sh);assert not ss.continuity_ready(db,pid,sh,ctx,{},lambda t:False)
        ctx['continuity_contract']['boundary']={'planned':True};assert not ss.continuity_ready(db,pid,sh,ctx,{},lambda t:False)
        p=tmp_path/'fixture.mp4';p.write_bytes(b'unit test placeholder');db.set_shot_media(pid,a,p,file_sha256(p));db.mark_shot_qc(pid,a,True,'unit test');assert ss.continuity_ready(db,pid,sh,ctx,{},lambda t:False)
        assert not ss.continuity_ready(db,pid,sh,ctx,{},lambda t:True);p.write_bytes(b'changed');assert not ss.continuity_ready(db,pid,sh,ctx,{},lambda t:False)
    finally:db.close()


def test_refused_direction_isolated_and_no_resend(tmp_path):
    db,pid,a,b,key=two(tmp_path);cl=FakeMuse();g=AI(a)
    try:
        assert pump(r.Engine(db,tmp_path,pid,'','master',cl))[0]=='COMPLETE';approve(db,pid)
        e=r.Engine(db,tmp_path,pid,'','film',cl,direction_gpt=g)
        # Only run up to first new media request, no video fixture necessary.
        for _ in range(20):
            e.poll_at.clear();st,errs=e.step()
            if len(cl.calls)>2:break
        assert len(cl.calls)>2 and g.calls==[a,b];assert a not in e.state['direction_ready'];assert b in e.state['direction_ready']
        for _ in range(3):
            e.poll_at.clear();e.step()
        assert g.calls.count(a)==1
        c=context_for(db,pid,db.shot(pid,a));assert DirectionJournal(tmp_path).rows(c['input_sha256'])[-1]['state']=='REFUSED'
    finally:db.close()

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_selected_render_preserves_scene_gate_and_scope(tmp_path,monkeypatch):
    db,pid,a,b,key=two(tmp_path,False);clip=tmp_path/'fixture.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x224:r=25','-t','8','-c:v','libx264','-threads','1',str(clip)],check=True)
    cl=FakeMuse(clip);g=AI()
    try:
        assert pump(r.Engine(db,tmp_path,pid,'','master',cl))[0]=='COMPLETE';approve(db,pid)
        # Deterministic local ASR fixture, real ffprobe/hash and real DB transitions.
        def asr(sh,model):
            rr=d.compare([],[],8,'none',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()));return rr
        monkeypatch.setattr(d,'analyze_video',asr)
        e=r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,direction_gpt=g,shot_ids=[a]);state,errs=pump(e,150);assert state=='COMPLETE',errs
        assert db.shot(pid,a)['status']=='QC_PASS';assert not db.shot(pid,b)['media_path'];assert not native.get_slot(db,pid,key)['selected_asset_id'];assert not db.gates(db.scenes(pid)[0])['B'];assert not r.film_record(tmp_path,pid,'S01E01');assert g.calls==[a]
        j=db.one("SELECT id FROM muse_jobs WHERE project_id=? AND shot_id=? AND kind='video'",(pid,a));ev=json.loads((tmp_path/'hf14'/pid/'job_evidence'/(j['id']+'.json')).read_text());assert ev['shot_gate']['state']=='SHOT_TECHNICAL_GATE_NOT_SCENE_APPROVAL';ss.verify_video_evidence(db,pid,db.shot(pid,a))
        n=len(cl.calls);g2=AI();assert pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,direction_gpt=g2,shot_ids=[a]))[0]=='COMPLETE';assert len(cl.calls)==n and not g2.calls
        # Tampered direction receipt blocks promotion and preserves existing video.
        ev['shot_gate']['input_sha256']='bad';(tmp_path/'hf14'/pid/'job_evidence'/(j['id']+'.json')).write_text(json.dumps(ev));assert pump(r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,direction_gpt=g2,shot_ids=[a]))[0]=='BLOCKED';assert len(cl.calls)==n
    finally:db.close()


def test_old_media_failure_and_unknown_not_replayed(tmp_path):
    db,pid,a,b,key=two(tmp_path);cl=FakeMuse()
    try:
        j=db.save_job(pid,a,'AUTO_POOL','video');db.update_job(j,'FAILED',error='MUSE_REFUSED')
        e=r.Engine(db,tmp_path,pid,'','film',cl,direction_gpt=AI(),shot_ids=[a]);assert not e.can_submit(a)[0]
        db.update_job(j,'UNKNOWN');assert not e.can_submit(a)[0];assert not cl.calls
    finally:db.close()


def test_old_unbound_refusal_never_replayed(tmp_path):
    import hashlib
    from app.hf16_direction import DirectionJournal
    db,pid,a,b,key=two(tmp_path);g=AI();g.router_version='FIX01E'
    try:
        ctx=context_for(db,pid,db.shot(pid,a));journal=DirectionJournal(tmp_path);journal.start(ctx,0)
        folder=tmp_path/'hf16'/pid/'muse';folder.mkdir(parents=True,exist_ok=True)
        jid='a'*64;msg='Sorry, I can’t help you with this request right now.'
        (folder/(jid+'.json')).write_text(json.dumps({'id':jid,'task':'SHOT_DIRECTION','provider':'MUSE','state':'COMPLETED','text':msg,'output_sha256':hashlib.sha256(msg.encode()).hexdigest()}),encoding='utf-8')
        with pytest.raises(ValueError,match='MUSE_REFUSED_HISTORY_UNBOUND'):journal.run(ctx,g)
        assert not g.calls
    finally:db.close()

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='needs FFmpeg')
def test_full_scope_refused_shot_does_not_stop_independent_video(tmp_path,monkeypatch):
    db,pid,a,b,key=two(tmp_path,True);clip=tmp_path/'fixture.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=blue:s=128x224:r=25','-t','8','-c:v','libx264','-threads','1',str(clip)],check=True)
    cl=FakeMuse(clip);g=AI(a)
    try:
        assert pump(r.Engine(db,tmp_path,pid,'','master',cl))[0]=='COMPLETE';approve(db,pid)
        def asr(sh,model):
            rr=d.compare([],[],8,'none',d.COVERAGE_ENGINE);rr.update(media_hash=file_sha256(sh['media_path']),prompt_hash=d.sha256(sh['prompt'].encode()));return rr
        monkeypatch.setattr(d,'analyze_video',asr)
        e=r.Engine(db,tmp_path,pid,'','film',cl,allow_refs=True,direction_gpt=g);state,errs=pump(e,150)
        assert state=='BLOCKED' and 'MUSE_REFUSED' in ' '.join(errs);assert not db.shot(pid,a)['media_path'];assert db.shot(pid,b)['status']=='QC_PASS';assert not r.film_record(tmp_path,pid,'S01E01');assert not db.gates(db.scenes(pid)[0])['B'];assert g.calls==[a,b]
    finally:db.close()
