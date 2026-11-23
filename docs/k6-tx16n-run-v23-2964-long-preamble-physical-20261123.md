# TX16N v23 — 2964 μs with a 48-symbol preamble, two physical captures

The exact module, 48-symbol alternating preamble, 5 μs preamble-only timing
fit and acceptance criteria were frozen in commit `a54b4d3` before either
capture. The radio was checked idle on the expected firmware with both VFOs
at 144.390 MHz. Each bounded run returned firmware result 64; the original
slot 30 module and radio frequency were restored and verified.

Exact module code SHA-256:
`b0159a0d6e5cb2899fa3688289ce6f3da7df7a70b697b2c6ea3db9e7a4747819`.

| Run | IQ SHA-256 | PA duration | Fitted period / preamble corr. | Pilot corr. | REG51 separation | Payload |
|---|---|---:|---|---:|---:|---|
| 01 | `f6fee7916d637ccbf3630dd9154f6fe4b3f1e9b19d82b61ef80273eca0213017` | 1.6209 s | 3.180 ms / 0.999864 | 0.7600 | 1222.3 Hz | 61/64, 3 errors (24, 41, 52) |
| 02 | `647c5d31957257373f29c0fc25768f3a2e7640c84bcfb05fc3b6bd19934e6dfb` | 1.6208 s | 3.180 ms / 0.999897 | 0.7822 | 1222.6 Hz | 62/64, 2 errors (24, 52) |

The IQ digests are verified against the saved scorers in the accompanying
test. The two 2964 μs captures
are both below the exact-message gate. They therefore do not qualify this
setting; the fastest repeatable exact 64-bit result remains the 2965 μs
request (two passes). The recurring errors at indices 24 and 52, with a
run-specific error at 41 or 24, suggest a payload-position-dependent
transition/timing weakness rather than a failed carrier, pilot, or preamble.
This is conducted binary FM and establishes neither repeater survival nor
arbitrary complex-IQ generation.

Raw captures and scorer JSON are preserved outside Git under
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/` as
`tx16n-n0call73-3164-longpre-run01/02`.
