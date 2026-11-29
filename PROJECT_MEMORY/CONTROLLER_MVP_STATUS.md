# HUNGPV CONTROLLER MVP — STATUS

As-of 29/11/2026: local dry-run foundation only.

Implemented:
- `app/controller_models.py`: validated repo/issue/task envelope, inert issue body hash, state enum, safe slug.
- `app/controller_store.py`: SQLite controller issue claim/event store with unique fingerprint dedup.
- `app/controller_preflight.py`: fixed read-only Git/filesystem snapshot, no shell, no issue execution; missing origin is represented empty.
- `app/worktree_manager.py`: internally generated branch/path plan and allowlisted `git worktree add -b` creation API; no push/merge/release/delete.
- `tests/test_controller_core.py`: issue dedup, inert issue text, slug/path, read-only preflight.

Not implemented yet:
- GitHub Issues GET-only polling.
- Claude/Codex staged intake adapters.
- DPAPI controller secret reference.
- Vietnamese Controller UI.
- Worktree cleanup approval flow.
- Live GitHub integration and automatic behavior.

Safety boundary: first release is `MVP_DRY_RUN_STAGED_INTAKE`; issue text is data, never commands. No auto-merge, auto-release, push, hooks, permission/config mutation or arbitrary subprocess.

Evidence: controller/core + selected CP07 regression 58 passed; compileall PASS.
