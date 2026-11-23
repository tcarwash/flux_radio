# Flux TX-16H — prospective 48-ms raw-DCS global bit-clock test

**Protocol frozen before real RF:** 2026-11-23, around 04:47 PST.
**Status:** new source and receiver tested in the Cortex-M0 emulator and synthetic RF only. **No physical TX16H result is represented in this document.**

## Physical question

TX16F physically demonstrated nonstandard 23-bit REG08 source words;
TX16G physically demonstrated source word identity at 105-ms
dwell. Its original independent-per-window frame-phase scorer
misidentified 3/4 of the 48-ms windows in two physical recordings.
A *subsequent exploratory, post-hoc* reanalysis changed ONE
assumption: retain the single pilot-estimated 134.4bps
codeword phase for the entire emission instead of refitting
each heldout short region's cyclic phase. Under that retrospective
model, TX16G's original two recordings both scored **4/4 of
the 48-ms windows** without independent short-window phase
search; codeword phases for the 105/220-ms segments also matched
the same global cycle to within 0.25 bits. This is strong
*exploratory* evidence but is NOT a prospective physical pass.

TX16H precommits a **NEW** source sequence, two **NEW** non-Golay
23-bit words, a **NEW** source image and a **NEW** 48-ms heldout
scorer before transmitting. This avoids silently upgrading
TX16G's failed original 48ms acceptance test post hoc.

## Frozen source words

The pilot remains DCS023 `0x763813`.
The two old non-Golay controls `A=0x2EAA77`
and `B=0x0F4A48` are retained as independent reference
patterns. A deterministic offline seeded word search
(`default_rng(2026112301)`), completed before RF, selected:

- **New C `0x5B1B33`**, REG08 halves `0x0B33`, `0x85B1`;
- **New D `0x3DACD2`**, REG08 halves `0x0CD2`, `0x83DA`.

Neither C nor D belongs to the 2048-word Golay(23,12)
source set used by the stock K6 B-chip Rust driver.
The five-word set's maximum cyclic absolute cross-pattern
correlation was optimized for separation before capture;
the maximum found for the newly added pair/old-word
comparisons is 0.3894 or below. Retain bit11 set in all
custom words. This is a low-rate DCS-family FM waveform,
not carrier phase IQ control.

The transmitter, in one continuously keyed RF-PA lease,
writes fixed raw-word REG08 low and flagged-high halves
with REG07 `0x0AD7` and REG51 `0x8032`, at 433.500MHz
on a user-confirmed dummy load:

| Region | Code | Duration | Purpose |
|---|---|---:|---|
| pre | DCS disabled | 40ms | RF-on negative reference |
| 0 | standard DCS023 | 220ms | **ONLY model training/pilot** |
| 1,2 | C,D | 185ms each | Heldout long-word source |
| 3,4,5 | A,B,C | 95ms each | Heldout partial word |
| 6–13 | D,A,C,B,D,B,A,C | 48ms each | **Eight prospective primary heldout windows** |
| 14–17 | B,D,A,C | 30ms each | **Exploratory only**: ~4 bits/window |
| post | DCS disabled | 60ms | RF-off-source reference |

Total expected PA-on duration ~1479ms, including
ON periods and DCS-disabled references. Firmware TX
lease **1800ms**, 60ms pre-PA settling, source
default inert unless all four bench/RF/dummy-load/
watchdog macros are independently true. No PLL
frequency writes, no firmware flashing, no raw SPI erase,
no native 2FSK FIFO, no MICIN writes and no TX
rekey between source changes. The source restores all
scalar-readable RFIC registers and disables DCS
before TXOFF; REG07/08 are known to read back
0000 in this mode and normal RX init reclaims them.

## Frozen receiver and three physical mechanisms

The independent, read-only offline RF receiver
`tools/k6_tx16h_global_bitclock_analyze.py`:
- Detects actual PA rise/fall from recorded real SDR IQ;
- FM-discriminates to 64kS/s instantaneous frequency;
- 18–360Hz bandpasses and decimates to 2kS/s;
- Uses **pilot region 0 only** to learn source bit ordering
  LSB/MSB, discriminator sign +/− and a SINGLE global
  23-bit sequence phase at a fixed 134.4bps;
- **Never fits or shifts phase in heldout regions.**
  The known word A/B/C/D is compared against every
  other known word using the same global phase;
- Uses predeclared edge trims (19ms long, 12ms
  medium, 8ms for 48ms, 6ms for 30ms).

Additionally compare three **frozen** serial source models
over heldout RF samples with only pilot calibration:
1. `global_bit_clock`: a single DCS 134.4bps phase
   continues as REG08 words change immediately;
2. `reset_on_write`: every REG08 update restarts
   the same pilot-learned word phase;
3. `frame_boundary_latch`: programmed words wait
   to replace the active word at next global 23-bit frame.

These source-model correlations are diagnostics,
NOT a separate threshold or proof of an absolute
clock phase outside the captured emission.
The source's analog filtering and unknown write
latency may reduce predicted correlation near edits.

**Precommitted pass requirements**:
- RF carrier PA on >=1.45sec and DCS-on FM-band
  median signal >=3× same-recording off reference;
- Pilot correlation >=0.53;
- 185ms long source words exactly **2/2** correct,
  correlation >=0.45, margin >=0.16 over all wrong
  words, pilot-only global phase;
- 95ms partial words at least **2/3** correct,
  correlation >=0.42, margin >=0.10;
- **48ms short words at least 6/8** correct,
  correlation >=0.48, margin >=0.08,
  all scored with **the original frozen pilot clock phase**.

30ms states are **exploratory**, excluded from the
positive verdict even when the classification is
correct; at ~4 source bits a 5-word choice may be
ambiguous. An RF energy/source success without the
48ms pass remains **unverified**, never promoted.
The test's known decoder cannot by itself prove
arbitrary message-bits without framing, exact bit
latency, emission-mask compliance, or RF carrier IQ.

## Safety/provenance and planned artifacts

Source: `c/k6/mod/tx16h_global_bitclock.c`.
Compiled RF-enabled module: **912 bytes**,
SHA256:

`de2344a7652401fcd882aa2214dcafeee156a2bab7108facc342bf0bf3f53970`

The exact wrapper is deliberately *outside* the repository:
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16h-bitclock-enabled.c`.

The host tool `tools/k6_tx16h_rf_bench.py`
pins this exact compiled hash and firmware build
`95d6b260d4122287`. It requires the confirmed
load/operator macro, checks B-chip ID 0x4829,
radio RX idle, both VFOs 144.390MHz,
trusted signed original slot30 executable,
exclusive /dev/ttyUSB0, occupancy RSSI and
RTL-SDR preflight; has **no automatic TX retries**;
saves original full signed slot, raw 5.12s RF IQ
and transaction receipt, and restores original
slot30/VFOs even on an exception.

Planned unique immutable raw archive names:
`tx16h-bitclock-run01.npy/.json`,
`tx16h-bitclock-run01-score-v1.json`,
`slot30-before-tx16h-bitclock-run01.k6m`.
A second physical run would be separately
acquired; the first remains unchanged.
Unmodified regression tests:
`tests/test_k6_tx16h_global_bitclock.py`,
synthetic positive, known wrong reset/latch modes,
stuck-pilot negative, B-chip/PA/ack guard tests.

The key distinction: **positive 48-ms REG08
word-identity updates support a serial bit-clock
continuity mechanism**, not raw RF I/Q or yet
a continuously encoded arbitrary message.
