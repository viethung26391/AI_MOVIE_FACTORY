# CP07 MEGA08 FIX01 — Main workspace storage layout

Base: 5038bd219b4b7d06281284f215f68b74c5ee7e89, Windows MEGA08 transition accepted by user. This branch adds storage routing, not a new production engine.

## Design
- Source remains 01. Muse Video on main. New physical namespaces 02. DATA, 03. MEDIA, 04. OUTPUTS, 05. GATEWAYS, 06. RUNTIME, 07. BACKUPS, 08. LOGS and 99. old are outside the Git checkout.
- Original Documents home is a retained account/database anchor; 02. DATA/ORIGINAL links to it. Existing Muse/GPT installations, credentials, Python runtimes and their live processes are untouched. Never stop a gateway simply to rearrange its folder.
- Move the D: live film home to 02. DATA/LIVE_FILM where safe, preserve its former path as a directory junction. Relocate classified media and episode derivatives/records to 03. MEDIA and 04. OUTPUTS. Preserve old paths in DB, receipts, and checkpoint hashes. Existing diagnostics stay at their original physical location and are linked from 08. LOGS. Existing original backups are linked; prior transition backups and live backups may be physically moved. Known runtime/gateway locations are directory links, not duplicate installs. FFmpeg discovery is informational.
- Unknown reparse/EFS trees are retained and reported, rather than traversed/deleted. Cross-volume copy uses Robocopy security-aware copying and verifies default data stream SHA-256, file sizes, directory inventory and root ACL. The previous physical source is retained under *_PRE_LAYOUT_* until separate live acceptance. No automatic deletion of those backups. No claim of complete preservation of every NTFS metadata/alternate stream.
- New episode output and film records use managed output routing; the app retains legacy path strings. New files under media continue to follow the media junction.
- If both Studio instances are closed, migrate after pinned main update and successful regression. Gateways need not stop. Durable intent journal, verified moves and reverse-order rollback on an ordinary exception; interrupted/ambiguous operations require review rather than blind replay. No manual force-delete or moving junction targets from Explorer.
- Old TEST_02: only remove a registered shared worktree if pristine including ignored files, commit integrated and no detected old-path references. Otherwise archive with all local files when safe; keep in place on reference/scan/operation uncertainty. Other old worktrees and data untouched.
- Run: python MIGRATE_MAIN_STORAGE.py --apply from 01. Muse Video after the guarded UPDATE_MAIN_WORKSPACE.ps1. Inspect local migration report, not raw credentials. Layout READY proves migration checks, not live production acceptance. Existing two DBs remain separate. Actual physical movement depends on inventory and NTFS capabilities.
- GPT2API chat-only policy, full film live acceptance and further UI changes are separate. No direct AI-to-AI. Collaboration continues through shared Git and Project Memory.

## Verification
Added tests for hash verification, read-only DB checks, reference checks, manifest state, real Windows junction moves/rollback, nested episode routing and new-project outputs. Windows execution and full regression are pending the user's run. Never claim PASS from code creation alone.
