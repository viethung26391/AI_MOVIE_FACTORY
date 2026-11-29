import json,threading,time,zipfile
from pathlib import Path
from app import pro_master as pm, muse_pool, native, github_docs, r8_engine as r
from test_r8_engine import FakeMuse, make, pump, approve
from app.media import file_sha256
from PIL import Image
import pytest

def test_master_sheets_reuse_and_exact_candidates(tmp_path):
    db,pid=make(tmp_path);cl=FakeMuse()
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE'
    assert len(cl.calls)==2
    sheets=[s for s in native.rows(db,pid) if pm.is_sheet(s)];assert len(sheets)==4
    assert (tmp_path/'backups'/'before_professional_master'/(pid+'.sqlite3')).is_file()
    approve(db,pid);anchors={s['owner_id']:native.resolve(db,pid,s['slot_id']) for s in native.rows(db,pid) if s['role']=='master'}
    assert pump(r.Engine(db,tmp_path,pid,'','film',cl,professional=True,allow_refs=True))[0]=='BLOCKED';assert len(cl.calls)==2
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE';assert len(cl.calls)==6
    for s in sheets:
        c=pm.candidates(db,pid,s);assert len(c)==1;assert not c[0]['approved']
        assert cl.calls[2][0]=='image'
        with pytest.raises(ValueError):pm.approve(db,pid,s['slot_id'],anchors[s['owner_id']]['asset_id'])
        pm.approve(db,pid,s['slot_id'],c[0]['asset_id'])
        assert native.resolve(db,pid,s['slot_id'])['asset_id']==c[0]['asset_id']
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE';assert len(cl.calls)==6
    for a in anchors.values():assert file_sha256(a['local_path'])==a['sha256']
    assert all(x['ready'] for x in pm.inventory(db,pid))
    s=next(x for x in native.rows(db,pid) if x['owner_type']=='storyboard');_,spec,refs=native.prepare(db,pid,s['slot_id'])
    keys,extras=pm.references(db,pid,s,spec,refs);assert len(extras)==2 and len(keys)<=10
    assert keys[:len(spec['reference_asset_keys'])]==spec['reference_asset_keys']
    assert all(a['approved'] for a in extras.values())
    db.close()

def test_parallel_http_two_requests_and_journal(tmp_path):
    db,pid=make(tmp_path);release=threading.Event();both=threading.Event();lock=threading.Lock()
    class Client(FakeMuse):
        def __init__(self):super().__init__();self.active=0;self.peak=0
        def accounts(self):return {'accounts':[{'id':'1','enabled':True},{'id':'2','enabled':True},{'id':'3','enabled':False}]}
        def image(self,prompt,**kw):
            with lock:
                self.active+=1;self.peak=max(self.peak,self.active)
                if self.active>=2:both.set()
            if not release.wait(4):raise RuntimeError('test timeout')
            with lock:
                self.active-=1;return super().image(prompt,**kw)
    cl=Client();e=r.Engine(db,tmp_path,pid,'','master',cl,capacity=10,parallel=True)
    try:
        for _ in range(10):
            e.step()
            if len(e.inflight)==2:break
        assert both.wait(2);assert e.capacity==2;assert cl.peak==2
        assert len(db.many("SELECT * FROM muse_jobs WHERE status='SUBMITTING'"))==2
        release.set()
        for _ in range(100):
            e.poll_at.clear();status,err=e.step()
            if status=='COMPLETE':break
            time.sleep(.01)
        assert status=='COMPLETE',err;assert len(cl.calls)==2
    finally:release.set();e.executor.shutdown(wait=True);e.drain();db.close()

def test_pool_and_dependency_paths(tmp_path):
    assert muse_pool.enabled_count({'accounts':[{'id':'a','enabled':True},{'id':'a'},{'id':'b','ok':False},{'id':'c','status':'cooldown'},{'id':'d','credits_remaining':0}]})==1
    assert muse_pool.enabled_count({'unexpected':[]}) is None
    assert muse_pool.enabled_count([])==0
    (tmp_path/'.env').write_text('SECRET=do_not_read\nMUSE2API_CONCURRENCY=8\n');assert muse_pool.gateway_limit(tmp_path)==8
    p=github_docs.markdown_dependencies('SKILL.md',b'[one](references/a.md#foo) `references/b.md` [bad](../outside.md) [url](https://x/z.md) `run.py`')
    assert p==['references/a.md','references/b.md']
    assert 'references/01-character-sheets.md' in next(x for x in github_docs.registry() if x['repo']=='sonlovinbot-team/Muse-animated-short-film')['entrypoints']

