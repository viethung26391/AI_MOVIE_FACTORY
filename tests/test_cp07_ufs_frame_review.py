from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from PIL import Image
from app import cp07_ufs_frame_review as f,cp07_ufs_prop_master as p
from app.media import file_sha256

OWNER={'ufs_prop_frame_review_version':f.VERSION,'ufs_prop_master_version':p.VERSION}
SLOT={'owner_type':'keyframe','owner_id':'SH1','project_id':'P','slot_id':'FRAME','role':'first_keyframe',
      'spec':json.dumps({'depends_on_asset_keys':['CHAR'],'prompt':'Locked scene'})}
ASSET={'asset_id':'IMG','owner_type':'keyframe','owner_id':'SH1','sha256':'a'*64}
PROP={'asset_id':'CUP','owner_type':'prop','owner_id':'PROP_CUP','sha256':'b'*64}
CHAR={'asset_id':'FACE','owner_type':'character','owner_id':'CHAR1','sha256':'c'*64}
PARENTS={'CHAR':'FACE','PROP':'CUP'}
OBJ={'props':[{'id':'PROP_CUP','tracks':[{'v':{'state':'held'}},{'v':{'state':'offscreen'}}]}]}

@pytest.fixture
def scope(tmp_path,monkeypatch):
    from app import cp07_studio_candidate as owner,native,hf16_direction
    marker=tmp_path/'owner.json';marker.write_text('{}')
    monkeypatch.setattr(owner,'owner_path',lambda *a:marker,raising=False)
    monkeypatch.setattr(owner,'read_owner',lambda *a:OWNER)
    monkeypatch.setattr(native,'get_slot',lambda st,pid,sid:{'owner_type':{'CHAR':'character','PROP':'prop'}[sid],'owner_id':{'CHAR':'CHAR1','PROP':'PROP_CUP'}[sid]})
    monkeypatch.setattr(native,'resolve',lambda st,pid,sid:{'CHAR':CHAR,'PROP':PROP}[sid])
    monkeypatch.setattr(f,'resolve_refs',lambda *a:[('PROP',PROP)])
    # Patch the actual imported module (also cached on the app package).
    monkeypatch.setattr(hf16_direction,'context_for',lambda *a:{'input_sha256':'input'})
    monkeypatch.setattr(hf16_direction,'approved',lambda *a:(OBJ,''))
    store=SimpleNamespace(path=tmp_path/'studio.db',shot=lambda *a:{'id':'SH1'},one=lambda *a:{'inputs':json.dumps(PARENTS)})
    return store


def test_frame_context_exact_refs_and_state(scope):
    ctx=f.frame_context(scope,'P',SLOT,ASSET,PARENTS)
    assert ctx['planned_prop_state']=={'PROP_CUP':{'state':'held'}}
    assert ctx['reference_labels']['PROP']['owner_id']=='PROP_CUP'
    tail=f.frame_context(scope,'P',dict(SLOT,role='last_keyframe'),ASSET,PARENTS)
    assert tail['planned_prop_state']=={'PROP_CUP':{'state':'offscreen'}} and tail['frame_endpoint']=='END'


@pytest.mark.parametrize('parents,code',[({'CHAR':'FACE'},'PROP_REFERENCES_CHANGED'),({'PROP':'CUP'},'REFERENCE_MISSING'),({'CHAR':'FACE','PROP':'WRONG'},'REFERENCE_CHANGED')])
def test_wrong_references_fail_before_review(scope,parents,code):
    with pytest.raises(ValueError,match=code):f.frame_context(scope,'P',SLOT,ASSET,parents)


def test_no_props_no_new_review(scope,monkeypatch):
    monkeypatch.setattr(f,'resolve_refs',lambda *a:[])
    assert f.frame_context(scope,'P',SLOT,ASSET,{'CHAR':'FACE'}) is None
    with pytest.raises(ValueError,match='PROP_REFERENCES_CHANGED'):f.frame_context(scope,'P',SLOT,ASSET,PARENTS)


def review(scope,decision='USE'):
    from app.cp07_ufs_auto_master import VERSION
    ctx=f.attempt_context(scope,'P',SLOT,ASSET)
    root=scope.path.parent/'hf16'/'P'/'ufs_master_review'/'FRAME'/'IMG';root.mkdir(parents=True,exist_ok=True)
    image=root/'comparison.png';Image.new('RGB',(128,128),'red').save(image)
    body={'schema':VERSION,'identity':f.digest({'schema':VERSION,'context':ctx}),
          'report':{'candidate_sha256':ASSET['sha256'],'decision':decision,'reason':'fixture'},
          'attachment_sha256':file_sha256(image),'human_approved':False}
    rec=dict(body,sha256=f.digest(body));f.link.save(root/'review.json',rec);return root,rec,ctx


def test_actual_comparison_hash_and_repair(scope):
    with pytest.raises(ValueError,match='REVIEW_REQUIRED'):f.assert_frame_review(scope,'P',SLOT,ASSET)
    review(scope,'REPAIR')
    with pytest.raises(ValueError,match='REVIEW_CHANGED'):f.assert_frame_review(scope,'P',SLOT,ASSET)
    root,rec,ctx=review(scope)
    assert f.verify_receipt(scope.path.parent,'P',SLOT,ASSET,ctx)==rec
    f.assert_frame_review(scope,'P',SLOT,ASSET)
    Image.new('RGB',(128,128),'blue').save(root/'comparison.png')
    with pytest.raises(ValueError,match='REVIEW_CHANGED'):f.assert_frame_review(scope,'P',SLOT,ASSET)


def test_binding_cannot_reuse_other_direction(scope):
    root,rec,ctx=review(scope)
    with pytest.raises(ValueError,match='REVIEW_CHANGED'):f.verify_receipt(scope.path.parent,'P',SLOT,ASSET,dict(ctx,direction_sha256='different'))


def test_historical_owner_has_no_new_requirement(scope,monkeypatch):
    from app import cp07_studio_candidate as owner
    monkeypatch.setattr(owner,'read_owner',lambda *a:{})
    assert not f.required(scope,'P',SLOT)
    f.assert_frame_review(scope,'P',SLOT,ASSET)
