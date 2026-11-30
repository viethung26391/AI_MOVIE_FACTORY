# C3C3D — Muse prompt evidence audit
- HOTFIX02 Windows 76 PASS; UI showed MUSE_REFUSED for existing completed job. No replacement request authorized.
- Source review: collaboration draft duplicates structured project/scenes in request_documents and may duplicate rule bundle. Measure actual UTF-8 size, exact duplicate documents/rules, integrity, per-job terminal state. Never infer refusal cause from byte count. Add pre-send measurement to future Muse receipts without changing prompt or dispatch identity.
- Read-only CLI reports exact current REQUEST and local Muse receipt metadata, never prompt, response text, API key, or network call. Existing legacy receipts remain unchanged. No new provider requests. Tests pending Windows.
- Next: inspect real report and decide a separately versioned new-project packaging improvement; do not replay refused job.
