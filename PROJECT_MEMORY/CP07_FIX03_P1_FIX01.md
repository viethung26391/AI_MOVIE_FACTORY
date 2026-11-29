# FIX03 P1 FIX01 — test fixture schema alignment
Parent 2ed0cc2f2441a60d2d52dbb38db4598a79ddc09d. Owner Windows 5 passed, 4 failed in 3.29s.
All four failures are KeyError: limits before quota/concurrency assertions execute. The input config providers map uses direct limit dictionaries; only groups/connections nest a limits field. Snapshot output is separately structured.
Correct the four test input accesses; preserve every assertion and production code. Expected 9 tests; Windows rerun pending.
P1 is an offline reservation core, not connected to live API or Studio. Reservation-time rolling windows, active holds across window boundaries, safe rejection handling, real quota verification and secure credentials remain later integration gates. FIX02 baseline and other branches unchanged.
