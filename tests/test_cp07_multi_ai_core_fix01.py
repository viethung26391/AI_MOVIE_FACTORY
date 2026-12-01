"""Offline regression: policy boundaries, one send claim, safe cached results."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fixture_legacy_direct import legacy_fake_direct
import requests

from app.ai_exchange_ledger import Ledger
from app.ai_provider_adapters import ClaudeTextAdapter, ClaudeHttpTransport, GeminiTextAdapter, UncertainAdapterError
from app.hf16_ai_router import production_allowlist, authorize_task, policy_snapshot, MULTI_MODES

@pytest.mark.parametrize("mode", [m for m in MULTI_MODES if m != "AUTO SMART PRO"])
def test_fixed_modes_local_available_and_muse_media_only(mode):
    assert authorize_task(mode, "EDL_RENDER", "LOCAL")["kind"] == "LOCAL"
    assert authorize_task(mode, "VIDEO_GENERATION", "MUSE", media=True)["kind"] == "MUSE_MEDIA"
    with pytest.raises(ValueError):
        authorize_task(mode, "VIDEO_GENERATION", "GEMINI", media=True)

@pytest.mark.parametrize("selection", [None, [], ["GPT"], ["MUSE", "OTHER"], "MUSE"])
def test_auto_requires_explicit_valid_selection(selection):
    with pytest.raises(ValueError):
        production_allowlist("AUTO SMART PRO", selection)

def test_auto_only_selected_providers():
    selection = ["MUSE", "CLAUDE"]
    assert production_allowlist("AUTO SMART PRO", selection) == {"MUSE", "CLAUDE"}
    assert policy_snapshot("AUTO SMART PRO", "SCRIPT", "CLAUDE", enabled_providers=selection)["provider"] == "CLAUDE"
    assert authorize_task("AUTO SMART PRO", "EDL_RENDER", "LOCAL", enabled_providers=selection)["kind"] == "LOCAL"
    for provider in ("GPT", "GEMINI"):
        with pytest.raises(ValueError, match="PROVIDER_NOT_ALLOWED"):
            authorize_task("AUTO SMART PRO", "SCRIPT", provider, enabled_providers=selection)

def test_auto_adapter_cannot_send_unselected(tmp_path):
    calls = []
    adapter = GeminiTextAdapter(tmp_path, "P", transport=lambda *args: calls.append(args) or {},
                                policy="AUTO SMART PRO", enabled_providers=["MUSE", "CLAUDE"])
    with pytest.raises(ValueError, match="PROVIDER_NOT_ALLOWED"):
        adapter.generate_json("SCRIPT", {"idea": "a"})
    assert calls == [] and adapter.ledger.records() == []

def test_atomic_send_claim_across_workers(tmp_path):
    barrier = Barrier(2)
    def worker():
        ledger = Ledger(tmp_path, "P")
        rec = ledger.begin("CLAUDE", "SCRIPT", "m", {"idea": "a"})
        barrier.wait(timeout=5)
        try:
            ledger.transition(rec["exchange_id"], "SENT_CONFIRMED")
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(worker)
        b = pool.submit(worker)
        assert sorted([a.result(timeout=10), b.result(timeout=10)]) == [False, True]
    assert Ledger(tmp_path, "P").records()[0]["state"] == "SENT_CONFIRMED"

@pytest.mark.parametrize("response", [{"nested": {"text": "x"*20001}}, {"text": "ok", "token": "secret"}])
def test_lossy_audit_not_business_cache(tmp_path, response):
    calls = []
    adapter = ClaudeTextAdapter(tmp_path, "P", transport=lambda *a: calls.append(a) or response)
    assert adapter.generate_json("SCRIPT", {"idea": "a"}) == response
    with pytest.raises(ValueError, match="cached business result unavailable"):
        adapter.generate_json("SCRIPT", {"idea": "a"})
    assert len(calls) == 1

def test_intact_result_cached_without_send(tmp_path):
    calls = []
    adapter = ClaudeTextAdapter(tmp_path, "P", transport=lambda *a: calls.append(a) or {"ok": True})
    assert adapter.generate_json("SCRIPT", {"idea": "a"}) == {"ok": True}
    assert adapter.generate_json("SCRIPT", {"idea": "a"}) == {"ok": True}
    assert len(calls) == 1

def test_actual_http_timeout_is_unknown(tmp_path):
    class Session:
        def post(self, *args, **kwargs):
            raise requests.Timeout("offline fake timeout")
    transport = ClaudeHttpTransport("fake-key", session=Session())
    adapter = ClaudeTextAdapter(tmp_path, "P", transport=transport)
    with pytest.raises(UncertainAdapterError):
        adapter.generate_json("SCRIPT", {"idea": "a"})
    assert adapter.ledger.records()[0]["state"] == "UNKNOWN"
    with pytest.raises(ValueError, match="unresolved"):
        adapter.generate_json("SCRIPT", {"idea": "a"})

def test_redirect_never_followed():
    class Response:
        status_code = 302
        ok = True
    class Session:
        def post(self, *args, **kwargs):
            assert kwargs["allow_redirects"] is False
            return Response()
    transport = ClaudeHttpTransport("fake-key", session=Session())
    with pytest.raises(UncertainAdapterError):
        transport("SCRIPT", {"idea": "a"}, "m")
