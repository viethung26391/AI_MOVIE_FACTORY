"""MEGA01 enhanced conversation policy, legacy V1 remains unchanged."""
import pytest
from app import cp07_conversation_integration as c,cp07_native_output as n
from app.cp07_smart_duration import policy
from app.cp07_unified_router import RouteError

@pytest.mark.parametrize('contract,expected',[
    (policy(30),'pacing preference, not a fixed duration'),
    (policy(30,'FLEXIBLE',min_seconds=25,max_seconds=40),'25 to 40 seconds'),
    (policy(30,'FIXED',tolerance_seconds=2),'28 to 32 seconds'),
])
def test_actual_duration_policy(contract,expected):
    p={'language':'vi-VN','target_sec':30}
    old=c.facts_from(p,{'smart_duration_policy':contract})
    assert 'duration_policy' not in old and 'target_sec' not in old
    new=c.facts_from(p,{'smart_duration_policy':contract},enhanced=True)
    assert expected in new['duration_policy'] and 'target_sec' not in new

def test_enhanced_gateway_negotiation():
    identity,req=n.make_request('P','T','SCREENPLAY',{},'schema')
    p={'protocol':c.VERSION,'facts':{'language':'vi-VN'},'max_turns':3,'question_mode':c.EXACT_MODE}
    caps={'conversation_protocol':c.VERSION,'conversation_max_turns':3}
    with pytest.raises(RouteError,match='MEGA_GATEWAY'):c.decorate(req,identity,p,caps)
    out=c.decorate(req,identity,p,dict(caps,conversation_exact_questions_v2=True,conversation_review_receipt_v1=True))
    assert out['conversation_policy']==p and out['id']!=req['id']
    assert 'English or Vietnamese' in out['prompt']
    assert out['prompt'].count(req['output_contract']['marker'])==1
