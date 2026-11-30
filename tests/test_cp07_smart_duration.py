import pytest
from app.cp07_smart_duration import policy,check_plan
def plan(keep=7000):
    return {'scenes':[{'key':'s','episode_id':'S01E01','dialogues':[{'dialogue_id':'D','shot_start_ms':1000,'shot_end_ms':3000}]}],
            'shots':[{'key':'sh'+str(i),'scene_key':'s','estimated_seconds':10,'continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(keep),'audio':{'dialogue_ids':['D'] if i==0 else []}} for i in range(5)]}
def test_auto_not_exact():
    r=check_plan(plan(),policy(30))
    assert r['source_ms']==50000 and r['keep_ms']==35000
def test_flexible_and_fixed():
    check_plan(plan(),policy(30,'FLEXIBLE',min_seconds=30,max_seconds=40))
    with pytest.raises(ValueError,match='FINAL_RANGE'):check_plan(plan(),policy(30,'FIXED',tolerance_seconds=1))
    check_plan(plan(6000),policy(30,'FIXED',tolerance_seconds=0))
def test_protect_dialogue():
    with pytest.raises(ValueError,match='speech'):check_plan(plan(2000),policy(30))
def test_no_implicit_buffer():
    p=policy(30);assert p['min_final_ms'] is None and p['max_final_ms'] is None and not p['per_scene_quota']
