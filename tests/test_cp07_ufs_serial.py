import pytest
from app import cp07_ufs_serial as s

E1='S01E01';E2='S01E02';E3='S02E01'

def test_opt_in_only():
    assert not s.requested('PHIMBO_VN',{})
    assert s.requested('PHIMBO_VN',{'strict_serial':True})
    assert not s.enabled({'ufs_recipe_plan':{'recipe_id':'PHIMBO_VN','preview':{'recipe_inputs':{'strict_serial':True}}}})
    with pytest.raises(ValueError,match='MODE_INVALID'):s.requested('GENERAL_FILM',{'strict_serial':True})
    with pytest.raises(ValueError,match='MODE_INVALID'):s.requested('PHIMBO_VN',{'strict_serial':'false'})

def test_episode_order_and_gap():
    assert s.episode_ids([{'episode_id':x} for x in [E3,E2,E1,E1]])==[E1,E2,E3]
    with pytest.raises(ValueError,match='EPISODE_GAP'):s.episode_ids([{'episode_id':E2}])
    assert s.next_episode([E1,E2,E3],{E1:{}})==E2
    assert s.next_episode([E1,E2],{E1:{},E2:{}}) is None
    with pytest.raises(ValueError,match='FIRST_INCOMPLETE'):s.next_episode([E1,E2],{},E2)

def test_scope_keeps_shared_masters_and_rejects_future_media():
    scenes=[{'id':'SC1','episode_id':E1},{'id':'SC2','episode_id':E2}]
    shots=[{'id':'SH1','scene_id':'SC1'},{'id':'SH2','scene_id':'SC2'}]
    slots=[{'owner_type':'character','owner_id':'C1'},{'owner_type':'keyframe','owner_id':'SH1'}]
    s.scope_guard(scenes[:1],shots[:1],slots,scenes,shots,E1)
    with pytest.raises(ValueError,match='FUTURE_MEDIA'):s.scope_guard(scenes[:1],shots[:1],slots+[{'owner_type':'keyframe','owner_id':'SH2'}],scenes,shots,E1)
    with pytest.raises(ValueError,match='SCOPE_CHANGED'):s.scope_guard(scenes[:1],shots,slots,scenes,shots,E1)

def receipt(ep):
    body={'schema':s.VERSION,'project_id':'P','episode':ep,'owner_sha256':'owner','render_revision':4,
          'draft_sha256':'picture','delivery_sha256':'delivery','music_requested':False,'burn':False,'completion':'DRAFT_REVIEWED'}
    return dict(body,sha256=s.digest(body))

def test_prefix_recovery_and_tamper(tmp_path,monkeypatch):
    verified=[];monkeypatch.setattr(s,'verify_delivery',lambda st,h,p,ep,o,r:verified.append(ep))
    p=s.receipt_path(tmp_path,'P',E1);s.link.save(p,receipt(E1))
    assert s.completed_prefix(None,tmp_path,'P',{},[E1,E2])=={E1:receipt(E1)}
    assert verified==[E1]
    rec=receipt(E1);rec['render_revision']=5;s.link.save(p,rec)
    with pytest.raises(ValueError,match='RECEIPT_CHANGED'):s.read_receipt(tmp_path,'P',E1)
    p.unlink();s.link.save(s.receipt_path(tmp_path,'P',E2),receipt(E2))
    with pytest.raises(ValueError,match='COMPLETION_GAP'):s.completed_prefix(None,tmp_path,'P',{},[E1,E2])

def test_record_and_verify_prior_revision_without_rerender(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import sys
    owner={'sha256':'owner','ufs_serial_version':s.VERSION,'ufs_recipe_plan':{'recipe_id':'PHIMBO_VN','preview':{'recipe_inputs':{'strict_serial':True}}}}
    project={'revision':4};store=SimpleNamespace(path=tmp_path/'studio.db',project=lambda _:project)
    context=['same episode'];draft={'sha256':'picture','revision':4}
    delivered={'sha256':'delivery','revision':4,'state':'INTERNAL_PREVIEW_READY'}
    monkeypatch.setitem(sys.modules,'app.cp07_episode_binding',SimpleNamespace(capture=lambda *a:context[0],check_binding=lambda d,sha:sha=='same episode'))
    monkeypatch.setitem(sys.modules,'app.cp07_output_collector',SimpleNamespace(film_delivery=lambda *a,**k:delivered.copy()))
    cfg={'cp07_auto_music_preview':False,'burn_subtitles':False}
    monkeypatch.setitem(sys.modules,'app.hf16_fix01j',SimpleNamespace(settings=lambda *a:cfg))
    ref=tmp_path/'fix01j'/'P'/'edit'/E1/'4'/'draft_ref.json';s.link.save(ref,draft)
    rec=s.record_delivery(store,tmp_path,'P',E1,owner,{'sha256':'picture','completion':'DRAFT_REVIEWED','delivery':delivered})
    project['revision']=20
    assert s.verify_delivery(store,tmp_path,'P',E1,owner,rec)==delivered
    cfg['burn_subtitles']=True
    with pytest.raises(ValueError,match='SETTINGS_CHANGED'):s.verify_delivery(store,tmp_path,'P',E1,owner,rec)
    cfg['burn_subtitles']=False;context[0]='changed'
    with pytest.raises(ValueError,match='EPISODE_CHANGED'):s.verify_delivery(store,tmp_path,'P',E1,owner,rec)
    context[0]='same episode';delivered['sha256']='changed'
    with pytest.raises(ValueError,match='DELIVERY_CHANGED'):s.verify_delivery(store,tmp_path,'P',E1,owner,rec)
