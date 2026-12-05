import pytest
from app.cp07_hub_boundary import CONTRACT_VERSION, PRODUCTION_ENABLED, HubNotReady, select_backend


def test_draft_default_keeps_existing_runtime():
    assert CONTRACT_VERSION == '1.0-draft'
    assert PRODUCTION_ENABLED is False
    assert select_backend() == 'LEGACY'
    assert select_backend(bound_backend='LEGACY') == 'LEGACY'


@pytest.mark.parametrize('binding', [None, 'LEGACY', 'HUB'])
def test_hub_request_never_dispatches_or_falls_back(binding):
    with pytest.raises(HubNotReady, match='NOT_ACCEPTED_NO_DISPATCH'):
        select_backend(request_hub=True, bound_backend=binding)


def test_hub_bound_unknown_cannot_return_to_legacy():
    with pytest.raises(HubNotReady, match='NOT_ACCEPTED_NO_DISPATCH'):
        select_backend(bound_backend='HUB')


@pytest.mark.parametrize('args', [{'request_hub': 1}, {'bound_backend': 'OTHER'}])
def test_invalid_binding_fails_closed(args):
    with pytest.raises(HubNotReady, match='BACKEND_INVALID'):
        select_backend(**args)


from app.cp07_hub_boundary import inspect_center, TOOL_ID, CENTER_CONTRACT_VERSION

class CenterFixture:
    def __init__(self):
        self.calls=[]
        self.health={'tool_id':TOOL_ID,'contract_version':'1.0-draft','mode':'PREFLIGHT_ONLY','live_ready':False}
        self.caps={'contract_version':'1.0-draft','live_ready':False,'capacity_basis':'REGISTRY_CONFIGURATION_ONLY',
                   'providers':{p:{'verified':False,'enabled':False,'live_ready':False} for p in ('gpt','muse')}}
        self.description={'contract_version':'1.1-staging','sdk_version':'1.1-candidate',
            **dict.fromkeys(('dispatch_enabled','production_ready','conversation_execution_verified',
                           'provider_results_verified','root_scoped_ack_verified'),False)}
        self.status={'tool_id':TOOL_ID,'contract_version':'1.1-staging','production_ready':False,
                     'dispatch_enabled':False,'hub_status':'ONLINE','providers':{'gpt':{},'muse':{}},
                     'active_jobs':None,'private':'SECRET'}
    def inspect(self):self.calls.append('inspect');return {'health':self.health,'capabilities':self.caps}
    def contract(self):self.calls.append('contract');return self.description
    def monitor(self):self.calls.append('monitor');return self.status
    def submit(self,*a,**k):raise AssertionError('No dispatch')
def test_actual_center_contract_only_observes():
    client=CenterFixture()
    result=inspect_center(client)
    assert client.calls==['inspect','contract','monitor']
    assert result['connection']=='PREFLIGHT_VERIFIED' and result['production_ready'] is False
    assert result['provider_execution']=='NOT_VERIFIED'
    assert 'SECRET' not in str(result) and 'active_jobs' not in result
def test_aff_token_identity_never_accepted():
    client=CenterFixture();client.health['tool_id']='aff'
    with pytest.raises(HubNotReady):inspect_center(client)
    assert client.calls==['inspect']
def test_missing_muse_scope_never_accepted():
    client=CenterFixture();del client.caps['providers']['muse']
    with pytest.raises(HubNotReady):inspect_center(client)
    assert client.calls==['inspect']
def test_future_capability_requires_separate_acceptance():
    client=CenterFixture();client.caps['providers']['gpt']['verified']=True
    with pytest.raises(HubNotReady):inspect_center(client)
def test_staging_upgrade_does_not_unlock_production():
    client=CenterFixture();client.description['dispatch_enabled']=True
    with pytest.raises(HubNotReady):inspect_center(client)
    assert client.calls==['inspect','contract']
def test_other_tool_monitor_cannot_be_bound():
    client=CenterFixture();client.status['tool_id']='aff'
    with pytest.raises(HubNotReady):inspect_center(client)
def test_degraded_center_is_not_provider_ready():
    client=CenterFixture();client.status['hub_status']='DEGRADED'
    result=inspect_center(client)
    assert result['hub_status']=='DEGRADED' and not result['dispatch_enabled']
def test_raw_sdk_exception_not_exposed():
    client=CenterFixture()
    def failed():raise RuntimeError('SECRET')
    client.inspect=failed
    with pytest.raises(HubNotReady,match='^CENTER_PREFLIGHT_FAILED$'):inspect_center(client)
