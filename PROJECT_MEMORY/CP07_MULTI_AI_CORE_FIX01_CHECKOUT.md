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
