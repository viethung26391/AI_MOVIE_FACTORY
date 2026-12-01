# CP07 MEGA08 FIX01B — Recovery from Windows ACL verification failure

Base main: 5c9f96b2f90fb41b4547791e7f86d4563efbf65b.
The user's FIX01 source passed 1372 regression tests, then source was restored to main and pushed. Physical migration stopped during the C: ORIGINAL media copy at the raw root SDDL comparison. The source rollback journal must be checked before retry.

This patch changes only the local migration and its regression tests. It verifies a completed previous rollback and restored paths before retry; reuses an exactly matching retained copy after secure ACL application/verification, rather than blindly recopying. Cross-volume permission comparison normalizes inherited DACL entries to explicit entries, requires protected destination DACLs and matching owner, group, normalized access list across all copied directories/files. No weakening of ACL checks, no administrator privilege escalation or takeown. A failure of secure copying can retain the verified unchanged original and expose it through a canonical junction; ambiguous errors still stop. Retained copies are not deleted. An alias is not a physical relocation and is reported as RETAINED. The old account/database anchor, Gateway processes and installed runtimes remain untouched.

Expected canonical namespaces: 01. Muse Video, 02. DATA, 03. MEDIA, 04. OUTPUTS, 05. GATEWAYS, 06. RUNTIME, 07. BACKUPS, 08. LOGS, 99. old. Existing legacy paths may remain as compatibility junctions; TEST_02 is retired only if safe. No unconditional deletion or database merge. Cross-volume original backups remain until real production acceptance. A migration READY result does not prove all files physically moved, or live film completion. Windows execution of the new regression tests and actual retry is pending.

Development remains ChatGPT-only as directed by the user. No production-provider changes or additional AI integration in this patch.
