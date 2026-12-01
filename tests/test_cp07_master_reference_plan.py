import pytest
from app.cp07_master_reference_plan import VERSION,TASK,validate,task_id
from app.cp07_unified_router import RouteError,plan_route

def context():
    return {'schema':VERSION,'project_id':'P','scene_id':'SC','input_sha256':'x','owner_sha256':'y',
            'sheets':[{'slot_id':'S1'},{'slot_id':'S2'}],
            'image_slots':[{'slot_id':'I1'},{'slot_id':'I2'}],'protected_sheet_ids':['S1']}
def result():
    return {'schema':VERSION,'input_sha256':'x','scene_id':'SC','sheets':[
        {'sheet_id':'S1','required':True,'image_slots':['I1'],'reason':'explicit reference'},
        {'sheet_id':'S2','required':False,'image_slots':[],'reason':'no close reaction in this scene'}]}
def test_optional_only_with_complete_ai_decision():
    assert validate(context(),result())==result()
@pytest.mark.parametrize('mutation',['protected','missing','duplicate','foreign','target','identity','empty_reason','wrong_type','required_no_target'])
def test_invalid_decision_never_waives(mutation):
    d=result()
    if mutation=='protected':d['sheets'][0].update(required=False,image_slots=[])
    elif mutation=='missing':d['sheets'].pop()
    elif mutation=='duplicate':d['sheets'][1]['sheet_id']='S1'
    elif mutation=='foreign':d['sheets'][1]['sheet_id']='OTHER'
    elif mutation=='target':d['sheets'][1].update(required=True,image_slots=['OTHER'])
    elif mutation=='identity':d['input_sha256']='other'
    elif mutation=='empty_reason':d['sheets'][1]['reason']=''
    elif mutation=='wrong_type':d['sheets'][1]['required']='false'
    else:d['sheets'][1]['required']=True
    with pytest.raises(RouteError):validate(context(),d)
def test_claim_stays_same_when_input_changes():
    c=context();a=task_id(c);c['input_sha256']='changed';assert task_id(c)==a
    c['scene_id']='OTHER';assert task_id(c)!=a
def test_route_text_in_allowed_mode():
    assert plan_route('GPT + MUSE',TASK)['order']==['GPT','MUSE']
    assert plan_route('MUSE ONLY',TASK)['order']==['MUSE']
