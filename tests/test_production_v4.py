"""Offline integration tests. Generated images are synthetic fixtures, never film assets."""
from __future__ import annotations
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
import pytest
from PIL import Image, ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.storage import Store
from app.bridge import export_request,import_result
from app.contracts import ContractError
from app.production import package_zip,inspect_production_zip,REQUIRED_DOCS


def fixture_image(path,color,text):
    img=Image.new('RGB',(640,360),color)
    drawer=ImageDraw.Draw(img)
    drawer.text((15,15),text,fill='white')
    img.save(path)
    return path


def make_pkg(tmp_path,pid,rid,rev,kind='PRODUCTION_PACKAGE'):
    images={
        'assets/CHAR_HERO/hero.png':fixture_image(tmp_path/'hero.png','#004466','DEMO CHAR'),
        'assets/LOC_COURT/court.png':fixture_image(tmp_path/'court.png','#446600','DEMO ENV'),
        'assets/SC_01/board.png':fixture_image(tmp_path/'board.png','#663300','DEMO BOARD')
    }
    def a(key, owner_type, owner_key, role,filename):
        data=images[filename].read_bytes()
        return {'asset_key':key,'owner_type':owner_type,'owner_key':owner_key,'role':role,
                'path':filename,'sha256':hashlib.sha256(data).hexdigest()}
    plan={
        'project_id':pid,'request_id':rid,'base_revision':rev,'task_type':kind,
        'production_readiness':'READY_FOR_REVIEW','missing_assets':[],
        'characters':[{'key':'hero','name':'Hero','description':'Character Bible'}],
        'environments':[{'key':'court','name':'Courtyard','description':'Environment Bible'}],
        'scenes':[{'key':'opening','episode_id':'S01E01','title':'The opening','script':'Hero awakens in a palace',
                   'estimated_seconds':8,'character_keys':['hero'],'environment_key':'court',
                   'dialogues':[{'speaker_key':'hero','text':'What happened?','language':'en-US'}]}],
        'shots':[{'key':'shot_one','scene_key':'opening','prompt':'Cinematic scene, moving camera, consistent face.',
                  'estimated_seconds':8,'character_keys':['hero'],'environment_key':'court',
                  'reference_asset_keys':['hero_image','court_image','board_image'],
                  'camera':{'movement':'dolly'},'action':{'0-8':'wakes up'},'lighting':'sunrise',
                  'audio':{'sound':'wind'}}],
        'assets':[a('hero_image','character','hero','portrait','assets/CHAR_HERO/hero.png'),
                  a('court_image','environment','court','wide_day','assets/LOC_COURT/court.png'),
                  a('board_image','storyboard','opening','frame1','assets/SC_01/board.png')]
    }
    docs={p:('This is test '+p+' with detailed continuity rules, audio and QA plans.') for p in REQUIRED_DOCS}
    docs['qc/checklist.json']={'checks':[{'name':'face continuity','pass':None}]}
    docs['skills/skill_report.json']={'skills':[{'name':'muse-video-skill','availability':'linked_only','evidence':'Offline fixture'}]}
    files={'result.json':plan,**images,**docs}
    path=tmp_path/'PRODUCTION_PACKAGE.zip'
    package_zip(path,{'package_type':'PRODUCTION_PACKAGE','project_id':pid,'request_id':rid,
                       'base_revision':rev,'task_type':kind},files)
    return path,plan


def new_project(tmp_path):
    store=Store(tmp_path/'db'/'studio.db')
    pid=store.create_project('Xuyen khong','Hero in palace',target_sec=60)
    req_file=tmp_path/'REQUEST.zip'
    rid=export_request(store,pid,'PRODUCTION_PACKAGE',req_file)
    assert req_file.is_file()
    with zipfile.ZipFile(req_file) as z:
        manifest=json.loads(z.read('manifest.json'))
    assert manifest['schema_version']=='2.0' and manifest['package_type']=='REQUEST'
    return store,pid,rid


