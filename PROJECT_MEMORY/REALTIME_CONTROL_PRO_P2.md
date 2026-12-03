# HUNGPV REALTIME CONTROL PRO — P2 (DEVELOPMENT CANDIDATE)

User direction: GPT + GitHub + local Tool, no Claude/Codex needed for software development. Do not remove production providers based on this development preference. Every accepted task must record progress, outcomes and exceptions, including offline queued reports. Telegram Delivery is a separate AI MOVIE FACTORY backlog item (issue #4).

## Implemented candidate
- Fixed private repository identity, owner account and separate GitHub Issues #5 intake / #3 reports.
- Exact targeted JSON commands: schema=1, id=32 lowercase hex UUID, target=local agent ID, kind in STATUS/CHECK_PYTHON/CHECK_FFMPEG/GIT_STATUS, expires_at=UTC ISO timestamp (max 24 hours).
- No arbitrary PowerShell, shell, file modification, source push, remote deployment or command from comments. Only known local read-only diagnostics.
- GitHub CLI uses the locally authenticated owner, no token in code or reports. Must configure Windows GitHub CLI and Git first.
- Local SQLite WAL journal outside the repo, durable task claims, duplicate protection, UNKNOWN on interruption without replay, event outbox and reconciliation of uncertain POST receipts via event marker.
- Local watch command displays event data. Remote reporting uses GitHub comments; no direct insertion into ordinary ChatGPT chats.
- Default polling 30 s (15–300 configurable); 5 min heartbeat; failed connections back off. A machine without Internet cannot immediately upload reports; reports remain queued.
- P2 can run independently of production. Never install into an active production update. Explicitly start from isolated reviewed checkout, and use local --root if pointing at another source tree. Do not share Agent ID beyond authorized private project.

## Windows acceptance plan
1. Review source and run Python 3.12 x64: py -3.12 -m unittest discover -s tests -p test_sync_agent.py
2. Verify GitHub CLI authentication to the correct private repo as owner; do not paste tokens into chat. Start agent in isolated checkout: START_SYNC_AGENT_WINDOWS.bat (optional --root approved local source path).
3. WATCH_SYNC_AGENT_WINDOWS.bat displays local event journal. Agent prints local random Agent ID; issue #3 should receive AGENT_STARTED, CONNECTED and HEARTBEAT.
4. Use a fresh UUID and exact UTC expiry for a STATUS request in issue #5; verify RECEIVED/RUNNING/PASS and receipts in #3. Repeat same ID, unauthorized target, expired task; verify no execution. Disconnect/reconnect and restart to verify durable recovery.
5. Stop with Ctrl+C; verify AGENT_STOPPED or queued receipt. Never infer product acceptance from these tests.

## Limitations and next gates
- Offline test source added, not executed in this session. No Windows/live GitHub/ChatGPT Work acceptance or installer yet.
- Current report transport is at-least-once; event ID reconciliation reduces duplicate receipts but does not guarantee exactly once during uncertain visibility. Local watch currently prints events as they are appended; delivery status updates of old rows are not streamed.
- Bounded GitHub issue pagination; production needs durable cursor, batching/archival and adaptive rate-limit handling. Do not poll unbounded history indefinitely.
- Need self-contained bootstrap, local pairing/auth and lifecycle, safe source sync, tested release staging/activation, production shutdown handshake, backup/rollback/restart, Vietnamese monitor GUI, and optional verified Work event integration. No promise that a GitHub issue comment triggers Work or inserts into the current chat.
- P1/CP07 gates remain pending. No changes to main or live runtime.
