# TX16N v23 — 2964 μs request with 48-symbol preamble

The exact source, image hash, 48-symbol alternating preamble, 5 μs
preamble-only timing fit and criteria are frozen before capture. V21 at
2965 μs passed 64/64 twice; the same fine-grid 2962 μs test was mixed (one
64/64 and one 62/64). V23 changes only the requested dwell to 2964 μs.

The exact module is 1232 bytes with SHA-256
`b0159a0d6e5cb2899fa3688289ce6f3da7df7a70b697b2c6ea3db9e7a4747819`.
Require two independent captures with pilot correlation >=0.48, REG51
separation >=500 Hz, control repeat spread <=20%, preamble correlation
>=0.55, fitted period 3.05–3.40 ms, PA duration >=0.70 s, and exactly
64/64 `N0CALL73`. Firmware result 64 and original module/VFO restoration
must be verified. This is conducted binary FM, not repeater survival or
arbitrary complex IQ.
