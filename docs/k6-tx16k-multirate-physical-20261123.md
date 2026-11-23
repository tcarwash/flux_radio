# Flux TX-16K — 100, 142.86 and 200 bit/s binary-FM payloads physically verified

**Physical date:** November 23, 2026 PST (~06:42–06:44).
**Verdict:** **all three rate tiers independently qualified in TWO distinct RF captures**.
Precommitted source, receiver, data words and acceptance criteria were
frozen in Git commit `ebb006b` **BEFORE the first physical transmission**.
Source was already implemented and tested, and then frozen with the
hash-pinned bench harness and protocol. No payload receiver threshold or
timing parameters were modified after the actual captures.

## Result

The B-chip K6 FD6818B/BK4829 DCS REG08 serializer generated RF
frequency deviation from one of two source patterns:

- Payload bit **0:** 23 zeros `0x000000` (REG08 0x0000/0x8000)
- Payload bit **1:** 23 ones `0x7fffff` (REG08 0x0fff/0x87ff)

Each bit selected the source while REG51=0x8032 DCS was enabled
and REG07=0x0ad7 retained the 134.4-bit/s internal source clock.
The two values produce different *mean FM deviation levels*
rather than depending on actual 23-bit word-frame synchrony.

For each single keyed 1.5-second conducted RF transmission,
only the initial standard-DCS023 pilot and 1/0/1/0 non-payload
training controls were used to select the FM polarity,
bit ordering, frequency-deviation levels and decision threshold.
Then all 120 subsequent chosen payload bits were decoded using
the **original precommitted rate-specific time windows**.
No message-derived baud-rate/clock drift fit, decision threshold,
sign, or alignment was permitted.

| User-selected message | Nominal rate | Run 01 decoded | Run 02 decoded |
|---|---:|---|---|
| `HELLO` (`48454c4c4f`) | 100.000 bit/s | **HELLO 40/40** | **HELLO 40/40** |
| `RADIO` (`524144494f`) | 142.857 bit/s | **RADIO 40/40** | **RADIO 40/40** |
| `FLUX!` (`464c555821`) | 200.000 bit/s | **FLUX! 40/40** | **FLUX! 40/40** |
| TOTAL | three rate tiers | **120/120** | **120/120** |

Both runs returned **`highest_qualified_user_payload_rate_200.0_bps`**.
That is **240/240 transmitted bits decoded correctly** over
two independent conducted RF samples, not a BER guarantee.

| RF metric | Run 01 | Run 02 |
|---|---:|---:|
| PA-on RF capture duration | 1.497406s | 1.496984s |
| Pilot normalized correlation | 0.735599 | 0.729641 |
| FM mean level for 0 | +633.092 Hz | +637.875 Hz |
| FM mean level for 1 | −591.240 Hz | −586.063 Hz |
| 0–1 FM separation | 1224.332 Hz | 1223.938 Hz |
| Firmware module completion | 120/120 | 120/120 |
| Signed original module restored | Verified | Verified |
| Both RX VFOs restored | Verified | Verified |

The positive qualification was fully fixed before the first RF:
physical PA duration >=1.45s, DCS pilot correlation >=0.45,
independent controls' FM-level separation >=130 Hz,
control repeat variation <=30%, and **zero bit errors
in each particular 40-bit heldout payload**.

## Source timing

Source `c/k6/mod/tx16k_multirate_binary.c` used delays
**9400μs, 6400μs, 4400μs** per payload bit to target
effective wall-clock periods of **10ms, 7ms, 5ms**
after the ~605μs per source-bit register overhead
measured separately from the **failed** TX16I
bitclock experiment. TX16I's original failed
14/40-bit result remains separately documented.
These delays were not refitted to TX16K RF.
Cortex-M0 tests verify the exact 120-bit and
independent control source register sequence.

## Artifacts and provenance

K6 firmware `95d6b260d4122287`;
B-chip ID `0x4829`, 433.500-MHz operator-confirmed dummy load,
air-coupled RTL-SDR sampling 1,024,000 raw complex samples/s.

Exact compiled RF-enabled source module **1065 bytes**,
SHA256:
`754af82ad2fee5858c4163cb22c001ebb73010d47664061d809c51fe64aff2fd`.

Safe one-shot host:
`tools/k6_tx16k_rf_bench.py`;
read-only scorer:
`tools/k6_tx16k_multirate_binary_analyze.py`;
regression tests:
`tests/test_k6_tx16k_multirate_binary.py`;
original frozen protocol:
[k6-tx16k-multirate-binary-protocol-20261123.md](k6-tx16k-multirate-binary-protocol-20261123.md).

Raw archives remain **outside Git**, untouched:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Raw complex IQ | Independently verified SHA256 |
|---|---|
| `tx16k-multirate-run01.npy` | `7c9ceaffc8f85d66ae2008bfb93d49a17acb3042b8048a2dbfa9e3e78c1f7b57` |
| `tx16k-multirate-run02.npy` | `65728ebded2669324e98c31457044e38006a4e9e8d4151bbf8c93a6a31fa776b` |

Each has original signed
`slot30-before-tx16k-multirate-runNN.k6m`,
full hardware result receipt
`tx16k-multirate-runNN.json`,
and frozen
`tx16k-multirate-runNN-score-v1.json`
with pilot, control levels, **all 120 per-bit decisions**
and raw IQ SHA256.

Original trusted slot-30 module executable SHA256
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`
was restored and verified each time. Both radio VFOs
were restored to original 144.390MHz RX, TX off.
No MCU flash, raw SPI erase, MICIN, PLL frequency or
native FSK FIFO changes were used.

## What this proves — and the next research vector

**Proved:** K6 B-chip digital FM data can represent
independently chosen and physically decoded user payloads
at all three tested nominal symbol rates, including **200bits/s**
for 40bit blocks, within one continuously keyed radio.

**Not proved:** statistically qualified long-run
uncoded bit error rate, packet framing/sync, arbitrary
receiver timing tolerance, operation at weak SNR,
on-air emissions compliance, full-band modulation
spectral qualification, RF PA amplitude control
or arbitrary complex RF I/Q samples.

**Next TX16L:** independent new payloads at
250/333/500bps or longer 200bps PRBS
to establish the real speed/reliability limit
and recover empirical TX-source bit edge and
radio-filter transition times. At 500bps
the decoder's smoothing/analog DCS filtering
may dominate; a failed criterion is expected
to be valuable evidence rather than grounds
to change the frozen receiver after capture.
