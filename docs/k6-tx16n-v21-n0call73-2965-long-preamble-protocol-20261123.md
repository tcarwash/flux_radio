# TX16N v21 — 2965 μs request with 48-symbol preamble

The exact source, image, fine-grid preamble-only scorer, and criteria are
frozen before capture. V20 at 2960 μs used a 48-symbol alternating preamble
and 5 μs period grid; it produced one 64/64 result and one 61/64 result.
V21 changes only the requested dwell to 2965 μs. Payload, source structure,
receiver, pilot, controls, one-symbol stop guard, watchdog and restoration
checks are unchanged.

Exact 1232-byte module code SHA-256:
`b7307d827e98f817b78d6d16c5a9a1497a5928172204e4b1ac94ebe35fd3aed9`.
The acceptance criteria remain pilot correlation >=0.48, REG51 separation
>=500 Hz, control repeat spread <=20%, preamble correlation >=0.55, fitted
period 3.05–3.40 ms, PA duration >=0.70 s and exactly 64/64 `N0CALL73` bits
in two independent captures. Firmware result 64 and module/VFO restoration
are required. This is conducted binary FM, not repeater survival or arbitrary
complex IQ.
