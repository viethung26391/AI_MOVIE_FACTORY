# HUNGPV GPT2API local API v1 (Preview)

This is an asynchronous **job API**, not a drop-in OpenAI-compatible chat completion proxy. It is for the user's own local applications, using an explicitly selected registered account. Do not expose the port to LAN/Internet or share the key. The gateway does not return OAuth credentials. Each server start rotates the local bearer key. Keep the key in client memory, never log it. The bundled `CLIENT_DEMO.py` prompts for the local key and confirmation before one test call.

1. Sign in on the desktop UI, confirm account and model.
2. Start the queue, start the API server (default `127.0.0.1:8766`), and enable API submissions in the UI.
3. Each request includes header `Authorization: Bearer <local gateway key>`; POST body uses `Content-Type: application/json`.

| Method | Path | Response |
|---|---|---|
| GET | /health | version, gateway_id (persisted in database), paused, reason, api_submissions |
| GET | /accounts | account IDs, labels, connected status, model catalog |
| GET | /v1/models | account-specific catalogs, not standard OpenAI schema |
| GET | /workflows | immutable workflow SHA-256 IDs |
| POST | /jobs | 202 with job_id |
| GET | /jobs or /queue | up to 500 newest jobs (metadata) |
| GET | /jobs/by-idem/{idem} | metadata for stable idempotency key; 404 if not found |
| GET | /jobs/{job_id} | status metadata |
| GET | /jobs/{job_id}/result | answer, sanitized transport diagnostics, base64 draft ZIP if produced |
| POST | /jobs/{job_id}/cancel | queued cancellation or active cancellation requested |

Text job body (placeholder values, get actual account/model from /accounts):

```json
{"idem":"unique_stable_client_request_id","account":"account_id","project":"PROJECT_01","model":"actual_model_slug","effort":"default","prompt":"Reply with exactly HUNGPV_GPT2API_OK"}
```

Use `effort`: `default` (omit upstream field), `low`, `medium`, `high`, `xhigh` (Extra High). These are requested parameters, not confirmation of model support; unsupported requests fail, no silent downgrade. API job does not support arbitrary upstream fields or arbitrary URLs. Optional `workflow` SHA attaches installed workflow documents to text prompt. For Movie REQUEST replace prompt with `request_b64` (base64 of original ZIP bytes) and include `workflow` SHA. `project` must equal manifest.project_id. Text-only request; image/audio/video entries rejected. The job ID is independent of movie request ID. Keep the same `idem` on transport retry: exact same data returns same job ID; changed data with same `idem` is rejected. Movie request ZIP and workflow snapshots retained locally by SHA-256. No automatic retry or account switching.

`QUEUED` waits for selected account and queue authorization; `RUNNING` is a locally claimed job; `COMPLETED` is a completed text response; `DRAFT_READY` is draft package with LIMITED structural validation only; `REVIEW_REQUIRED` is response saved but draft validation failed; `FAILED` is a classified failure; `UNKNOWN` means possible upstream request with no confirmed outcome (including process restart); `CANCELLED` is pre-send cancellation. Active cancellation cannot guarantee upstream cancellation. Inspect before submitting anything again. To retry manually, use a new idempotency key only after user decides. There is no auto-retry endpoint in this version. A 429 or explicit usage-limit event pauses the global queue; use ChatGPT Settings → Usage before manually resuming. Do not switch accounts to circumvent limits.

The gateway stores job content locally, including outputs and selected workflow. It does not sync ChatGPT projects or history. Studio HF06 includes a client for PRODUCTION_PACKAGE; it verifies the gateway database ID, request/result manifest and hashes and forwards the draft to the unchanged native import validator. The user must explicitly authorize auto-import/auto-Muse; restart requires manual reconciliation. HF05 remains manual. No automatic retry after UNKNOWN. `READY_FOR_IMPORT` inside GPT data is not a gateway certification; `DRAFT_READY` is the actual gateway status.


## HF03 managed mode (HF08)
Use service.py / RUN_MANAGED.bat or let Studio start the same local service. One Windows same-user instance per database. On 8766 the data API key is DPAPI-persisted; no OAuth tokens are written to disk. Separate authenticated /control/v1/status (GET) and /control/v1/action (POST with instance/action) are for local Studio; do not expose remotely. Browser Origin rejected. Account sign-in, enable/pause, import workflow, diagnostics, cancel and idle shutdown require the control key from encrypted descriptor. Standalone GUI is not the managed service; do not run both. No upstream API or media capability change.
