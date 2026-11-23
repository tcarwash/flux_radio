# TX-16I — all-zero/all-one raw DCS source proves RF binary levels; timed ASCII fails

**2026-11-23 PST, one physical conducted dummy-loaded RF capture.**
**Original precommitted protocol:** [k6-tx16i-binary-message-protocol-20261123.md](k6-tx16i-binary-message-protocol-20261123.md);
the exact C, receiver, timing and thresholds were committed
in `5ef2a14` **before** the RF test.

## Frozen physical result: negative literal-message test

The K6 B-chip transmitted one uninterrupted
433.500MHz RF burst and returned
`tx16i FLUX! 40bit NRZ module complete`,
module result 40/40. Full original signed
slot30 executable and both VFOs were
readback-verified restored.

The DCS raw word **all-zero** `0x000000`
and **all-one** `0x7FFFFF` produce
strong physically different FM discriminator
frequency levels. In the four source
1/0/1/0 calibration windows,
the measured levels were:
- zero: **+631.84Hz**;
- one: **−591.50Hz**;
- separation: **1223.34Hz**.

Standard DCS023 pilot matched
with normalized correlation **0.764**
and LSB-first orientation, discriminator
sign −1. Real RF PA lasted **1.50322s**.

But the frozen decoder sampled 40
intended `FLUX!` payload bits at
20ms nominal software-clock intervals
and recovered only **26/40 correct**,
14 bit errors. Its decoded byte hex was
`464c6aac10` (printable `FLj..`),
**not** `FLUX!` (`464c555821`).
Original verdict remains
`RF_symbol_levels_verified_but_payload_unqualified`,
NOT a transmitted-message success.

### Exploratory *post-hoc* timing finding

An independent offline waveform diagnostic
(not used by the original source/scorer)
located actual RF FM level transitions
for 23 message bit flips. The error
against a nominal 20ms-per-bit source
schedule increased nearly linearly.
Fit:
- added wall-clock time: **0.60483ms per
  payload bit**;
- observed effective source bit period:
  **20.60483ms**, rather than 20ms;
- residual actual RF transition edge
  RMS: **0.081ms**;
- ~24ms accumulated timing error near
  the end of 40 bits.

The first 18 nominal-sampled bits matched,
then accumulating decoder phase slip
caused many subsequent errors. The
extra ~605µs per symbol is consistent
with repeated RFIC low/high REG08 SPI
writes and scalar REG51 readback adding
time **outside** `delay_us(20000)`.
This has not yet been decomposed into
individual register-write timings.

A post-hoc timing search on this same
capture can recover 40/40 bits by
changing the sampling clock, but this
is **not independent proof** and must
not overwrite the original negative score.

**Next prospective TX16J:** new literal
message `RADIO`, new C module with
`delay_us(19400)` per payload bit
(compensating ~605µs measured overhead),
while the *receiver keeps the original
nominal 20ms timing and same four
control-only calibration windows*.
New source and physical scoring will
be committed and repeated without
tuning on the new capture.

## Integrity

Original TX16I 1002-byte RF module SHA256:
`b86d14f61619f28293b126f4e076d5a6fa8769f531104192eb24fe593477035f`.

Raw IQ:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/tx16i-flux40-run01.npy`

SHA256:
`c2feb0bc6947aab77fca7c8fac7f1b8684af58b8f74bce839b3ca45b23bf4ffd`.

Original frozen report:
`tx16i-flux40-run01-score-v1.json`.
Firmware/recovery receipt:
`tx16i-flux40-run01.json`;
trusted signed slot backup:
`slot30-before-tx16i-flux40-run01.k6m`.
Both module and VFO restore flags were
verified true, TX off.

This confirms **new independent controllable
low-rate binary FM level generation**, but
not a calibrated error-free user bitstream
until the separate TX16J test passes.
