# MEGA05 FIX02B — SMART STARTUP / exact project reconnect
Baseline FIX02A f739b48c87425bd16ed458031a78d5ca6cb6fbc4: 820 offline pass before fixture-only correction, then 17 targeted pass. Live read-only gateway check, refusal preservation and partial Master approval observed (8/9).
- Explicit installation roots HUNGPV_GPT_GATEWAY_ROOT and HUNGPV_MUSE_GATEWAY_HOME separate existing gateway installation from checkout and movie-data home. Unset variables retain original isolation. No automatic installation or credential migration.
- Reconstruct saved CP07 owner from exact account/model/effort digest and available authenticated catalog. No fallback to first model. Verify owner and runtime via existing bound_runtime; no request submission. Auto reconnect current project after catalog, and on explicit production if missing. Legacy direct-key owner still requires explicit reconnect. OAuth sign-in and queue enable still require authorization when unavailable.
- Refresh existing listening GPT service even after earlier failure. No automatic restart or queue enable from timer.
- Display updated release title.
- Not implemented: AI-authored optional Master role/dependency plan, artistic auto approval, automatic production restart after reopening. Existing sheet requirements and refusal latch unchanged. Independent scenes already supported by scoped engine; full-film completion remains gated by required refs. No false approval of missing mother expression.
- New focused tests authored; Windows offline/live acceptance pending. No gateway code, project data or receipt mutation.
