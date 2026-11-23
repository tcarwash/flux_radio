# TX16N v20 — 2960 μs request with longer preamble clock fit

The v19 2960 us source recovered 60/64 and 59/64 bits, while the 2970 us v17
source passed twice. Both fit to the same 3.200 ms period because the frozen
receiver searched a 50 us grid and used 24 preamble symbols. V20 keeps the
same 2960 us delay, 64-bit payload, one-symbol stop guard, pilot, controls,
and RF guards. It doubles the known alternating preamble to 48 symbols and
uses a fixed 5 us period grid plus 50 us phase grid. The receiver fits only
the longer known preamble; it does not use payload data for timing or
threshold estimation.

The exact module is 1232 bytes with code SHA-256
`3f81667204d6c904861b6e5e79fa44f3a0c10710824be854473f4185f7cb696c`.
Expected total PA interval remains below 1.8 s. Require two independent
captures, firmware result 64 and full module/VFO restoration.

Acceptance retains the established limits: pilot correlation >=0.48, REG51
separation >=500 Hz, control repeat spread <=20%, preamble correlation
>=0.55, period 3.05–3.40 ms, PA duration >=0.70 s, and exact 64/64
`N0CALL73`. This remains conducted binary-FM evidence, not a repeater,
spectrum or arbitrary-IQ result.
