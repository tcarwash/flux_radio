# TX16N v22 — 2962 μs request with 48-symbol preamble

The protocol, exact module image, 48-symbol timing preamble, 5 μs
preamble-only clock fit, and acceptance criteria are frozen before capture.
V21 at 2965 μs recovered 64/64 twice at 3.185 ms. This trial reduces the
requested dwell to 2962 μs. The payload, one-symbol stop guard, pilot,
controls, receiver and safety gates remain unchanged.

Exact 1232-byte module code SHA-256:
`21cdd3af670876c1baf80c3ad5be26d9211ebe4d15d2e08a6fee417515f05223`.
Require two independent captures with pilot correlation >=0.48, REG51
separation >=500 Hz, control repeat spread <=20%, preamble correlation
>=0.55, fitted period 3.05–3.40 ms, PA duration >=0.70 s, and exact 64/64
`N0CALL73`. Firmware must return 64, and the original module/VFOs must be
restored. Conducted binary FM only; no repeater or arbitrary-IQ claims.
