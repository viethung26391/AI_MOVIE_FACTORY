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


@pytest.mark.parametrize('ufs_enabled',[False,True])
def test_real_slots_router_receipt_and_refusal_preserved(tmp_path,monkeypatch,ufs_enabled):
    """Real native DB + mock media/text; no provider calls."""
    from types import SimpleNamespace
    from app import pro_master as pm,native,r8_engine as eng,gpt_gateway_link as link
    from app.canvas_direct import Plan
    from app.cp07_production_policy import normalize
    from app.cp07_studio_candidate import owner_path
    from app.cp07_unified_router import TextEndpoint
    from app.cp07_master_reference_plan import acquire,scene_context,decision,filter_slots,required_sheets,INSTRUCTION
    from test_r8_engine import make,pump,approve,FakeMuse
    db,pid=make(tmp_path)
    try:
        media=FakeMuse()
        assert pump(eng.Engine(db,tmp_path,pid,'','master',media,professional=True))[0]=='COMPLETE'
        approve(db,pid)
        missing=next(s for s in native.rows(db,pid) if pm.is_sheet(s))
        jid=db.save_job(pid,missing['slot_id'],'AUTO_POOL','image')
        db.update_job(jid,'failed',error='REFUSED')
        assert pump(eng.Engine(db,tmp_path,pid,'','master',media,professional=True))[0]=='BLOCKED'
        assert len(media.calls)==5
        for s in native.rows(db,pid):
            if pm.is_sheet(s) and s['slot_id']!=missing['slot_id']:
                pm.approve(db,pid,s['slot_id'],pm.candidates(db,pid,s)[0]['asset_id'])
        policy=normalize('MUSE ONLY')
        owner={'sha256':'a'*64,'studio_intelligence':True,'policy':policy,'connections':{'MUSE':{'model_id':'fake','connection_id':'M1'}}}
        if ufs_enabled:
            from test_ufs_curated_recipe import production_owner
            owner.update(production_owner())
        link.save(owner_path(tmp_path,pid),owner)
        monkeypatch.setattr('app.cp07_studio_candidate.read_owner',lambda *_:owner)
        p=Plan(db,pid);sc=p.scenes[0];ctx=scene_context(db,pid,p,sc)
        assert ctx and missing['slot_id'] not in ctx['protected_sheet_ids']
        if ufs_enabled:
            assert set(ctx['ufs_recipe_reference']['stage_guidance'])=={'masters','keyframe','continuity'}
            assert ctx['ufs_recipe_reference']['dispatch_authorized'] is False
        else:assert 'ufs_recipe_reference' not in ctx
        assert 'REFUSED' not in str(ctx)
        calls=[]
        def invoke(task,c,instruction):
            calls.append(task)
            return {**{k:c[k] for k in ('schema','scene_id','input_sha256')},
                    'sheets':[{'sheet_id':s['slot_id'],'required':s['slot_id']!=missing['slot_id'],
                               'image_slots':[c['image_slots'][0]['slot_id']] if s['slot_id']!=missing['slot_id'] else [],
                               'reason':'Required for visual reference' if s['slot_id']!=missing['slot_id'] else 'No specific reference function for this scene'} for s in c['sheets']]}
        rt=SimpleNamespace(endpoints={'MUSE':TextEndpoint('MUSE','M1','fake',lambda:True,invoke)},args=lambda:{k:policy[k] for k in ('mode','enabled_providers','priority')})
        assert acquire(db,pid,p,sc,rt)=='AI_PLAN_READY'
        assert acquire(db,pid,p,sc,rt)=='REUSED'
        assert calls==[TASK] and len(media.calls)==5
        _,_,slots=p.scope(sc['episode_id'],sc['id'])
        assert missing['slot_id'] not in {s['slot_id'] for s in filter_slots(db,pid,p,sc,slots)}
        assert missing['slot_id'] not in {s['slot_id'] for s in required_sheets(db,pid,p,sc,slots)}
        assert db.one('SELECT status,error FROM muse_jobs WHERE id=?',(jid,))=={'status':'failed','error':'REFUSED'}
        assert decision(db,pid,p,sc) is not None
        receipt=tmp_path/'hf16'/pid/'unified_text_v1'/(task_id(ctx)+'.result.json')
        result=link.load(receipt);result['sheets'][0]['reason']='tampered'
        link.save(receipt,result)
        assert decision(db,pid,p,sc) is None
        assert len(required_sheets(db,pid,p,sc,slots))==4
        assert not native.get_slot(db,pid,missing['slot_id'])['selected_asset_id']
    finally:db.close()
