# A07-A08 REMEDIATION STATUS — 29/11/2026

## A07 Claude direct transport
Implemented local hardening:
- HTTPS-only base URL;
- rejects URL credentials, query and fragment;
- disables environment proxy inheritance on Session;
- no raw key/error text persisted to ledger;
- direct HTTP remains opt-in and capability-gated;
- timeout after possible send is UNKNOWN/no auto resend.

Still open before live enable: provider model/capability/structured-output/streaming/stop-reason/context/usage probes, redirect/host policy validation under real client, budget authorization and Windows/live tests.

## A08 Gemini TEXT ONLY
Implemented local hardening:
- adapter policy capability gate;
- rejects image/video/audio/media/data/inline_data/file_data/parts/attachments and binary-like inputs before transport;
- existing GeminiClient public method remains compatible;
- optional exchange ledger records redacted request/response.

Still open: complete negative audit of every production call site, capability/model/quota/rate-limit live tests and Windows/live acceptance. Existing direct UI call remains legacy until common task router migration.

Evidence after remediation: provider tests 16 passed; full selected regression 98 passed; compileall PASS.
