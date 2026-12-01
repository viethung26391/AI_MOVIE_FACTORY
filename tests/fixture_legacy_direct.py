"""Only explicitly imported legacy fake-transport mechanics tests.

Hypothetical authorization is simulated in the test process; this does NOT
accept live access or test production admission. Block real HTTP everywhere
in these tests. No application option or environment override is introduced.
"""
import pytest
import requests
from app import cp07_credit_guard as credit

@pytest.fixture(autouse=True)
def legacy_fake_direct(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('Legacy fixture must not use real HTTP')
    monkeypatch.setattr(requests.sessions.Session,'request',forbidden)
    monkeypatch.setattr(credit,'direct_block_reason',lambda provider,task=None:None)
