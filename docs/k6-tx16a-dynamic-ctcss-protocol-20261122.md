# Flux TX-16A — B-chip subaudio CTCSS live frequency-retune protocol

**Branch** `research/tx16-subaudio-modulation`.
**Design dated** 2026-11-22 PST / 2026-11-23 UTC.
**Status:** source-emulated, analyzer synthetic-tested; **no real TX16A RF result at time of protocol freeze**.

## Research question

Does the K6's **independent** FD6818B/BK4829 CTCSS generator
respond immediately to `REG_07` primary CTC1 frequency changes
**while keyed**, without changing native audio-tone
`REG_70/71`, MICIN, PLL frequency `REG_38/39`,
`REG_30` TX state, or PA state?

Unlike TX-15U (50–2500 Hz audio tone generator producing
a 40-ms retained complex-RF phase displacement),
the CTCSS source operates from approximately
50–250 Hz and has separately configured gain. Even
if responsive, it is initially evidence only of a
second controllable **FM deviation source**, not signed
baseband modulation or direct arbitrary RF IQ.

## Evidence for the register path

The **running B-chip port** Rust driver
`firmware/k6-aura/build/aura-fd6818b-port/src/drivers/fd6818b.rs`
(ignored build path on the main development worktree)
contains `set_subaudio_tx()`:

- `REG_CTCSS = 0x51`; analog CTCSS uses
  `0x9000 | (cts_mod_depth & 0x7f)`.
  Bit 15 enables the source; bit 12 selects CTCSS
  instead of DCS; bits 6:0 tune modulation gain.
- `REG_SUBAUDIO_FREQ = 0x07` primary CTC1 control:
  `trunc(tenths_hz * 206489 / 100000)`.
  E.g. 100.0 Hz = `2064`, 67.0 Hz = `1383`,
  151.4 Hz = `3126`, 203.5 Hz = `4202`.
- `0x07` has **bank bits**, and the source also
  writes `0x2000 | 0x01CD` for the separate
  55-Hz tail-squelch bank. A write to this bank
  must NOT be misinterpreted as a signed FM offset.
- `REG_08` conveys DCS Golay bitstreams, while
  `REG_52` manages filtering/tail behavior; those
  are not changed by the first TX16A test.
- Earlier independent data include a real 55-Hz
  tail-tone RF observation, but not a measured
  in-transmission frequency-word retune.

