# SMART AUTO UPDATE PRO — P1 STAGING ONLY

User direction: GPT + Tool for software development. Git transport does not require AI. Preserve film-production provider modes separately; no new Claude/Codex development controllers.

Baseline: e31fffb480c2ea232d60ab745cdf4803235024fb.

P1: isolated Git fetch from fixed release/windows-stable ref, archive manifest SHA-256 validation, Windows path checks, dependency change block, isolated compile and focused tests. No source overwrite, process termination, database migration, gateway stop or activation. Run STAGE_UPDATE_WINDOWS.bat only after installation and Git authentication. This is not the final updater.

Evidence: six focused tests passed in ChatGPT Linux environment; compileall for new files passed. No Windows acceptance, live Git fetch, full app regression or release published.

Remaining gates:
- Build release manifest from audited tracked source; exclude secrets/data; protect release branch and approve exact commit. Manifest checks integrity, not independent authenticity.
- Verify Windows archive behavior, package completeness and actual startup smoke with existing Python 3.12 x64 venv.
- Audit local runtime versus Git checkout; never replace local-only changes. Implement explicit safe source sync with secret allowlist and conflict detection, no forced push.
- Add single-instance updater/launcher lock, crash-safe transaction journal, source backup and verified rollback; keep existing runtime path and gateway dependencies compatible.
- Integrate all worker/queue producers, stop new admission, reconcile unresolved remote jobs, checkpoint, graceful close handshake. Never kill live process or blindly resend UNKNOWN. If no proven safe point, defer.
- Add production data migration compatibility and backup/restore policy; no rollback over newer live writes.
- Add controlled startup health, restart/resume, Vietnamese settings and monitor; scheduler/auto-check, sanitized result reporting.
- Test process interruption, power loss, concurrent launch, path collisions, Windows/Muse live acceptance before automatic activation.

No changes to main or production AI mode. No auto-merge or automatic release.
