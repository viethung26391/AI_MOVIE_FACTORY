# R4 Changelog — 24/11/2026

## Implemented

- Tab 01: combo visual style, language, subtitles; a keyword-based suggested style selector.
- Project deletion with a two-confirmation guard (exact project ID), active-job refusal, before-delete SQLite backup, project-scoped records removal, **no physical media deletion**.
- Automatic pre-R4 SQLite backup on the first R4 launch with an existing data directory.
- New global Muse login slots (max 20) that preserve old projects and each other, plus pre-login bulk HTTP proxy CSV import.
- Playwright persistent Google Chrome profile per slot; HTTP proxy with username/password; mandatory egress check before opening Chrome; exclusive per-profile lock.
- Proxy credentials in Windows Credential Manager via `keyring`, no plaintext password in SQLite.
- Optional user-consented automatic Muse session detection and import into local Muse2API. The chosen fork's admin account import takes the proxy in the same POST, and PATCH/GET checks the proxy. Existing account IDs are refreshed through `/admin/accounts/{id}/cookies`.
- Original Muse2API Installer/Manager, Gemini, ZIP bridge, Gate A/B/C, QC, FFmpeg retained.

## Not verified

- PySide6 UI on Windows; live Muse login/cookie import and job creation through a real HTTP authenticated proxy; 10–20 accounts simultaneously.
- Chromium/Chrome security/cookie behavior across Muse updates.
- Reliable browser-to-gateway login under all upstream account validation and protection flows.

## Security notes

- Third-party Muse2API fork persists session cookies and proxy authentication in local account store; secure filesystem recommended.
- Never upload local profile folders, `.env` or gateway data to ChatGPT.
- R4 does not silently update upstream fork or overwrite existing Muse2API installation.
