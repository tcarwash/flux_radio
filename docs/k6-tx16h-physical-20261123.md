# TX-16H — prospective phase-locked DCS raw-word updates at 48ms: physically verified

**Physical capture date:** 2026-11-23 04:48–04:51 PST.
**Prospective source, exact receiver and thresholds frozen in commit
`8ee54ce` BEFORE the first RF transmission**.

## Result: positive 48ms word updates with a single global bit clock

Two independent B-chip K6 433.500MHz conducted-dummy-load emissions,
both under one continuous PA-on, from the **same exact frozen**
912-byte source module SHA256
`de2344a7652401fcd882aa2214dcafeee156a2bab7108facc342bf0bf3f53970`.
The source created 18 serial REG08 word update states, including
**two previously untested non-Golay words**. Its RF discriminator
learned serial bit order, sign and global 134.4bps bit phase
from the initial standard-DCS023 pilot ONLY. It never
fit separate phases on any heldout word. It compared
five codeword candidates with one globally continuous clock.

| Metric | Run 01 | Run 02 |
|---|---:|---:|
| RF PA duration | 1.48711s | 1.48708s |
| DCS FM source ON/OFF RMS | 5.48× | 4.15× |
| Pilot corr | 0.788 | 0.755 |
| Heldout long 185ms words | **2/2** | **2/2** |
| Heldout medium 95ms words | **3/3** | **3/3** |
| 48ms word identity, plain best candidate | **8/8** | **8/8** |
| 48ms **qualified correlation and margin** | **7/8** | **7/8** |
| 30ms word identity exploratory | 2/4 | 2/4 |

Both runs qualified the **precommitted** positive verdict
`global_bit_clock_persists_through_48ms_word_updates`:
at least 6/8 of eight 48ms heldout words had
normalized correlation ≥0.48, margin ≥0.08 over
all four wrong source words, plus required pilot,
long, medium and RF/source-energy gates.

The one 48ms word that did not meet the
strict margin (region12, A) **was nevertheless
the correct best-scored identity**; its
two top candidates were exactly tied within
the 30ms filtered excerpt. Preserve
this result as **7/8 qualified** rather than 8/8 qualified.

The new raw C and D patterns were chosen independently
before RF; `C=0x5B1B33`, `D=0x3DACD2`;
neither is valid standard Golay(23,12).
The transmitter's 48ms sequence was
`D,A,C,B,D,B,A,C`, different from the earlier
TX16G 48ms `A,B,A,B`.

### What physical mechanism is supported?

The receiver also scored three fully
predeclared serial generator hypotheses
over heldout RF samples. **No heldout
phase/clock fit** was allowed.

| Serial state model | Run01 global correlation | Run02 |
|---|---:|---:|
| **Single free-running 134.4bps bit clock, word change on write** | **0.8689** | **0.8213** |
| Clock resets phase at every word update | −0.0298 | −0.0543 |
| New word only latches at 23-bit frame boundary | 0.2104 | 0.2092 |

These measurements strongly favor a
**continuous bit-clock source with promptly
effective REG08 data updates**, rather
than word-restart or only-latch-on-23bit-frame
behavior for this exact source.

They do NOT directly measure the silicon's
internal update latency to the microsecond,
nor independently demonstrate arbitrary
unframed user payload bits, external
source-clock synchronization, spectral
emissions compliance or complex RF-IQ DAC.
The read-only discriminator recovers FM
instantaneous frequency, **not** a general
RF baseband sample bus.

The key methodological change since TX16G:
TX16G's original per-window phase freedom
misclassified 3/4 48ms regions. It was only
a *retrospective* reanalysis that recovered
4/4 by constraining all regions to the first
pilot phase. TX16H used the continuous-clock
model and distinct source words **prospectively**,
and both independently acquired physical runs
passed the frozen criterion. Do not rewrite
or re-label TX16G's original negative result.

## Evidence and hardware recovery

All physical IQ and reports are outside the repo:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`.

| File | SHA256 |
|---|---|
| `tx16h-bitclock-run01.npy` | `fa4fbbe515e7fb9f92aaa7b30ffd23c4a9aa1b7ac5fcb622bf0dbaedfc181ab2` |
| `tx16h-bitclock-run02.npy` | `c0aeed0c9c02d58d807fa2919101821215d1f8a75a61174e3fa593f887cf993d` |

Both `tx16h-bitclock-runNN-score-v1.json`
contain frozen pilot parameters, all state
word predictions and wrong alternatives,
three physical source-model correlations
and exact raw-IQ SHA256.
Both `tx16h-bitclock-runNN.json` include
firmware-return result18/18, independent
module/RSSI/SDR preflight, hardware completion
and verified full original slot/VFO restoration.
Both backups
`slot30-before-tx16h-bitclock-runNN.k6m`
contain original signed module.
The original slot-30 signed executable was
restored/readback verified each time, SHA256:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
The K6 returned to both 144.390MHz RX VFOs,
idle TX OFF. No MCU flashing, SPI erase
or alterations to the independent ttyUSB4 device.

Source `c/k6/mod/tx16h_global_bitclock.c`,
safe hash-locked capture `tools/k6_tx16h_rf_bench.py`,
offline scorer `tools/k6_tx16h_global_bitclock_analyze.py`,
Cortex-M0, synthetic controls and prospective RF
regressions `tests/test_k6_tx16h_global_bitclock.py`.
[Prospective frozen protocol](k6-tx16h-global-bitclock-protocol-20261123.md).

## Next TX16I: communicate *chosen bits*, not only choose source words

Two candidate strategies:
1. Write REG08 all-one and all-zero (or
   nearly constant non-Golay patterns) at
   controlled 20–100ms intervals. Test whether
   the DCS FM source emits actual binary symbol
   levels independent of its free-running
   23bit phase, enabling a *framed, low-rate
   NRZ/2FSK-like message generator* from raw REG08.
   It may reject all-zero, suppress DC frequency
   offset, or have DCS audio highpass settling.
2. Encode a precommitted message by choosing
   the raw 23-bit word at successive frame
   portions, with the expected global bit
   position known or trained by a receive
   preamble. Test actual RF bit error rates,
   not just source-word identity. Avoid declaring
   streaming until real message bits decode
   without after-the-fact source choice.

Neither is unrestricted arbitrary RF IQ.
