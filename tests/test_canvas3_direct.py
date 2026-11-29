import json
from PIL import Image
from app import native
from app.canvas_direct import Plan,navigation
from app.canvas_model import graph
from app.bridge import import_result
from app.storage import Store
from test_native_r6 import setup,candidate,write_package

def test_episode_navigation_grouped_without_mutation(tmp_path):
    db=Store(tmp_path/'s.db');pid=db.create_project('Movie','Idea')
    for ep in ('S01E01','S01E01','S01E02'):
        db.add_scene(pid,ep,'Scene','Script',8,[],'')
    n=navigation(db.scenes(pid));assert [v for _,v in n if v and not v[1]]==[('S01E01',''),('S01E02','')]
    assert sum(t.startswith('    Cảnh') for t,_ in n)==3
    assert [s['episode_id'] for s in db.scenes(pid)]==['S01E01','S01E01','S01E02'];db.close()

def imported(tmp_path):
    db,pid,p,docs=setup(tmp_path);db.apply_proposal(pid,import_result(db,write_package(tmp_path/'out.zip',p,docs)));return db,pid

def test_slot_actions_follow_approval_and_dependencies(tmp_path):
    db,pid=imported(tmp_path);sc=db.scenes(pid)[0];shot=db.shots(pid)[0];slots=native.rows(db,pid)
    assert Plan(db,pid).for_node('shot',shot['id'])['code']=='gate_a'
    assert not Plan(db,pid).batch()
    db.approve(pid,sc['id'],'A','reviewed')
    p=Plan(db,pid);assert p.slot_action(slots[0])['code']=='image';assert p.slot_action(slots[-1])['code']=='blocked'
    for slot in slots:candidate(db,pid,slot,tmp_path)
    p=Plan(db,pid);assert p.for_node('scene',sc['id'])['code']=='gate_b';assert p.for_node('shot',shot['id'])['code']=='gate_b'
    db.approve(pid,sc['id'],'B','reviewed');assert Plan(db,pid).for_node('shot',shot['id'])['code']=='video';db.close()

def test_unknown_job_never_resent_and_failed_requires_explicit_retry(tmp_path):
    db,pid=imported(tmp_path);sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','reviewed');s=native.rows(db,pid)[0];t=s['slot_id'];j=db.save_job(pid,t,'AUTO_POOL','image')
    with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(j,pid,t,'{}',''))
    db.update_job(j,'UNKNOWN');p=Plan(db,pid);assert p.slot_action(s)['code']=='job';assert t not in [a['target'] for a in p.batch()]
    db.update_job(j,'failed');p=Plan(db,pid);a=p.slot_action(s);assert a['code']=='image' and a['retry'];assert t not in [a['target'] for a in p.batch()];db.close()

def test_download_candidate_surfaces_exact_slot(tmp_path):
    db,pid=imported(tmp_path);sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','reviewed');s=native.rows(db,pid)[0];t=s['slot_id'];j=db.save_job(pid,t,'AUTO_POOL','image');f=tmp_path/'candidate.png';Image.new('RGB',(100,100),'red').save(f);aid=db.register_media_asset(pid,s['owner_type'],s['owner_id'],f,s['role'])
    with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(j,pid,t,'{}',aid))
    db.update_job(j,'DOWNLOADED');p=Plan(db,pid);a=p.for_node(s['owner_type'],s['owner_id']);assert (a['code'],a['target'],a['asset'])==('approve_slot',t,aid);assert t not in [a['target'] for a in p.batch()];assert not native.get_slot(db,pid,t)['selected_asset_id'];db.close()

def test_scope_isolation_and_short_shot_titles(tmp_path):
    db,pid=imported(tmp_path);sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','reviewed');p=Plan(db,pid);assert p.batch(scene='not-a-scene')==[]
    other=db.create_project('Other','Test');assert Plan(db,other).batch()==[]
    nodes,_=graph(db,pid,sc['episode_id'],sc['id']);shot=next(n for n in nodes if n['kind']=='shot');assert shot['title']=='Shot 01' and shot['target']==db.shots(pid)[0]['id'];assert shot['action']['code']=='blocked';db.close()


def test_canvas_owner_projection_tracks_exact_job_without_resubmit(tmp_path):
    db,pid=imported(tmp_path)
    try:
        sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','reviewed')
        s=next(x for x in native.rows(db,pid) if x['owner_type']=='character' and x['role']=='master')
        def node():
            nodes,_=graph(db,pid,sc['episode_id'],sc['id'])
            return next(n for n in nodes if n['id']==s['owner_id'])
        assert node()['action']['code']=='image'
        j=db.save_job(pid,s['slot_id'],'AUTO_POOL','image')
        with db.transaction():db.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(j,pid,s['slot_id'],'{}',''))
        for state in ('UNKNOWN','running','completed'):
            db.update_job(j,state)
            a=node()['action']
            assert (a['code'],a['target'],a['job_status'])==('job',j,state.lower())
            assert s['slot_id'] not in [x['target'] for x in Plan(db,pid).batch()]
        assert len(db.many('SELECT * FROM muse_jobs WHERE project_id=?',(pid,)))==1
    finally:db.close()
