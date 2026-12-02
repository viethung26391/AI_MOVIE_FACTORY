from copy import deepcopy
from types import SimpleNamespace
import pytest
from app import cp07_ufs_batch as b

ROWS=[{'title':'Bộ 1','idea':'Câu chuyện thứ nhất','episodes':2,'schedule':'S01E01 = 20:00'},
      {'title':'Bộ 2','idea':'Câu chuyện thứ hai','episodes':3,'schedule':''}]
SETUP={'bundle_sha256':'fixture','recipe_id':'PHIMBO_VN','recipe_inputs':{'so_bo':2,'che_do_chay':'AUTO_AZ','lich_chieu':'old','strict_serial':True}}


def test_per_series_inputs_preserved():
    rows,children=b.child_setups(SETUP,ROWS)
    assert rows==ROWS
    assert children[0]['recipe_inputs']=={'so_bo':1,'so_tap':2,'che_do_chay':'AUTO_AZ','lich_chieu':'S01E01 = 20:00','strict_serial':True}
    assert children[1]['recipe_inputs']=={'so_bo':1,'so_tap':3,'che_do_chay':'AUTO_AZ','strict_serial':True}
    assert SETUP['recipe_inputs']['so_bo']==2 and SETUP['recipe_inputs']['lich_chieu']=='old'


@pytest.mark.parametrize('n',[True,0,-1,1001,'2'])
def test_count_rejects_invalid(n):
    with pytest.raises(ValueError,match='COUNT'):b.count({'so_bo':n})


@pytest.mark.parametrize('change,code',[({'title':'  BỘ 1 '},'DUPLICATE'),({'idea':' CÂU CHUYỆN THỨ NHẤT '},'DUPLICATE'),
                                        ({'idea':''},'ROW_VALUE'),({'episodes':True},'ROW_VALUE'),({'schedule':['x']},'ROW_VALUE')])
def test_bad_rows(change,code):
    rows=deepcopy(ROWS);rows[1].update(change)
    with pytest.raises(ValueError,match=code):b.child_setups(SETUP,rows)


def test_manifest_binding_and_revision(tmp_path):
    rows,children=b.child_setups(SETUP,ROWS)
    projects={f'P{i}':dict(id=f'P{i}',title=r['title'],idea=r['idea'],episodes=r['episodes'],revision=0) for i,r in enumerate(rows,1)}
    rec=b.persist(tmp_path,list(projects.values()),children)
    st=SimpleNamespace(path=tmp_path/'studio.db',project=projects.get)
    assert rec['authorization']=='NOT_GRANTED' and rec['total_episodes']==5
    assert b.read_member(st,'P2',verify_setup=False)==(rec,rec['members'][1])
    projects['P2']['revision']=20
    assert b.read_member(st,'P2',verify_setup=False)[1]['index']==2
    projects['P2']['idea']='changed'
    with pytest.raises(ValueError,match='PROJECT_CHANGED'):b.read_member(st,'P2',verify_setup=False)
    projects['P2']['idea']=ROWS[1]['idea']
    p=b.paths(tmp_path,rec['batch_id'])/'manifest.json';changed=b.link.load(p);changed['total_episodes']=6;b.link.save(p,changed)
    with pytest.raises(ValueError,match='MANIFEST_CHANGED'):b.read_member(st,'P2',verify_setup=False)


@pytest.mark.parametrize('ids,n,code',[(['S01E01'],2,'COUNT_MISMATCH'),(['S01E01','S01E02'],1,'COUNT_MISMATCH'),
    (['S01E02'],1,'EPISODE_GAP'),(['S02E01'],1,'SEASON_GAP'),(['S01E01','S03E01'],2,'SEASON_GAP')])
def test_coverage(ids,n,code):
    with pytest.raises(ValueError,match=code):b.validate_episode_coverage([{'episode_id':ep} for ep in ids],n)


def test_exact_coverage():
    assert b.validate_episode_coverage([{'episode_id':ep} for ep in ['S02E01','S01E01','S01E02','S01E01']],3)==['S01E01','S01E02','S02E01']
