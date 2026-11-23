# Flux TX16I — prospective literal ASCII bitstream from raw REG08 words

**Protocol frozen before RF:** 2026-11-23, approximately 04:58 PST.
**Status:** C source and independent SDR bit decoder both pass emulator
and synthetic controls; no physical result yet.

## Why this is a stronger independent test

Prior TX16F physically verified novel non-Golay 23bit source
words; TX16H prospectively showed free-running global
134.4bps source phase and changed words at 48ms,
with 7/8 qualified each on two independent conducted RF
captures. None yet showed actual **user-selected payload
bits** decoded as a message without fitting source
word identity after the fact.

TX16I attempts one precise message `FLUX!`,
ASCII bytes `46 4c 55 58 21`, **40 bits MSB-first**,
by reprogramming the B-chip DCS generator to one of
two very different **non-Golay raw 23bit words**
every 20ms:

| Intended payload bit | Raw 23-bit REG08 word | REG08 low | REG08 flagged high |
|---|---|---|---|
| 0 | `0x000000` (all zero) | `0x0000` | `0x8000` |
| 1 | `0x7FFFFF` (all one) | `0x0FFF` | `0x87FF` |

The expected waveform is frequency-level NRZ/FM-like
at **50 payload bits per second**, regardless of
unknown global DCS 23-bit code phase; both raw words
contain the same symbol in every bit position.
**Both raw words' physical behavior is untested
before this experiment.** All-zero may be rejected
or treated specially by the hardware; highpass/audio
path may suppress DC. Therefore a negative
real RF result must remain a negative and NOT be
recast as no capability to send other raw patterns.

This is not sample-accurate RF carrier IQ, not
an SDR baseband DAC, and not a legal/spectral-mask
conclusion.

## Exact transmission schedule and source

Source C: `c/k6/mod/tx16i_binary_message.c`.
One B-chip K6, 433.500-MHz conducted
operator-confirmed dummy-load TX, one PA enable,
1,800ms firmware watchdog lease. Program
REG07 0x0AD7, REG51 0x8032,
and REG08 two ordered halfwords per raw word.
No rekey, main firmware flashing, raw SPI erase,
PLL/APC/FSK FIFO or MICIN control.

Source stages:
- PA-on with DCS disabled 40ms;
- standard DCS023 pilot 200ms, proves source exists
  and independent source-data convention;
- **four 95ms 1/0/1/0 calibration controls**,
  outside message; receiver must learn only
  RF frequency-level difference from these;
- **40 MSB-first selected message bits** at
  **20ms per bit** (800ms total),
  exactly `0100011001001100010101010101100000100001`;
- source disabled 60ms, then PA off and
  TXOFF. Nominal PA-on duration **1480ms**,
  plus 60ms pre-PA settling under 1800ms
  independent firmware TX lease.

The C file is **inert by default**. All
bench/RF/dummy-load/watchdog macros must be
enabled, and the source confirms B-chip
0x4829, 433500000Hz, idle RX/no PTT,
two RSSI checks, and one bounded TX lease.
After source disabled, readable scalar
REG51/52/70/71 state is restored; banked
REG07/08 cannot be read back on this chip
and are reclaimed through normal TXOFF RX
initialization and the host VFO restore.

## Frozen receiver / scoring (no payload training)

`tools/k6_tx16i_binary_message_analyze.py`
is offline, **read-only**. It reads raw real
SDR RF IQ at 1.024 MS/s; detects actual
PA rise/fall, FM-demodulates to 64kS/s,
and preserves DC frequency deviation via
a 260Hz lowpass. It uses a separate fixed
18–360Hz source pilot scorer to verify
DCS023 without payload data.

The **four non-message controls 1/0/1/0 ONLY**
train the two FM levels and midpoint
decision threshold; each control window
uses its interior 56ms mean, excluding
early/late edges. It **cannot fit any
threshold, sign, bit timing or word phase
from the 40 message bits**.

Each 20ms message symbol is decoded
from its center **10ms**, excluding
6ms early / 4ms late edge settling;
bit labels are fixed by the source C
bytes before any RF. The recovered
40bit sequence is grouped into five
ASCII bytes. All per-bit FM means,
decisions, threshold offsets and error
bits are recorded in the immutable report.

**Predeclared full success requires**:
- RF PA duration ≥1.46s;
- pilot DCS023 normalized correlation ≥0.48;
- calibrated 1-vs-0 FM-level means separated
  by ≥130Hz;
- repeated same-level 1/0 controls vary
  by ≤30% of the calibrated level
  separation;
- **exact 40/40 payload bits** decoded
  (zero errors) and recovered bytes
  exactly `FLUX!`. No bit corrections
  or post-capture threshold changes.

An RF-level success with one or more
bit errors is only
`RF_symbol_levels_verified_but_payload_unqualified`;
source-level failure is
`no_qualified_binary_RF_symbol_levels`.

Synthetic controls are frozen BEFORE RF:
positive exact 40-bit payload, repeating
zeros false-positive rejection, absent
binary RF source, default-inert compiled
module, B-chip/RSSI/occupied-channel
guards, fixed 1,800ms lease and complete
original scalar restore. **No 20ms bit
jitter/spectral mask claim** is authorized.

## Exact hardware artifacts and guard rails

RF active C module compiled size **1002 bytes**,
SHA256
`b86d14f61619f28293b126f4e076d5a6fa8769f531104192eb24fe593477035f`.

External RF enabled wrapper (not checked into Git):
`~/flux-bench/tx-injection-20261122/tone-oscillator/tx16i-flux40-enabled.c`.

Exact hash-pinned one-shot host harness:
`tools/k6_tx16i_rf_bench.py`. It verifies
firmware build `95d6b260d4122287`,
trusted signed original slot30,
radio standby and both VFOs at 144.390MHz,
exclusive ttyUSB0, SDR/RSSI preflight,
no automatic retry, then saves original
signed module and raw IQ and verifies
original slot/VFO restoration.

Immutable planned artifacts under
`~/flux-bench/tx-injection-20261122/tone-oscillator/`:
`tx16i-flux40-run01.npy/.json`,
`tx16i-flux40-run01-score-v1.json`,
`slot30-before-tx16i-flux40-run01.k6m`.
A second independent run may follow.
Reanalysis must not overwrite results.

For physical evidence and limitations before
this experiment, see
[TX16H](k6-tx16h-physical-20261123.md).
