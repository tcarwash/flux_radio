# Flux TX16G — predeclared rapid raw23 word-update RF experiment

**Date:** November 23, 2026 PST. **Frozen BEFORE physical RF**.
The prior TX16F experiment ([raw23 physical evidence](k6-tx16f-raw23-physical-20261122.md))
demonstrated arbitrary non-Golay source word emission, twice. But
each word stayed programmed 350ms; approximately two complete
23-bit serial frames at 134.4bps. This experiment tests whether
REG08 can change words *faster than one complete 23-bit frame*
and produce recognizable RF payload pieces while still keyed.

## Exact source / dwell schedule

One 1800ms TX lease, one constant PA-on 433.500-MHz
conducted dummy-load test, RX idle preflight / trusted
module backup / SDR monitoring / complete restore.
Internal DCS clock REG07=0x0AD7 (134.4bits/s);
REG51=0x8032; REG08 low/high pairs for standard
023 pilot `0x763813`, RAW A `0x2EAA77` and
RAW B `0x0F4A48`. No polarity switches in
this test. Source and read-only receiver use the exact
previously RF-verified bit order and raw word values,
but the new trial still learns its sign and bit order
from the FIRST PILOT ONLY.

| Region | Raw source word | Dwell | Nominal transmitted bits |
|---|---|---:|---:|
| OFF preflight | disabled | 40 ms | 0 |
| Pilot 0 | standard 023 | 240 ms | 32.3 |
| Full1 | RAW A | 220 ms | 29.6 |
| Full2 | RAW B | 220 ms | 29.6 |
| Partial 3 | RAW A | 105 ms | 14.1 |
| Partial 4 | RAW B | 105 ms | 14.1 |
| Partial 5 | RAW A | 105 ms | 14.1 |
| Partial 6 | RAW B | 105 ms | 14.1 |
| Rapid 7 | RAW A | 48 ms | 6.45 |
| Rapid 8 | RAW B | 48 ms | 6.45 |
| Rapid 9 | RAW A | 48 ms | 6.45 |
| Rapid 10 | RAW B | 48 ms | 6.45 |
| OFF tail | disabled | 60 ms | 0 |

Total PA-on after preparation 1392ms, with 60ms
preparation, under an 1800ms independent firmware
watchdog lease. Eleven exact high/low REG08
writes tested by Cortex-M0 emulator. No
main firmware flash, raw SPI table, MICIN,
native 2FSK FIFO or RX synth PLL writes.
The source remains **inert by default**;
PA-on requires bench, operator-confirmed dummy-load
and watchdog compile-time acknowledgements.

## Frozen scoring

Read-only `tools/k6_tx16g_dynamic_raw23_analyze.py`:
recorded 1.024MS/s raw RF IQ; detect actual PA rise,
FM demodulator to 64ks/s; fixed 134.4bps,
18–360Hz DCS audio bandpass/2ks/s decimation.
The first standard pilot alone chooses
serial bit order and signed discriminator.
A nuisance 0..23 bit-frame phase search is
allowed per word because updating REG08 may
restart the internal serializer. No heldout
source sign, bit order, baud or waveform
reference frequency is fitted.

**Precommitted positive**:
- measurable carrier >=1.36s,
  source FM-band on/off RMS >=3x;
- pilot standard DCS023 correlation >=0.48;
- both 220ms full-word regions independently
  decode correct A/B raw word,
  correlation >=0.40 and margin >=0.08
  against all competing words;
- at least **3 of 4** separate 105ms source
  words independently decode correct A/B
  raw bits with correlation >=0.32 and
  winner margin >=0.05 against others.

**Fast 48ms windows are exploratory**, NEVER
part of the acceptance criterion. Only
about 6.45 bits of the 23-bit code can
transmit per such window: optimizing its
unknown cyclic phase can yield coincidental
correlations, and even correct labels alone
do not establish usable stream fidelity.

Verdict `live_raw23_updates_at_105ms_qualified`
requires ALL pass gates above. Otherwise
`raw23_rf_present_but_105ms_unverified`
or `no_qualified_raw23_rf`.
No inference of continuous arbitrary bits,
word-boundary latching, phase, emissions
or direct RF-IQ DAC is automatic.

Source: `c/k6/mod/tx16g_dynamic_raw23.c`.
Tests: `tests/test_k6_tx16g_dynamic_raw23.py`.
The test suite freezes source word sequence,
dwell timings, PA and TX restoration, exact
REG08 word halves, compile safety gates,
synthetic 105ms-positive case, repeated-pilot
and offline read-only negatives.

## Hardware integrity

Compiled PA-on module: **912 bytes**.
SHA256
`f136f6391ea7decd31fb485453bbffb6ce04a6e7d7b3eb217f82a54132c58497`.

External wrapper (outside Git):
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16g-dynamic-enabled.c`.

One-shot hash-pinned host harness:
`tools/k6_tx16g_rf_bench.py`. Same verified build
`95d6b260d4122287`, B-chip ID 0x4829,
original trusted signed slot30 executable
SHA256 `6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`,
idle RX on both 144.390-MHz VFOs,
exclusive `/dev/ttyUSB0` lock, RSSI/SDR preflights,
no RF retry and full original module/VFO
readback restoration.

Planned immutable hardware archive:
`tx16g-dynamic-run01.npy/.json`,
`slot30-before-tx16g-dynamic-run01.k6m`,
`tx16g-dynamic-run01-score-v1.json`.
A second run if made is independent,
not a retry inside the harness.
