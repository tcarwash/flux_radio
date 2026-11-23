# Flux TX-16B — precommitted fixed-frequency dynamic CTCSS gain ladder

**Status:** coded, emulator/synthetic tested; RF study not yet executed at protocol freeze.
**Branch:** `research/tx16-subaudio-modulation`.
**Date:** 2026-11-22 PST / 2026-11-23 UTC.
**Target:** physically measure whether **REG_51[6:0]** continuously adjusts CTCSS
frequency-modulation deviation on the B-chip, under one TXON, constant PA
and constant REG_07=2064 (100 Hz). Not a test of PA amplitude modulation.

The previously verified TX-16A/C sources demonstrated CTCSS live frequency
change and simultaneous audio+subaudio. The next unknown is an *independent
gain actuator* and its settling, monotonicity and repeatability.

## Fixed physical program

One 1,800-ms firmware TX watchdog lease, 60-ms setup, eight 185-ms
source windows. The module stays on the operator-confirmed 433.500-MHz
dummy-load test bench and no FSK FIFO, MICIN, REG_30, REG_38/39,
REG_40, audio REG_70/71 or calibration records are written.

| Step | REG_51 command | CTCSS gain | REG_07 | Hypothesis |
|---|---|---:|---:|---|
| 0 | 0 | disabled | 2064 | 100-Hz energy absent |
| 1 | 0x9008 | 8 | 2064 | faint 100-Hz FM deviation |
| 2 | 0x9010 | 16 | 2064 | stronger |
| 3 | 0x9020 | 32 | 2064 | stronger |
| 4 | 0x9032 | 50 | 2064 | near prior 560-Hz deviation |
| 5 | 0x9040 | 64 | 2064 | higher, possibly nonlinear |
| 6 | 0x9020 | 32 | 2064 | return to prior gain32 amplitude |
| 7 | 0 | disabled | 2064 | shut down source prior to TX OFF |

Unknown gain transfer is an experimental question. Gains are 7-bit
B-driver fields and peak 64 is below the available maximum 127,
so this test is bounded. The analog RF transfer may saturate
or have hysteresis and must not be presumed linear.

## Frozen positive/negative conditions

Read-only `tools/k6_tx16b_gain_rf_analyze.py` uses raw
1,024,000/s RTL-SDR IQ, known correction +280.5k, 64k
FM-discriminator sample rate and RF-magnitude-acquired PA edge.
The first and last 25 ms of each 185-ms window are discarded,
then the 100-Hz FM tone is measured on a fixed 89–111-Hz
frequency grid, steps 0.5 Hz.

**Positive:** physical RF lasts ≥1.35 s, all six enabled windows
have the 100-Hz tone within ±4 Hz, gain64/gain8
FM-deviation ratio ≥2.5, gain64/off ratio ≥20,
duplicate gain32 window 3 vs 6 within 15%, at least
3 successive gain increases >10%, remaining gain
ordering not falling by more than 10%.

**Negative:** no enabled source yields >1.5×
disabled tone response. Everything else = **inconclusive**.
Do not alter thresholds after actual RF capture.
The measured spectral amplitude is **FM deviation**,
not RF PA voltage/power or arbitrary RF-IQ.

## Safety and trace

- Source `c/k6/mod/tx16b_ctcss_gain.c`, inert by default.
  RF enable needs `TX16B_BENCH_ENABLE`,
  `TX16B_RF_ENABLE`, `TX16B_FIXTURE_ACK`,
  and `TX16B_WATCHDOG_ACK` at compile time.
- Test `tests/test_k6_tx16b_gain.py` includes
  Cortex-M0 exact 8-step register writes, PA
  and restored register verification, compile
  gates, unsafe chip/radio states, synthetic
  increasing-gain positive and fixed-gain negative.
- Guarded one-shot `tools/k6_tx16b_rf_bench.py`
  checks B chip, trusted fw/build, signed slot 30
  original executable, serial ownership, RF idle,
  SDR channel baseline; installs only exact
  code SHA256, stores original module envelope,
  records 5s RF IQ, restores exact signed code and
  both 144.390-MHz RX VFOs.
- Exact active binary: 705 bytes; SHA256
  `9d8600fa6e58efa1736e0c7844d14e6509e4754f5bd72aa636107af4a9708b1a`.
  Wrapper outside Git:
  `~/flux-bench/tx-injection-20261122/tone-oscillator/tx16b-gain-enabled.c`.

Unique archived files planned:
`tx16b-gain-run01.npy/.json`,
`slot30-before-tx16b-gain-run01.k6m`,
`tx16b-gain-run01-analysis-v1.json`.

No main firmware flashing, raw SPI erase or unknown register writes
are part of this experiment. They are separately authorized for
future experiments only when recovery and observable benefit justify them.
