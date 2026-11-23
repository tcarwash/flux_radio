# TX16N v22 — 2962 μs with a 48-symbol preamble, two physical captures

Source, exact image, fine-grid preamble-only receiver, and criteria were
committed as `4660977` before capture. The shared bench lock was free and
radio state verified before each run: expected firmware, RX idle, both VFOs
at 144.390 MHz. Both bounded dummy-load transmissions returned 64 and
restored the original slot 30 module and VFO state.

Exact module code SHA-256:
`21cdd3af670876c1baf80c3ad5be26d9211ebe4d15d2e08a6fee417515f05223`.

| Run | IQ SHA-256 | PA duration | Fitted period / preamble corr. | Pilot corr. | REG51 separation | Payload |
|---|---|---:|---|---:|---:|---|
| 01 | `50bd4fd9de52bab7eea9421b320ef9c6761ac58408fe37259dfdf0881fa63de3` | 1.6208 s | 3.180 ms / 0.999888 | 0.7716 | 1221.3 Hz | 62/64, 2 errors (indices 24, 52) |
| 02 | `382b7f09d7c7d7b0dd7c7c39df3e394037b10747be5f64429d34715966b66fcf` | 1.6208 s | 3.180 ms / 0.999889 | 0.7781 | 1221.9 Hz | `N0CALL73`, 64/64 |

Control repeat spread was 0.66% and 0.51%. All non-payload qualification and
hardware restoration checks passed, but only one payload was exact. The
2962 μs request remains mixed; 2965 μs has the current repeatable-pair pass.
This is conducted binary FM and does not establish repeater survival,
spectrum compliance or arbitrary complex-IQ generation.
