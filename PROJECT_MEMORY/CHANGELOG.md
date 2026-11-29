# CHANGELOG

## 2026-11-29 audit remediation
- Fixed AI ledger identity to hash full secret-free fingerprint, not truncated redacted audit payload.
- Added atomic FileLock around ledger begin/transition to prevent concurrent duplicate claims.
- Classified Claude HTTP transport errors after send as UNKNOWN/uncertain; no auto resend.
- Allowed LOCAL technical tasks through Multi-AI production allowlist.
- Added Project Memory synchronized baseline/checklist/progress.

Evidence: 97 local tests passed; compileall PASS.