def test_cache_same_commit_expands(tmp_path,monkeypatch):
    import base64
    repo='owner/repo';commit='a'*40
    items=[{'repo':repo,'url':'https://github.com/'+repo,'entrypoints':['SKILL.md']}]
    monkeypatch.setattr(github_docs,'registry',lambda pro=False:items)
    bodies={'SKILL.md':b'[reference](references/a.md)','references/a.md':b'Original reference text. `b.md`'}
    class Response:
        def __init__(self,obj):self.obj=obj
        def json(self):return self.obj
        def raise_for_status(self):pass
        def __enter__(self):return self
        def __exit__(self,*a):pass
        @property
        def status_code(self):return 200 if self.obj is not None else 404
        def iter_content(self,n):yield self.obj
    def enc(b):return base64.b64encode(b).decode()
    def get(self,url,**kw):
        if '/commits/' in url:return Response({'sha':commit})
        if '/license?' in url:return Response({'license':{'spdx_id':'MIT'},'content':enc(b'MIT fixture license')})
        if 'raw.githubusercontent.com/' in url:
            name=url.split('/'+commit+'/',1)[1];return Response(bodies.get(name))
        return Response({'default_branch':'main'})
    monkeypatch.setattr('requests.Session.get',get)
    assert github_docs.sync(tmp_path)[0]['status']=='ORIGINAL_FETCHED'
    assert github_docs.cached_docs(tmp_path)['github_skills/owner__repo/references/a.md']==bodies['references/a.md']
    bodies['references/b.md']=b'Another original fixture.'
    assert github_docs.sync(tmp_path)[0]['status']=='ORIGINAL_FETCHED'
    assert github_docs.cached_docs(tmp_path)['github_skills/owner__repo/references/b.md']==bodies['references/b.md']

def test_new_season_reuses_same_sheet_slots(tmp_path):
    from app.bridge import import_result
    from examples.create_demo_r7_package import demo_r7
    from examples.create_demo_native_package import write_package
    db,pid=make(tmp_path);cl=FakeMuse()
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE';approve(db,pid)
    assert pump(r.Engine(db,tmp_path,pid,'','master',cl,professional=True))[0]=='COMPLETE'
    for s in native.rows(db,pid):
        if pm.is_sheet(s):pm.approve(db,pid,s['slot_id'],pm.candidates(db,pid,s)[0]['asset_id'])
    old=pm.inventory(db,pid);req=tmp_path/'next_req.zip';native.export_request(db,pid,req,workflow='V7')
    with zipfile.ZipFile(req) as z:
        t=json.loads(z.read('task.json'));inv=json.loads(z.read('context/shared_resource_inventory.json'));assert json.loads(z.read('context/professional_master_inventory.json'))==old
    p,docs=demo_r7(t);p['scenes'][0]['episode_id']='S02E01'
    for typ,k in [('character','characters'),('environment','environments')]:
        item=p[k][0];a=next(x for x in inv if x['owner_type']==typ);item.update(existing_id=a['owner_id'],name=a['name'],description=a['description'])
        slot=next(x for x in p['asset_slots'] if x['asset_key']==item['master_asset_key']);slot.update(source='EXISTING_LOCKED',existing_asset_id=a['master_asset_id'],existing_sha256=a['master_sha256'])
    docs['production/image_jobs.json']['jobs']=[j for j in docs['production/image_jobs.json']['jobs'] if j['role']!='master']
    db.apply_proposal(pid,import_result(db,write_package(tmp_path/'next_result.zip',p,docs)))
    assert pump(r.Engine(db,tmp_path,pid,'S02E01','master',cl,professional=True))[0]=='COMPLETE';assert len(cl.calls)==6;assert pm.inventory(db,pid)==old
    db.close()
