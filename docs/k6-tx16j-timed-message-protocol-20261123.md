# Flux TX16J — prospective timing-compensated 40-bit binary-FM ASCII transmission

**Frozen before actual TX16J RF:** November 23, 2026 PST.
**Status:** exact new source and receiver pass emulator/synthetic tests.
All reports for TX16I's first failed payload attempt remain unchanged.

## Motivation and prior physical negative

The first TX16I source wrote two extreme raw 23-bit
DCS words to REG08:
`0x000000` (all-zero FM) and
`0x7FFFFF` (all-one FM).
It sent ASCII `FLUX!` as 40 successive 20ms nominal
word updates into the user-confirmed 433.500MHz dummy load.

Hardware accepted every raw source write.
The receiver measured excellent physically separate
1/0 source-FM levels: **zero +631.84Hz; one −591.50Hz**,
a **1,223.34Hz** difference. Its literal-message
decoder nevertheless had **14/40 bit errors** under
the *frozen nominal 20ms sampling clock*.
TX16I therefore **did not pass** its predeclared
exact-message test, despite proving real RF binary
frequency levels. Source, negative report and
raw IQ must all be preserved without relabeling.

A new post-hoc, **exploratory diagnosis** examined
the saved waveform's 23 emitted bit transitions.
After excluding the post-TX noisy SDR output,
the transitions align to the programmed bit flips
with a best-fit increment of **+0.60483ms per source
symbol** over the nominal 20ms software delay.
The residual timing RMS was **0.081ms**.
Observed effective bit dwell:
**20.6048ms**, not 20.0000ms. This is consistent
with SPI/FD register writes and REG51 readback
cost being added to every `delay_us(20000)`.
The first 18 nominal bit windows were correct,
and the later bit-window slip accounts for the
alternating errors.

This diagnosis was selected *after* TX16I's
message and cannot upgrade its original
negative result. TX16J therefore uses a
**new message** and **new compiled module**
and is scored prospectively with the original
nominal 20ms receiver windows.

## Exact new source and independent receiver

New arbitrary chosen ASCII message:
**`RADIO`**. Raw payload bytes:
`52 41 44 49 4F`, 40bits MSB-first:
`0101001001000001010001000100100101001111`.

`c/k6/mod/tx16j_timed_message.c`
is based on the same guarded TX16I binary
FM source, with only the 40 payload bits,
success message and dwell changed. Each
selected bit still uses raw REG08 low/high
halves:

- 0: `0x0000`, `0x8000` — 23 zeros;
- 1: `0x0FFF`, `0x87FF` — 23 ones.

**Change:** payload delay is now **19,400μs**,
intended to compensate the independently
measured ~605μs module API/write/readback
overhead, yielding **~20ms effective source
bit interval**. No actual TX16J waveform was
consulted to choose this value.

All other RF schedule constraints remain:
40ms disabled-source preamble;
200ms standard 023 pilot; four 95ms
1/0/1/0 training controls; forty chosen bits;
60ms disabled-source tail; one continuously
enabled PA; 1,800ms firmware TX watchdog;
433.500MHz dummy-loaded fixture only.
The default C module is inert. It requires
the same explicit bench/dummy-load/watchdog
compile-time acknowledgments, B-chip0x4829,
idle RX/PTT guard, RSSI check, source scalar
register restore, and original signed module/VFO
host restoration. No PLL/APC/MCU firmware,
MICIN, SPI erase or native FSK FIFO writes.

Crucially the new receiver
`tools/k6_tx16j_timed_message_analyze.py`
retains **the same uncorrected 20ms source
windows as TX16I**. It calibrates the 0/1
FM frequency levels from only the four
non-payload training controls. It does
not change its decoding threshold, sign,
relative timing, clock rate or fitted
symbol phase based on payload. The
actual `RADIO` message bits are held out
from training.

### Frozen positive verdict

One exact ASCII message, **40/40 bits**,
five bytes exactly `RADIO`, plus:
- detected real RF PA-on >=1.46s;
- standard pilot DCS023 normalized
  correlation >=0.48;
- control FM 0-vs-1 level separation
  >=130Hz;
- repeated same-level control spread
  <=30% of calibration separation;
- exact zero-error 40-bit heldout
  message at fixed *nominal* 20ms
  receiver sampling windows.

The receiver does not use the TX16I
posthoc 20.605ms rate; the **source itself**
must produce 20ms-equivalent timing.

A bit-error result stays negative/incomplete.
One successful 40-bit `RADIO` on a fresh
RF capture would demonstrate actual
chosen user-data bits over the REG08
all-zero/all-one RF FM source; it would
NOT prove unrestricted complex RF I/Q,
error-free channel reliability at large
sample sizes, spectral compliance,
clock robustness or a general-purpose
variable-rate bitstream service.

## Precommitted provenance

RF active module **1002 bytes**.
Compiled exact SHA256:
`8235c4a080ba32b8dd066d45dbb8836283b318165c1b29f180d657faf9db0687`.

Outside-Git exact wrapper:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16j-radio40-enabled.c`.

Hash-pinned one-shot guarded host:
`tools/k6_tx16j_rf_bench.py`;
Cortex-M0 source and positive/negative
synthetic FM decode regression suite:
`tests/test_k6_tx16j_timed_message.py`.

Expected immutable physical captures:
`tx16j-radio40-run01.npy/.json`,
`tx16j-radio40-run01-score-v1.json`,
`slot30-before-tx16j-radio40-run01.k6m`
under the existing external bench archive.
Original trusted slot30 executable SHA:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.

This protocol and all thresholds must be
committed before transmitting. Any new
timing correction discovered only on the
fresh TX16J recording requires another
*separate* prospective experiment.
