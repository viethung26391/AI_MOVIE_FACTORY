from copy import deepcopy
from types import SimpleNamespace
import pytest
from app import cp07_ufs_serial_author as a

CTX={'project':{'episodes':2,'language':'vi-VN'},'task_contract':{},'facts':[]}
OUT={'schema':a.OUTLINE,'overview':{k:k for k in a.OVERVIEW},'episodes':[
    {'episode_id':'S01E01','story':'First','continuity_in':'start','continuity_out':'door'},
    {'episode_id':'S01E02','story':'Second','continuity_in':'door','continuity_out':'end'}]}

def episode(ep,sid):
    return {'schema':a.EPISODE,'episode_id':ep,'scenes':[{'id':sid,'script':'Detailed script','continuity':'Exact states','priority':True}],'carry_out':'Door open '+ep}

@pytest.mark.parametrize('change',[lambda o:o['episodes'].pop(),lambda o:o['episodes'].reverse(),lambda o:o['episodes'][1].update(episode_id='S01E01'),lambda o:o['overview'].update(world=''),lambda o:o['episodes'][1].update(episode_id='S03E01')])
def test_outline_rejects_bad_coverage(change):
    o=deepcopy(OUT);change(o)
    with pytest.raises(ValueError):a.validate_outline(o,2)


def test_exact_episode_scope_and_duplicate():
    with pytest.raises(ValueError,match='SCOPE'):a.validate_episode(episode('S01E02','SC2'),'S01E01',set())
    with pytest.raises(ValueError,match='DUPLICATE'):a.validate_episode(episode('S01E01','SC1'),'S01E01',{'SC1'})


def test_staged_authoring_and_predecessor(tmp_path):
    calls=[]
    def dispatch(client,folder,base,stage,task,ctx,prompt):
        calls.append((stage,task,deepcopy(ctx)))
        if stage=='UFS_OUTLINE':return deepcopy(OUT),'GPT'
        ep=stage.removeprefix('UFS_EP_');return episode(ep,'SC'+ep[-2:]),'MUSE'
    c=SimpleNamespace(draft_context_version=None)
    draft,provider,proof=a.draft_series(c,tmp_path,'PKG',CTX,lambda _:None,dispatch)
    assert [x[0] for x in calls]==['UFS_OUTLINE','UFS_EP_S01E01','UFS_EP_S01E02']
    assert calls[1][2]['ufs_episode_scope']['previous_authored_carry'] is None
    assert calls[2][2]['ufs_episode_scope']['previous_authored_carry']['draft_sha256']==proof['episodes'][0]['draft_sha256']
    assert calls[2][2]['ufs_episode_scope']['used_scene_ids']==['SC01']
    assert [x['episode_id'] for x in draft['scenes']]==['S01E01','S01E02']
    assert proof['draft_sha256']==a.digest(draft) and provider=='GPT'
    assert proof['basis'].endswith('NOT_OBSERVED_FOOTAGE')
    assert CTX=={'project':{'episodes':2,'language':'vi-VN'},'task_contract':{},'facts':[]}


def test_failed_stage_never_advances(tmp_path):
    calls=[]
    def dispatch(client,folder,base,stage,task,ctx,prompt):
        calls.append(stage)
        if stage=='UFS_OUTLINE':return OUT,'GPT'
        raise ValueError('UNKNOWN_NO_RESEND')
    with pytest.raises(ValueError,match='UNKNOWN_NO_RESEND'):
        a.draft_series(SimpleNamespace(draft_context_version=None),tmp_path,'PKG',CTX,lambda _:None,dispatch)
    assert calls==['UFS_OUTLINE','UFS_EP_S01E01']
