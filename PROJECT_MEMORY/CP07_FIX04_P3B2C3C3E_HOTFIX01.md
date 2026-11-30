# C3C3E HOTFIX01 — optional document container
- Windows 3486879: 92 PASS, 1 FAIL (test_no_savings_keeps_original: restore raised KeyError request_documents). Printed success banner after exception was not a test result.
- Restore now requires a mapping only if document/rule aliases actually need it. Missing or non-mapping document container is preserved unchanged for project-only aliases; malformed document alias without a mapping fails closed.
- Six additional parameterized regression cases. Existing original test retained; no creative changes, owner version changes, retry or network calls. Windows retest pending; no actual film acceptance yet.
