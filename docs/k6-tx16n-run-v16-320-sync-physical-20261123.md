# TX16N v16 320-bit/s near-payload marker — two physical captures

Protocol, source, receiver, and criteria were committed as `effd1ab` before
either fixture capture. Both runs used the exact 1252-byte module image
`3ca5c3174f28565ca4f894b85bea8dfe02c4dd66a30a9b64af701a08a2826033`, returned
64 from firmware, and restored the original slot 30 module and both VFOs to
144.390 MHz. No capture was repeated.

| Run | IQ SHA-256 | Pilot correlation | REG51 separation | fitted marker period / correlation | Payload result |
|---|---|---:|---:|---|---|
| 01 | `ec5122cf255182484bf849bebc8e71604c3d23dcafc25e60dcff7b0c6c955f9e` | 0.7829 | 1221.5 Hz | 3.100 ms / 0.8373 | 47/64, 17 errors; `N0......` |
| 02 | `c549678c48b08d7b130907718734ea4bad9206c45980e78cd364a7dca325aef8` | 0.7659 | 1223.0 Hz | 3.150 ms / 0.8423 | 58/64, 6 errors; `N0....?3` |

The control repeat spread was 0.61% and 0.51%; PA durations were 1.5898 s
and 1.5906 s. Thus carrier, pilot, and control-level gates passed, but the
marker fit was weak and neither payload met the frozen exact 64/64 criterion.
The 320-bit/s setting remains unqualified. Run 01's marker-only grid selected
a plausible but ambiguous phase; run 02 repeated five v15 error locations
plus one additional error. Any revised timing model must be frozen before
another capture pair. The v16 result is still conducted binary FM, not
repeater survival or arbitrary complex RF-IQ evidence.
