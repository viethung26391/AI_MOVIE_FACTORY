# C3C3F — isolated Studio key source
- C3C3E HOTFIX01: Windows 99 PASS. User reports repeated Muse key entry.
- Root: isolated HUNGPV_MOVIE_HOME points to test data, and HUNGPV_DISABLE_AUTO_GATEWAYS blocks key loading. Explicit HUNGPV_MUSE_KEY_SOURCE_HOME reads existing managed local .env while leaving gateway startup disabled. No credential in environment, no writes, no service startup, no change to normal managed flow or default isolated smoke behavior.
- Four offline regressions; GUI startup and live key load pending Windows. Old refusal retained; no screenplay resubmission.
