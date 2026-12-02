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
