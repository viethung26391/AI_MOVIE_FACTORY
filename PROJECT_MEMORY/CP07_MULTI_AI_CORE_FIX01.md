# CP07 MULTI-AI CORE PRO — FIX01 (development candidate)

Baseline Windows/GitHub: e31fffb480c2ea232d60ab745cdf4803235024fb; do not replace main or production data.
GPT FIRST development; optional Claude/Codex support is unrelated to film production modes.

## Scope
- AUTO SMART PRO requires an explicit valid selected provider set including Muse.
- Thread provider selection through authorization and adapters. Local technical jobs remain allowed in valid modes.
- Do not silently reinterpret an unsupported stored legacy engine as GPT + MUSE.
- Ledger takes an atomic send-boundary claim, rejecting duplicate claim and unresolved/terminal retries.
- Adapters do not mutate another worker's receipt when a send claim fails.
- Audit response is reusable only if its hash matches the original business response hash; old/modified/redacted results require reconciliation, never automatic resend.
- Claude disables HTTP redirects and marks transport uncertainty UNKNOWN, including the subclass previously caught as FAILED.
- Add offline policy, concurrent claim, cache and timeout/redirect regression tests.

## Acceptance
Candidate branch only. Tests added, not yet run on Windows. No live AI calls. No claim of full 9-mode production integration, API pool or CP07 completion. Legacy two-mode runtime remains; do not expose unwired modes in UI yet.
Run in an isolated worktree with Python 3.12:
`py -3.12 -m pytest -q tests/test_cp07_multi_ai_core_fix01.py tests/test_ai_exchange_ledger.py tests/test_ai_provider_adapters.py tests/test_hf16_fix01b.py tests/test_hf16_fix01d.py`
Also run full Windows regression before release. Legacy cached RECEIVED records without new business hash are intentionally not silently returned or resent; explicit reconciliation/migration is required. A lossless protected business cache, stable provider/account IDs, all call-site wiring, model capability, key pools, failover, Scene dispatch, artistic Best Take and CP07 live acceptance remain pending.
