import sqlite3
from contextlib import contextmanager
from types import SimpleNamespace
from threading import Event
import pytest
from app import cp07_ufs_prop_master as p
from app.media import file_sha256
from PIL import Image

OWNER={'sha256':'a'*64,'request_id':'REQ1','ufs_prop_master_version':p.VERSION}
CTX={'scene_id':'SC1','known_prop_registry':[{'id':'PROP_CUP','description':'red ceramic cup'}]}
OBJ={'props':[{'id':'PROP_CUP','description':'red cup now held','tracks':[{'v':{'state':'held'}}]},
              {'id':'PROP_KEY','description':'brass key','tracks':[{'v':{'state':'offscreen'}}]}]}
PROP={'id':'PROP_CUP','description':'red ceramic cup'}

class Store:
    def __init__(self,path):
        self.path=path;self.db=sqlite3.connect(path);self.db.row_factory=sqlite3.Row
        self.db.executescript('CREATE TABLE native_slots(slot_id TEXT PRIMARY KEY, project_id TEXT, request_id TEXT, asset_key TEXT, owner_type TEXT, owner_id TEXT, role TEXT, spec TEXT, selected_asset_id TEXT); CREATE TABLE asset_library(asset_id TEXT PRIMARY KEY,owner_type TEXT,owner_id TEXT,sha256 TEXT,local_path TEXT); CREATE TABLE native_attempts(job_id TEXT PRIMARY KEY,project_id TEXT,slot_id TEXT,inputs TEXT,asset_id TEXT);')
    def one(self,sql,args):
        r=self.db.execute(sql,args).fetchone();return dict(r) if r else None
    @contextmanager
    def transaction(self):
        with self.db:yield
    def scene(self,*a):return {'id':'SC1'}
    def gates(self,*a):return {'A':True}

@pytest.fixture
def store(tmp_path,monkeypatch):
    from app import cp07_studio_candidate
    monkeypatch.setattr(cp07_studio_candidate,'read_owner',lambda *a:OWNER)
    s=Store(tmp_path/'studio.db');p.link.save(tmp_path/'owner.json',OWNER)
    try:yield s
    finally:s.db.close()


def test_visible_props_and_known_description():
    assert p.prop_rows(CTX,OBJ)==[PROP]
    assert p.prop_rows(CTX,{'props':[]})==[]
    assert p.prop_rows(CTX,{'props':[{**OBJ['props'][0],'tracks':[{'v':{'state':'consumed'}}]}]})==[]


def test_persist_exact_slot_and_conflict(store):
    a=p.read_slot(store,'P',OWNER,PROP,create=True)
    assert p.read_slot(store,'P',OWNER,PROP,create=True)==a
    assert a['owner_type']=='prop' and a['role']==p.ROLE
    assert store.db.execute('SELECT count(*) FROM native_slots').fetchone()[0]==1
    with pytest.raises(ValueError,match='DESCRIPTION_CHANGED'):p.read_slot(store,'P',OWNER,dict(PROP,description='blue cup'),create=True)
    with pytest.raises(ValueError,match='OWNER'):p.read_slot(store,'P',{},PROP)


def test_no_drop_or_reorder_existing_refs():
    base=[{'asset_id':str(i)} for i in range(9)]
    assert p.append_refs(base,[{'asset_id':'8'},{'asset_id':'9'}])==base+[{'asset_id':'9'}]
    with pytest.raises(ValueError,match='REFERENCE_LIMIT'):p.append_refs(base,[{'asset_id':'9'},{'asset_id':'10'}])


def candidate(store,extension='png'):
    path=store.path.parent/('candidate.'+extension)
    Image.new('RGB',(96,96),'red').save(path)
    return {'asset_id':'A','owner_type':'prop','owner_id':PROP['id'],'sha256':file_sha256(path),'local_path':str(path)}

