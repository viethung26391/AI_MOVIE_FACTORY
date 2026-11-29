# AI MOVIE FACTORY — Shared Project Instructions

The source of truth is the current working tree in this directory, not an older ZIP. Read `PROJECT_MEMORY/CURRENT_BASELINE.md` and `PROJECT_MEMORY/MASTER_REQUIREMENTS.md` before changing code.

## Safety
- Preserve runtime DB/media/auth/gateway state; never overwrite with an old baseline.
- Do not commit API keys, cookies, passwords, proxy credentials, `.env`, `.venv`, DBs, production media or local backups.
- MUSE ONLY means zero GPT/Claude/Gemini production calls. Gemini is TEXT ONLY.
- AI decides creative/artistic content; Tool validates technical constraints, routes tasks and executes.
- REFUSED and UNKNOWN are distinct; never blind retry or rotate provider/account to bypass policy.
- Local tests are not Windows/Muse Live/product acceptance.

## Development
- Python 3.12 x64 and FFmpeg 9.0.2 are the target Windows baseline.
- Reuse existing engines and receipts; do not create duplicate production/QC/EDL engines.
- Every AI exchange must be persisted through redacted receipts/ledger without secrets or media bytes.
- Update Project Memory after meaningful changes. Keep CP07 before CP08/CP09/CP10.
- Before a release: focused tests, regression, compile, security scan, backup/rollback, manifest and SHA-256.

See `AGENTS.md` and `PROJECT_MEMORY/` for the shared handoff.
