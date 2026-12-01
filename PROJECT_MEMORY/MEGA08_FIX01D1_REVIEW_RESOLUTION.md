# FIX01D1 — Gemini review candidate (not accepted)
Review base e002abc6b8650da473df1a5cb5bdbad11c0d7bfc; integration base a2f92f19df36d524d1a7321564ad7a5f7e2c8b68.
ChatGPT sole implementation owner; Gemini read-only. No DB schema change, media move, account reload, Gateway restart or production job.
| ID | State | Evidence and scope |
| --- | --- | --- |
| REV-01 | FIXED (candidate) | app/main.py now bootstraps before ui import; launch.py already did; ASR spawn child validates before media import. Pending Windows launcher smoke. |
| REV-02 | VERIFIED | Existing audit hook raises; do not globally relax it while internal routes are incomplete. Source routing and explicit export authorization require a controlled patch. |
| REV-03 | FIXING | Existing D1A routes export defaults only; output and media source routes still require audit and compatibility. No migration or new alias changes in this candidate. |
| REV-04 | FIXING | Archive DB source/file reparse check added before resolve; remaining schema upgrade, runtime roots, CLI, subprocess and model routes pending. Existing C credentials stay authoritative. |
| REV-05 | FIXED (candidate source) | Both Studio and Gateway reject codex/work case-insensitively on model admission; catalog filters, submit/repair/queued execution and low-level response transport guarded. Historic receipts remain readable; no running Gateway restart. Gateway effective enforcement only after controlled next launch and tests. |
| REV-06 | FIXING | Both current duplicate pairs already have identical Git blob SHAs; byte equality regression added. Full SHA256SUMS regeneration pending. |
| REV-07 | FIXING | Line numbers on new commit bundles, safe exception function and event-time commit on new exception projections, expanded categories, latest test result and allowlisted XML type, index with safe changed published paths. Old reports remain historical. Raw diff intentionally excluded for privacy. Archive workflow, installed Muse source, system health, full incident digest and persistent event-origin fields pending. Never dump arbitrary failure text or installed credentials. |
No WINDOWS test run observed. No item marked TESTED or CLOSED. Use the existing isolated main updater only after full candidate review; gateway tests must run separately, existing running gateway must not be stopped by this release.
