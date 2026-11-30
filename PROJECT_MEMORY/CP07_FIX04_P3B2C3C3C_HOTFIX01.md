# CP07 FIX04 P3B2C3C3C HOTFIX01 — Studio initial revision gate
- Windows C3C3B: 8 offline PASS; read-only Gateway PASS with managed key; 10 accounts, 9 observed free, 1 RECHECK_ON_NEXT_LEASE. No paid job submitted.
- Live GUI creation produced REV 1 (DIALOGUE_POLICY) with no scenes/shots and CP07_NEW_PROJECT_ONLY. Source diagnosis: Studio.create_project calls dialogue_r7.set_policy, which bumps project revision. Accept exact initialization history only, retain actual base revision and reject execution history. Valid FIX01J settings alone may exist before execution; other files remain blocked.
- New regression tests cover the actual initialization path and negative cases. Windows and real film acceptance pending. No production deployment or migration.
