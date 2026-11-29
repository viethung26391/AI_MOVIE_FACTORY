# CP07 FIX01 — Windows checkout integrity remediation

## Evidence
Windows Python 3.12.10 isolated worktree at 1db024cc5d9e6252b84388ddaf13ddffabbe6b79: 40 passed, 3 failed (2.58s).
All three failures raised HF16 rule pack hash mismatch in workflows/V81.
GitHub inspection: no .gitattributes at that commit. Computed raw UTF-8 SHA-256 for V8, V81, V82, V83, V84, V85, V86 Rule Packs and 5 SKILL_LIBRARY_V84 sources; all 12 match committed manifests. Simulated LF-to-CRLF changes break all 12. V81 expected LF hash 5db54e90ab7525a54b82cf7bdd8320e6b165e6f0af940cb6e04627fbb6f571b7; simulated CRLF hash 83884135142216593a1a69da105fcef20bfd8d5e3f0412304c09a99b540b57d8.
Windows actual failed file hash has not yet been compared, so CRLF remains a strongly supported hypothesis until the fresh checkout passes.

## Change
Preserve exact bytes of workflows/ with Git attributes -text. Do not change any workflow or skill file, manifest, original validator or hash policy. Add 13 integrity cases (7 packs, 5 skill files, CRLF rejection).
Fresh isolated worktree required: changing attributes alone may not rewrite an existing checkout.
Main and production data unchanged. No API calls.
Next: run original five test files plus tests/test_cp07_workflow_checkout_integrity.py in a fresh worktree, then full regression before release. Multi-AI routing, pools, and other CP07 work remain pending.

## Second Windows run
Commit 3cf02e218a24703aaefb244ebd28340803962baf: 53 passed, 3 failed (2.68s). All raw-hash checks passed, including V81; the three original failures no longer occur. The three new failures were in our new test: V84/V85/V86 bundle manifests have version 8.4.0-fix02-preview.3.2 while their immutable Rule Pack is byte-identical to V83 (8.3.0-fix02-preview.3). V86 separately declares workflow_version 8.6. README documents confirm inherited V83 rules and later overlays. The strict runtime loader is intentionally unchanged. Test now verifies exact byte equality, manifest digest, original pack version, overlay manifest version and rule count, rather than treating bundle version as rule-pack version. No workflow content or manifest changed. Third Windows test pending. No production deployment.

## Third Windows run and full regression
Owner-reported Windows Python 3.12.10 at f8d8de328dd7b907fb5892403e5d4da5b5aa336f: targeted suite 56 passed in 2.45s. Full tests: 625 passed, 3 failed in 175.25s. Two genre tests read UTF-8 receipts with implicit Windows cp1252, causing UnicodeDecodeError. Fix: explicit UTF-8 in both test reads. R8 GUI smoke expected old 40-second source estimate, but Creative form currently defaults to 30-second target and 100% reserve (60-second source). Smoke now exercises actual default and explicitly changes to 33% (40-second source), then restores 100%. No runtime UI or duration policy changed; no assertions skipped. This is test-only compatibility remediation; subsequent GUI stages previously not reached must still pass. Full rerun pending. No live tests or deployment. Main remains e31fffb.

## Fourth Windows run
Owner log for cd84cf1a84bbc589f9c12f9c24d67f6c8c75caf1: 627 passed, 1 failed in 167.71s. UTF-8 and duration assertions now pass. R8 smoke fails because it compares the stack page to the embedded Editor instead of its QScrollArea. Source inspection of hf13_ui.Shell confirms editor_scroll is stack page 2, owns editor, and go(7) selects page 2. Correct smoke asserts page identity, embedded editor identity, editor/timeline visibility and hidden technical JSON. No runtime UI changes, no skipped checks. Next run targeted R8 smoke first; full regression after it passes. Main unchanged, no live acceptance.

## Fifth Windows run — targeted GUI smoke
Owner log at 22481e7945540044d73b99937da3929acfbba8db: GUI navigation/duration checks pass, then timeout in Master creation (27.80s, calls=0, jobs=[], busy=True). Source inspection: r8_ui starts Engine with autonomous=True; r8_engine.refresh_pool calls accounts() and pool_health(), while Fake Muse in r8_gui_smoke only had health/image/download/video. Missing methods are caught as pool_view=None, and actual scheduling deliberately waits for gateway availability. Add one synthetic eligible account and matching HF16_POOL_HEALTH_V1 response, verify both calls and eligible image count, expose actual snapshot status/errors in timeout diagnostics. Keep real engine admission gates, HTTP block, exact six image submissions, approvals and duplicate-prevention assertions unchanged. No production source behavior changed, no live calls or deployment. Targeted rerun pending.
