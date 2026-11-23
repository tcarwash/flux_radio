# Flux TX-16C — independently gated simultaneous audio-tone + CTCSS FM

**Design frozen before real TX-16C RF.**
**Local date:** 2026-11-22 PST / 2026-11-23 UTC.
**Git branch:** `research/tx16-subaudio-modulation`.

## Hypothesis

Do the BK4829/FD6818B's two physically verified independent
FM modulation sources also **sum on the same transmitted RF carrier
at the same instant**?

TX-15U proved the higher-frequency audio generator
`REG_70/71` can steer received RF carrier phase.
TX-16A proved a separate `REG_51/07`
CTCSS generator retunes immediately under uninterrupted TX,
producing approximately 560-Hz recovered subaudio FM
deviation. This new test adds both in a single, bounded
RF emission. Their simultaneous operation and any
limiting/attenuation/crosstalk are yet to be determined.

**This does not transmit arbitrary I/Q.** It tests two
physically separate *FM deviation sources* and whether
both can be controlled independently while keyed.

## Exact frozen register program

One `tx_on(1800)`, one constant RF PA enable,
eight **185-ms** source windows, 60-ms preparation,
and PA off/TXOFF/REG restore on every exit.
The test carrier is 433.500 MHz on the known conducted dummy load.

HIGH audio frequency is nominal **1,100 Hz**, from
`REG_71=11356` with `REG_70=0x9800`
(tone enable + 7-bit 24 gain).
LOW subaudio is nominal **100 Hz**, from
`REG_07=2064` primary CTC1 bank with
`REG_51=0x9032`
(CTCSS enable/gain 50).
Neither TX PLL `0x38/39`, TX state `0x30`,
MICIN nor FSK FIFO is written.

| Window | High REG_70/71 | Low REG_51/07 | Expected FM discriminator spectrum |
|---|---|---|---|
| 0 | off | off | no 100 or 1100 Hz components |
| 1 | on | off | 1100 Hz only |
| 2 | on | on | **1100 Hz + 100 Hz simultaneously** |
| 3 | off | on | 100 Hz only |
| 4 | on | on | **both simultaneously** |
| 5 | on | off | 1100 Hz only |
| 6 | off | off | no components |
| 7 | off | off | no components, TX shutdown guard |

`REG_07` receives `0x21cd` tail-bank prep before
the primary 100-Hz bank. The changing source-enable
configuration, 8 region boundaries and the final
shutdown guard are fixed in
`c/k6/mod/tx16c_combined_fm_probe.c`.

## Frozen independent RF-IQ measurement

Offline code `tools/k6_tx16c_combined_rf_analyze.py`
reads 5-s raw RTL-SDR interleaved U8 IQ at 1.024 MHz,
frequency-corrects by the previously measured
+280.5-kHz tuner/LO difference, decimates to 64k
complex samples/s and computes FM-discriminator
instantaneous frequency. The PA rising edge is
measured from *actual received RF power*; no commanded
start is accepted without matching RF.

Within each 185-ms window, discard the first/last
25 ms to avoid transition settling, then measure
separately by complex tone projection:

- A LOW peak in the fixed **80–120 Hz** grid,
  0.5-Hz resolution.
- A HIGH peak in the fixed **1070–1130 Hz**
  grid, 0.5-Hz resolution.
- Negative controls in each region where
  that source is intended to be disabled.

**Predeclared positive qualification:**
- RF carrier physically present for at least 1.35 s.
- High peak within ±8 Hz in each window 1,2,4,5;
  low peak within ±8 Hz in 2,3,4.
- Standalone high and low component strengths
  each at least 5× their own disabled reference
  (same recording, no separate run).
- BOTH windows 2 and 4 recover each component
  within **0.45–1.60×** its standalone amplitude.
  This allows modest TX analog/compression effects
  but rejects one source completely clobbering
  the other.
- Solo/off windows' unwanted spectral component
  remains below **25%** of the matching source's
  standalone FM-deviation amplitude.

Anything else is **inconclusive**, rather than
claiming full superposition. A single receiver-conditioned
FM discriminator cannot prove transmitter output
power, harmonic/spectral-mask compliance, bounded
complex RF-IQ EVM, or high-baud data modulation.
Separate TX-20 APC amplitude tests remain required
before any polar-AM/FM modulation claim.

## Hardware and recovery

The source is INERT by default and requires
`TX16C_BENCH_ENABLE=1`. RF PA enable also requires
`TX16C_RF_ENABLE=1`, `TX16C_FIXTURE_ACK=1`,
and `TX16C_WATCHDOG_ACK=1`.
Both PA-off and PA-on test modules run under the
1800-ms lease and may leak unamplified RF while
TXON; use the dummy load always.

The one-shot host bench `tools/k6_tx16c_rf_bench.py`
builds ONLY an exact compiled SHA256 image,
checks firmware `95d6b260d4122287`, module API 3+,
B-chip 0x4829, unchanged trusted original signed
slot-30 executable, idle radio/VFOs 144.390 MHz,
RSSI and SDR occupancy, and owns the serial lock.
It saves a complete original slot image,
runs one explicit TX and 5-s IQ capture,
then reads/verifies exact trusted slot restoration
and returns both VFOs to 144.390 MHz.
There is no automatic RF retry.

RF-armed wrapper outside Git:

`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16c-combined-enabled.c`

Exact compiled source module SHA256:
`2a1630c79e83c4b21305a2bce0b25bb79720729470b71477adb360a36130ecc3`.

## Planned independently captured artifact names

- `tx16c-combined-run01.npy/.json`
- `slot30-before-tx16c-combined-run01.k6m`
- `tx16c-combined-run01-analysis-v1.json`

Archive under
`~/flux-bench/tx-injection-20261122/tone-oscillator/`,
with source hash, raw IQ SHA, exact 8-step firmware
report, measured frequency components and restored
original code/VFO receipt.

## Offline acceptance

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
  tests/test_k6_tx16c_combined_fm.py
```

The Cortex-M0 tests verify both actual chip source
register sequences, 8-step scheduler, no rekey,
PA and register restore and compilation gates.
Synthetic SDR positive and deliberately failed
joint-source controls verify the independent
two-tone analysis before any real RF.
