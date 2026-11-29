import json,zipfile
from PIL import Image
import pytest
from app import native,asset_reuse
from app.canvas_direct import Plan
from app.canvas_model import graph
from app.canvas_actions import approve_master_image
from app.bridge import import_result
from app.contracts import ContractError
from test_native_r6 import setup,candidate,write_package
from test_r7_dialogue import setup as setup_v7
from examples.create_demo_r7_package import demo_r7

def import_first(tmp, v7=False):
    result=setup_v7(tmp) if v7 else setup(tmp)
    db,pid,p,docs=(result[0],result[1],result[-2],result[-1]);db.apply_proposal(pid,import_result(db,write_package(tmp/'first.zip',p,docs)));sc=db.scenes(pid)[0];db.approve(pid,sc['id'],'A','review');return db,pid,sc

def approved(db,pid,s,tmp,name='old.png'):
    f=tmp/name;Image.new('RGB',(96,96),'blue').save(f)
    aid=db.register_media_asset(pid,s['owner_type'],s['owner_id'],f,'muse_download');db.approve_master(pid,native.KINDS[s['owner_type']],s['owner_id'],str(f));return f,aid

def test_repair_legacy_master_no_muse_no_revision_or_file_change(tmp_path):
    db,pid,sc=import_first(tmp_path);slots=native.rows(db,pid);s=slots[1];f,aid=approved(db,pid,s,tmp_path);before=f.read_bytes();rev=db.project(pid)['revision'];assert asset_reuse.sync(db,pid)==[s['slot_id']];assert native.resolve(db,pid,s['slot_id'])['asset_id']==aid
    assert db.project(pid)['revision']==rev and f.read_bytes()==before and not db.many('SELECT * FROM muse_jobs') and not db.many('SELECT * FROM native_attempts')
    assert asset_reuse.sync(db,pid)==[] and (db.path.parent/'backups'/'before_master_reuse'/(pid+'.sqlite3')).is_file()
    assert s['slot_id'] not in {a['target'] for a in Plan(db,pid).batch()}
    with pytest.raises(ContractError):native.prepare(db,pid,s['slot_id'])
    sh=db.shots(pid)[0];nodes,edges=graph(db,pid,sc['episode_id'],sc['id'],sh['id']);assert s['slot_id'] not in {n['id'] for n in nodes};assert any(n['id']==s['owner_id'] and 'Đã khóa' in n['status'] for n in nodes);assert (s['owner_id'],slots[-1]['slot_id']) in edges;db.close()

@pytest.mark.parametrize('mode',['tamper','active','missing','wrong_owner','dependent','conflicting_lock'])
def test_unsafe_master_never_regenerated_or_rebound(tmp_path,mode):
    db,pid,sc=import_first(tmp_path);s=native.rows(db,pid)[1];f,aid=approved(db,pid,s,tmp_path)
    if mode=='tamper':f.write_bytes(b'corrupt')
    if mode=='missing':f.unlink()
    if mode=='active':
        j=db.save_job(pid,s['slot_id'],'AUTO_POOL','image');db.update_job(j,'UNKNOWN')
    if mode=='wrong_owner':
        with db.transaction():db.db.execute('UPDATE asset_library SET owner_id=? WHERE asset_id=?',('other',aid))
    if mode=='dependent':
        spec=json.loads(s['spec']);spec['depends_on_asset_keys']=['not-independent']
        with db.transaction():db.db.execute('UPDATE native_slots SET spec=? WHERE slot_id=?',(json.dumps(spec),s['slot_id']))
    if mode=='conflicting_lock':
        with db.transaction():db.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',('other_slot',pid,'old_request','old_key',s['owner_type'],s['owner_id'],'master','{}','old_asset'))
    assert asset_reuse.sync(db,pid)==[];assert not native.get_slot(db,pid,s['slot_id'])['selected_asset_id'];assert s['slot_id'] not in [a['target'] for a in Plan(db,pid).batch()]
    with pytest.raises(ContractError):native.prepare(db,pid,s['slot_id'])
    db.close()

def test_multiple_slots_same_master_reuse_exactly_one_asset(tmp_path):
    db,pid,sc=import_first(tmp_path);s=native.rows(db,pid)[0];f,aid=approved(db,pid,s,tmp_path)
    with db.transaction():db.db.execute('INSERT INTO native_slots VALUES(?,?,?,?,?,?,?,?,?)',('next_master',pid,'next_request','next_key',s['owner_type'],s['owner_id'],'master',s['spec'],''))
    assert set(asset_reuse.sync(db,pid))=={s['slot_id'],'next_master'}
    assert native.resolve(db,pid,'next_master')['asset_id']==aid
    assert approve_master_image(db,pid,'characters',s['owner_id'],aid)=='already';db.close()

def test_continuation_two_seasons_shared_actual_references(tmp_path):
    db,pid,sc=import_first(tmp_path,True)
    for s in native.rows(db,pid):candidate(db,pid,s,tmp_path)
    old= native.shot_assets(db,pid,db.shots(pid)[0]);oldids=[a['asset_id'] for a in old[1:]]
    req=tmp_path/'next.zip';native.export_request(db,pid,req,workflow='V7')
    with zipfile.ZipFile(req) as z:
        t=json.loads(z.read('task.json'));inv=json.loads(z.read('context/shared_resource_inventory.json'));locks=json.loads(z.read('context/locked_assets.json'))
    assert len(inv)==2 and all(a['reuse_ready'] for a in inv);assert {a['master_asset_id'] for a in inv}==set(oldids)
    p,docs=demo_r7(t);p['scenes'][0]['episode_id']='S02E01';p['scenes'][0]['dialogues'][0]['dialogue_id']=p['scenes'][0]['dialogues'][0]['dialogue_id'] # scoped per package
    # Same name without existing_id must be rejected before staging.
    with pytest.raises(ContractError,match='Tài nguyên đã có'):import_result(db,write_package(tmp_path/'duplicate.zip',p,docs))
    for typ,k in [('character','characters'),('environment','environments')]:
        item=p[k][0];r=next(a for a in inv if a['owner_type']==typ);item['existing_id']=r['owner_id'];item['name']=r['name'];item['description']=r['description']
        slot=next(s for s in p['asset_slots'] if s['asset_key']==item['master_asset_key']);slot.update(source='EXISTING_LOCKED',existing_asset_id=r['master_asset_id'],existing_sha256=r['master_sha256'])
    docs['production/image_jobs.json']['jobs']=[j for j in docs['production/image_jobs.json']['jobs'] if j['role']!='master']
    prop=import_result(db,write_package(tmp_path/'next_result.zip',p,docs));db.apply_proposal(pid,prop);newsc=db.scenes(pid)[-1];assert newsc['episode_id']=='S02E01';assert len(db.characters(pid))==len(db.environments(pid))==1
    db.approve(pid,newsc['id'],'A','review');plan=Plan(db,pid);batch=plan.batch(scene=newsc['id'],kind='image');assert {native.get_slot(db,pid,a['target'])['role'] for a in batch}=={'storyboard','first_keyframe'}
    for s in plan.scope(scene=newsc['id'])[2]:
        if not s['selected_asset_id']:candidate(db,pid,s,tmp_path)
    new=native.shot_assets(db,pid,db.shots(pid,newsc['id'])[0]);assert [a['asset_id'] for a in new[1:]]==oldids;assert [a['asset_id'] for a in native.shot_assets(db,pid,db.shots(pid,sc['id'])[0])]==[a['asset_id'] for a in old];db.close()