This source agrees with the public
[FD6818 register guide](https://www.glaver.org/blog/UV-17/FD6818.pdf)
and [UV-K5 BK4819 source](https://github.com/chouyu/uv-k5-firmware-ssbtx/blob/main/driver/bk4819.c).
That similarity is **not proof** of B-chip dynamic
retune behavior; real B RF measurements are required.

## Frozen source waveform and TX bounds

Eight 185-ms measured windows, constant
PA-on during all windows, one `tx_on(1800)`
and one `tx_off()`:

| Index | REG_51 | REG_07 primary bank | Expected emitted subaudio |
|---|---|---|---|
| 0 | disabled | untouched | no tone (negative control) |
| 1 | `0x9032` | `2064` | 100.0 Hz |
| 2 | **unchanged on** | `1383` | 67.0 Hz |
| 3 | **unchanged on** | `3126` | 151.4 Hz |
| 4 | **unchanged on** | `2064` | 100.0 Hz |
| 5 | disabled | untouched | no tone (negative control) |
| 6 | `0x9032` | `4202` | 203.5 Hz |
| 7 | disabled | untouched | no tone/guard before de-key |

Preparation is at most 60 ms after TXON,
for approximately 1.54 s total requested
lease occupancy, leaving 260 ms before
the 1.8-s watchdog. The **RF PA is keyed only
when explicit fixture and watchdog compile-time
acknowledgments are provided**, and negative
controls have RF PA still keyed but subaudio disabled.

No automatic retransmission or second trial. The
source checks B-chip ID 0x4829, fixed test
frequency 433.500 MHz, both RSSI occupancy
preflights, no pressed key, `REG_51=0`
after the host's `tx_on` setup, and no
unowned or unexpected register state.
All individual 5-ms delay chunks recheck
the key. Every exit path disables PA,
restores saved `0x07/0x51/0x52/0x70/0x71`,
and calls TXOFF. RX initialization by the
core restores the full normal RF configuration.

Even the PA-off compile variant calls
`tx_on()`, so it may emit unamplified RF.
**Use the conducted dummy-load fixture for
both variants.** This source does not touch
main flash, calibration sectors, native
FSK FIFO, MICIN, clock trims or PLL frequency.

## Frozen offline RF discriminator, acceptance criteria

`tools/k6_tx16a_subaudio_rf_analyze.py`
reads a raw 1.024-MS/s interleaved U8
RTL-SDR IQ `.npy` capture. It applies
the already measured SDR correction
(`+280500 Hz` relative to its
433.750-MHz center) and decimates
to 64 kcomplex samples/s. A smoothed
RF-magnitude envelope independently
locates PA rise and fall; it DOES NOT
derive the real start time from source
commands alone.

The FM discriminator frequency trace is
examined within eight predeclared
source windows, excluding the first/last
25 ms of each to avoid analog settling.
The algorithm projects each 135-ms interior
onto a fixed 55–220-Hz audio-frequency grid
at 0.75-Hz increments and determines
the strongest subaudio tone and FM deviation.

**Positive:** PA duration at least 1.35 s,
at least **four of five** CTCSS-on windows
within **±8 Hz** of their source tone,
ALL directly retuned `0x07` windows
2/3/4 within ±8 Hz, and median
expected-tone FM-deviation score at least
**4×** the median quiet-reference
score from windows 0/5/7.

**Negative:** all five nominally enabled
source scores remain below **1.5×**
the no-tone reference. **Inconclusive**:
all other outcomes; do not stretch a
weak/mismatched capture into proof.

These predeclared thresholds show
real-world gain/frequency behavior,
NOT PLL settled carrier phase,
independently programmable complex
I/Q, a calibrated RF power spectrum,
safety for over-the-air use, or
guaranteed simultaneous TX15 + TX16
modulation. If the existing CTCSS
source is filtered or delayed, note
that explicitly and design a separate
pilot/frequency-response experiment.

## Artifacts and verification

- `c/k6/mod/tx16a_subaudio_probe.c` — inert default;
  guarded single-key TX configuration.
- `tests/test_k6_tx16a_subaudio_probe.py` —
  Cortex-M0 emulator PA-on/off, 8-slot
  register sequence and restore, negative
  firmware/radio states, exact B-chip
  frequency word arithmetic, RF compile gates.
- `tools/k6_tx16a_subaudio_rf_analyze.py` and
  `tests/test_k6_tx16a_subaudio_rf_analyze.py` —
  read-only RF plateau analyzer, synthetic
  8-tone/negative controls and PA-on acquisition.
- `tools/k6_tx16a_rf_bench.py` — hash-pinned
  one-shot slot-30 transaction, original
  module backup, two radio RSSI guards,
  SDR occupancy check, verified original
  module/VFO restore.
- Fixed RF-armed wrapper OUTSIDE Git:
  `~/flux-bench/tx-injection-20261122/tone-oscillator/tx16a-subaudio-enabled.c`.
  Compiled module code SHA256:
  `733286f29f9c770dd9c45a7a91c4df35b89933d18a0e2ed7a8048c22f64cabfc`.

The live test, if executed, must archive
`tx16a-subaudio-run01.npy/.json`, a
new `slot30-before-tx16a-subaudio-run01.k6m`
and `tx16a-subaudio-run01-analysis-v1.json`
alongside other raw RF experiments, then
check the final radio is idle on both
144.390-MHz VFOs and still has the
exact original signed slot-30 executable.
**Do not delete or overwrite other
agents' TX-17C artifacts or test modules.**

### Offline test

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
  tests/test_k6_tx16a_subaudio_probe.py \
  tests/test_k6_tx16a_subaudio_rf_analyze.py
```

## Following TX-16 experiments

- TX-16B: subaudio gain vs deviation, 0x51[6:0],
  with normal 0x07 tone fixed and PA power fixed.
- TX-16C: concurrent internal tone oscillator
  REG_70/71 + subaudio REG_51/07 using a
  single guarded module, verifying superposition
  and coexistence over the *same* carrier IQ.
- TX-16D: very-low-frequency signed/baseband
  by CTCSS rate or phase switches; test chip
  phase discontinuity and dynamic bandwidth.
- TX-16E: DCS data words `0x08`, 134.4 b/s
  with inversion `REG_51[13]`, test effective
  independent digital FM source.
- TX-16F: tail phase/rotation control
  `REG_52[15:13]` and dual bank `REG_07[15:13]`,
  source-specific rather than claiming direct
  RF phase.