def test_full_production_package_stage_gallery_and_gate(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        zip_path,plan=make_pkg(tmp_path,pid,rid,0)
        inspected,got=inspect_production_zip(zip_path)
        assert inspected['package_type']=='PRODUCTION_PACKAGE'
        prop=import_result(store,zip_path)
        assert not store.characters(pid)
        assert not store.shots(pid)
        assert store.one('SELECT status FROM proposals WHERE id=?',(prop,))['status']=='STAGED'
        applied=store.apply_proposal(pid,prop)
        assert applied=={'characters':1,'environments':1,'scenes':1,'shots':1}
        char=store.characters(pid)[0]
        env=store.environments(pid)[0]
        scene=store.scenes(pid)[0]
        shot=store.shots(pid)[0]
        assert Path(char['master_path']).is_file()
        assert Path(env['master_path']).is_file()
        assert Path(scene['storyboard_path']).is_file()
        assert char['status']=='DRAFT'
        gallery=store.assets(pid)
        assert len(gallery)==3
        assert all(not x['approved'] for x in gallery)
        refs=json.loads(shot['reference_asset_ids'])
        assert len(refs)==3
        assert [store.asset(pid,x)['role'] for x in refs]==['portrait','wide_day','frame1']
        direction=json.loads(shot['production_json'])
        assert direction['camera']['movement']=='dolly'
        assert 'source_skill_report' in direction
        store.approve(pid,scene['id'],'A','Scene screenplay reviewed')
        with pytest.raises(ValueError):store.approve(pid,scene['id'],'B','No approved Masters')
        store.approve_master(pid,'characters',char['id'])
        store.approve_master(pid,'environments',env['id'])
        store.approve(pid,scene['id'],'B','Storyboard and references reviewed')
        assert store.gates(store.scene(pid,scene['id']))['B']
        assert all(store.asset(pid,x)['approved'] for x in refs)
        with pytest.raises(ContractError):import_result(store,zip_path)
    finally:store.close()


def test_package_rejects_missing_media(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        path,plan=make_pkg(tmp_path,pid,rid,0)
        with zipfile.ZipFile(path,'r') as z: data={n:z.read(n) for n in z.namelist()}
        data.pop('assets/CHAR_HERO/hero.png')
        damaged=tmp_path/'missing.zip'
        with zipfile.ZipFile(damaged,'w') as z:
            for name,item in data.items():z.writestr(name,item)
        with pytest.raises(ContractError):import_result(store,damaged)
    finally:store.close()


def test_missing_references_blocked(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        path,plan=make_pkg(tmp_path,pid,rid,0)
        plan['shots'][0]['reference_asset_keys']=['unknown']
        with zipfile.ZipFile(path) as z:
            images={a['path']:z.read(a['path']) for a in plan['assets']}
            docs={d:z.read(d) for d in REQUIRED_DOCS}
        fail=tmp_path/'invalid.zip'
        package_zip(fail,{'package_type':'PRODUCTION_PACKAGE','project_id':pid,'request_id':rid,
                          'base_revision':0,'task_type':'PRODUCTION_PACKAGE'},
                    {'result.json':plan,**images,**docs})
        with pytest.raises(ContractError,match='Shot trỏ'):inspect_production_zip(fail)
    finally:store.close()


def test_fake_png_blocked(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        path,plan=make_pkg(tmp_path,pid,rid,0)
        fake=b'\x89PNG\r\n\x1a\n'+b'FALSE IMAGE CONTENT WITH NO VALID PIXELS'*20
        path_img=plan['assets'][0]['path']
        plan['assets'][0]['sha256']=hashlib.sha256(fake).hexdigest()
        with zipfile.ZipFile(path) as z:
            imgs={a['path']:z.read(a['path']) for a in plan['assets']}
            docs={d:z.read(d) for d in REQUIRED_DOCS}
        imgs[path_img]=fake
        bad=tmp_path/'fake_image.zip'
        package_zip(bad,{'package_type':'PRODUCTION_PACKAGE','project_id':pid,'request_id':rid,
                         'base_revision':0,'task_type':'PRODUCTION_PACKAGE'},
                    {'result.json':plan,**imgs,**docs})
        with pytest.raises(ContractError,match='Ảnh không đọc'):inspect_production_zip(bad)
    finally:store.close()


def test_package_stale_and_no_overwrite(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        pkg,plan=make_pkg(tmp_path,pid,rid,0)
        store.add_character(pid,'New','Bumped revision')
        with pytest.raises(ContractError,match='revision'):import_result(store,pkg)
    finally:store.close()


def test_zip_traversal_and_unsupported_scripts(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        pkg,plan=make_pkg(tmp_path,pid,rid,0)
        with zipfile.ZipFile(pkg) as z:data={n:z.read(n) for n in z.namelist()}
        evil=tmp_path/'evil.zip'
        with zipfile.ZipFile(evil,'w') as z:
            for n,b in data.items():z.writestr(n,b)
            z.writestr('../malicious.py','print(1)')
        with pytest.raises(ContractError):inspect_production_zip(evil)
    finally:store.close()


def test_muse_video_api_preserves_order_and_idempotency(monkeypatch,tmp_path):
    from app.providers import MuseClient
    images=[fixture_image(tmp_path/'a.png','#223355','HERO'),fixture_image(tmp_path/'b.png','#224422','COURT')]
    seen={}
    class FakeResp:
        ok=True;status_code=202
        def json(self):return {'id':'task_demo_01','status':'queued'}
    def fake_request(self,method,url,**kwargs):
        seen.update(method=method,url=url,kwargs=kwargs)
        return FakeResp()
    monkeypatch.setattr('requests.Session.request',fake_request)
    client=MuseClient('m2a_fake_local_key')
    result=client.video('Cinematic opening',references=images,duration=8,size='9:16',
                        allow_unverified_references=True,idempotency_key='J_TEST_01')
    assert result['status']=='started'
    assert seen['url']=='http://127.0.0.1:18610/v1/videos'
    assert seen['kwargs']['headers']['Idempotency-Key']=='J_TEST_01'
    vals=seen['kwargs']['json']['images']
    assert len(vals)==2
    assert vals[0]['url'].startswith('data:image/png;base64,')
    assert vals[0]['url']!=vals[1]['url']
    assert 'm2a_fake_local_key' not in str(seen['kwargs']['json'])


def test_gallery_image_hash_and_approved_assets(tmp_path):
    store,pid,rid=new_project(tmp_path)
    try:
        file,plan=make_pkg(tmp_path,pid,rid,0)
        prop=import_result(store,file)
        store.apply_proposal(pid,prop)
        char=store.characters(pid)[0]
        aid=store.assets(pid,'character',char['id'])[0]['asset_id']
        with pytest.raises(ValueError,match='Master chính'):
            store.approve_gallery_asset(pid,aid)
        store.approve_master(pid,'characters',char['id'])
        assert store.asset(pid,aid)['approved']==1
    finally:store.close()
