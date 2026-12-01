# AI MOVIE FACTORY — Gemini development handoff

Read AGENTS.md, CLAUDE.md, PROJECT_MEMORY/CURRENT_BASELINE.md and PROJECT_MEMORY/MASTER_REQUIREMENTS.md before starting. These are the common rules, not a second architecture. Use the exact reviewed Git commit and the current worktree, not a stale ZIP.

The operator may assign Gemini a development task for code, review, debugging, architecture or tests. Keep development separate from film production: Gemini production remains TEXT ONLY, within the configured production mode; do not change provider settings merely because Gemini assists with development.

Work on a task branch when multiple AIs are active. Preserve DB/media/receipts/locked content and current gateway processes. No blind retries after UNKNOWN or REFUSED, no source edits concurrent with an update, no secret or media commits. Report exact base/head, changed files, test commands/results, remaining limitations, and a concise handoff in PROJECT_MEMORY. Do not claim Windows or live acceptance without evidence.