def save_review(store,slot,asset,decision='USE'):
    from app.cp07_ufs_auto_master import VERSION
    store.db.execute('INSERT OR IGNORE INTO native_attempts VALUES(?,?,?,?,?)',('JOB_'+asset['asset_id'],'P',slot['slot_id'],'{}',asset['asset_id']));store.db.commit()
    root=store.path.parent/'hf16'/'P'/'ufs_master_review'/slot['slot_id']/asset['asset_id']
    body={'schema':VERSION,'identity':p.digest({'schema':VERSION,'context':p.context(slot,asset)}),
          'report':{'candidate_sha256':asset['sha256'],'decision':decision,'reason':'fixture'},
          'attachment_sha256':asset['sha256'],'human_approved':False}
    rec=dict(body,sha256=p.digest(body));p.link.save(root/'review.json',rec);return root/'review.json',rec


def test_selection_requires_bound_ai_review(store):
    slot=p.read_slot(store,'P',OWNER,PROP,create=True)
    asset=candidate(store)
    with pytest.raises(ValueError,match='ATTEMPT_REQUIRED'):p.assert_review(store,'P',slot,asset)
    store.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',('JOB_A','P',slot['slot_id'],'{}','A'));store.db.commit()
    with pytest.raises(ValueError,match='REVIEW_REQUIRED'):p.assert_review(store,'P',slot,asset)
    path,rec=save_review(store,slot,asset,'REPAIR')
    with pytest.raises(ValueError,match='REVIEW_CHANGED'):p.assert_review(store,'P',slot,asset)
    path,rec=save_review(store,slot,asset)
    assert p.assert_review(store,'P',slot,asset)==rec
    p.link.save(path,dict(rec,human_approved=True))
    with pytest.raises(ValueError,match='REVIEW_CHANGED'):p.assert_review(store,'P',slot,asset)


def test_existing_engine_actions_and_no_duplicate(store,monkeypatch):
    from app import cp07_ufs_auto_master,hf16_autonomous as autonomous_engine,native
    def resolve(st,pid,sid):
        slot=native.get_slot(st,pid,sid);asset=st.one('SELECT * FROM asset_library WHERE asset_id=?',(slot['selected_asset_id'],))
        p.assert_review(st,pid,slot,asset);return asset
    def select(st,pid,sid,aid):
        slot=native.get_slot(st,pid,sid);asset=st.one('SELECT * FROM asset_library WHERE asset_id=?',(aid,))
        p.assert_review(st,pid,slot,asset);st.db.execute('UPDATE native_slots SET selected_asset_id=? WHERE slot_id=?',(aid,sid));st.db.commit()
    monkeypatch.setattr(native,'resolve',resolve);monkeypatch.setattr(native,'select_candidate',select)
    calls=[];pending=set();candidates=[]
    def submit(sid,*args,**kwargs):calls.append(sid);pending.add(sid)
    eng=SimpleNamespace(home=store.path.parent,pid='P',store=store,stop=Event(),client=None,resource_wait=False,
        pending=lambda sid:sid in pending,check_stop=lambda:False,candidates=lambda s:candidates,
        activity=lambda *a,**k:None,can_submit=lambda sid:(True,''),submit=submit)
    assert p.ensure_for_shot(eng,CTX,OBJ,[]) is None
    sid=calls[0]
    with pytest.raises(autonomous_engine.Deferred):p.ensure_for_shot(eng,CTX,OBJ,[])
    assert len(calls)==1
    pending.clear();slot=p.read_slot(store,'P',OWNER,PROP)
    asset=candidate(store)
    store.db.execute('INSERT INTO asset_library VALUES(?,?,?,?,?)',tuple(asset.values()));store.db.commit();candidates.append(asset)
    save_review(store,slot,asset)
    monkeypatch.setattr(cp07_ufs_auto_master,'review_candidate',lambda *a:{'decision':'USE'})
    assert p.ensure_for_shot(eng,CTX,OBJ,[]) is None
    assert p.ensure_for_shot(eng,CTX,OBJ,[])==[(sid,asset)] and len(calls)==1
    assert PROP['id'] in p.prompt_binding([(sid,asset)])


def test_limits_before_creating_jobs(store):
    eng=SimpleNamespace(home=store.path.parent,pid='P',store=store)
    with pytest.raises(ValueError,match='REFERENCE_LIMIT'):p.ensure_for_shot(eng,CTX,OBJ,[{}]*10)
    assert store.db.execute('SELECT count(*) FROM native_slots').fetchone()[0]==0
