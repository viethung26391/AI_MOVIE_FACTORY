# CP07 P2B2 full regression repair
- Windows at 17fecdb: targeted groups 29, 48, 45 passed; full CP07 665 passed / 3 failed (166.83s).
- Root causes: five missing explicit native task intelligence profiles; two outdated native Studio aggregate JSON counts after P2B1 receipt additions.
- Add explicit scoped profiles and replace aggregate count with identity, hash, output artifact, refusal receipt and no-resend assertions. No production receipt removed, no provider permissions changed.
- Full Windows rerun required. Gateway remains unchanged, pilot remains disabled; no live acceptance claimed.
