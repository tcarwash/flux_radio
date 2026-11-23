# Flux TX-16C — two independent FM sources coexist on one RF carrier

**Physical date:** 2026-11-22 Pacific / 2026-11-23 UTC.
**Hardware:** actual K6 FD6818B/BK4829 B-chip 0x4829,
firmware build `95d6b260d4122287`, conducted
433.500-MHz TX into confirmed dummy load,
air-coupled 1,024,000-complex-sample/s RTL-SDR.

**Physical verdict: CONFIRMED on two independently captured emissions.**
The code, signal schedule, offline scorer, source-image SHA256,
positive thresholds and negative controls were frozen in
commit `8dd37fb` **before the first TX16C physical capture**.
See [precommitted protocol](k6-tx16c-two-source-fm-protocol-20261122.md).
This worktree is isolated from parallel TX-17C/TX-15V development.

## Core observation

The K6 can transmit **both the independently controlled
REG_70/71 audio oscillator and REG_51/07 CTCSS subaudio
oscillator simultaneously on the same RF carrier**, without
rekeying, changing REG_30 or the 0x38/0x39 carrier PLL words.

Two eight-window tests used the same precommitted timeline:
OFF, HIGH-only, BOTH, LOW-only, BOTH, HIGH-only, OFF, OFF.
HIGH is 1,100 Hz audio tone under REG_70=0x9800,
REG_71=11356; LOW is 100-Hz CTCSS under REG_51=0x9032,
REG_07=2064. Both sources were enabled at
fixed, separately programmable gain values.
The RF PA was continuously keyed within each trial,
one 1,800-ms watchdog lease.

### Results from the actual RF complex-IQ discriminator

| Quantity | Run 01 | Run 02 |
|---|---:|---:|
| RF signal present, module completed | 8/8 | 8/8 |
| High-alone FM deviation | 1186.5 Hz | 1186.5 Hz |
| Low-alone FM deviation | 560.9 Hz | 561.3 Hz |
| Joint HIGH deviation, first both window | 1185.8 Hz | 1185.6 Hz |
| Joint HIGH deviation, second both window | 1186.2 Hz | 1186.4 Hz |
| Joint LOW deviation, first both window | 561.4 Hz | 561.4 Hz |
| Joint LOW deviation, second both window | 561.3 Hz | 561.4 Hz |
| Relative HIGH amplitudes when both active | 0.9994 / 0.9997 | 0.9992 / 0.9999 |
| Relative LOW amplitudes when both active | 1.0008 / 1.0007 | 1.0001 / 1.0002 |
| Precommitted acceptance | **PASS** | **PASS** |
| Original module and VFO restored | Yes | Yes |

In both physical captures, all expected HIGH frequency
estimates were **1100.0 Hz**, all expected LOW
estimates were **100.0 Hz**.
In negative-control windows a HIGH component
near 1100 Hz was only about 1–2 Hz of
recovered deviation, and the LOW component
near 100 Hz was typically 0.5–6 Hz.
Both present while enabled, both absent
in the relevant disabled source windows.

The joint components retained essentially
their solo measured FM deviation, comfortably
inside the frozen 0.45–1.60 joint/solo criterion.
This shows **two FM-deviation components coexist and
are independently gated at these two tone frequencies
and tested gains**.

A narrow peak-to-solo ratio near 1.0 is **not
proof of unbounded linear superposition** at
larger aggregate deviation, every tone,
or high dynamic update rates. It shows no
significant cross-suppression under the
specific two-generator conditions tested.

## Physical and artifact integrity

The prepared, exact RF module is 822 bytes,
compiled-code SHA256:

`2a1630c79e83c4b21305a2bce0b25bb79720729470b71477adb360a36130ecc3`

The first experiment used the safe bench wrapper
`tools/k6_tx16c_rf_bench.py`, with verified
module code, firmware/cable-only API and
trusted slot-30 original code. The second
was a separate full transaction using the
unchanged module and pre-frozen scorer,
**not** an automatic retry.

The original slot 30 code SHA256 was:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.
It was separately backed up, restored and
verified by signed-envelope readback after
each 8-step emission. Both VFOs returned to
144.390 MHz, TX idle, no main firmware flash
or calibration changes. Neither test
wrote the native FSK FIFO, MICIN, or PLL
frequency registers.

All raw SDR files and receipts reside under:
`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

| Archived artifact | SHA256 / description |
|---|---|
| `tx16c-combined-run01.npy` | `76173479fa083f55a399d0f0f819a694e306720f2fed1f6e085ffeec3c668cd6` |
| `tx16c-combined-run02.npy` | `9a33e4f0950ae999703ae1aeb3ea736518ae48934a074fac0b1750f429195362` |
| `tx16c-combined-runNN.json` | Full firmware and radio restoration receipts |
| `slot30-before-tx16c-combined-runNN.k6m` | Full previous signed slot-30 envelope |
| `tx16c-combined-runNN-analysis-v1.json` | Eight FFT-style quadrature projections, raw IQ hashes and scored thresholds |

The C source is `c/k6/mod/tx16c_combined_fm_probe.c`,
offline analyzer `tools/k6_tx16c_combined_rf_analyze.py`,
read/write physical harness
`tools/k6_tx16c_rf_bench.py`, and reproducibility
regressions in `tests/test_k6_tx16c_combined_fm.py`.

## What this does and doesn't imply

**Proved:** serial-controlled K6 B-chip has two
independent internal FM source frequencies and
gain/enable controls which can modulate the *same*
transmitter concurrently. The chip's internal
audio and subaudio sources can therefore be
combined for a richer *frequency modulation
trajectory* than a single oscillator alone.

**Not proved:** arbitrary signed complex RF I/Q,
calibrated transmitter RF power spectrum,
arbitrary continuous modulation bandwidth,
precise phase-state resets, independent amplitude
modulation, direct digital baseband input, or
full 4-FSK/QAM/OFDM transmission.
The complex SDR capture has been processed
with an **FM discriminator**; joint FM
deviation is not independent RF carrier
envelope/polar control.

### Next hypotheses / go-no-go experiments

- **TX-16B**: change REG_51 subaudio gain
  dynamically while keeping subaudio frequency fixed.
  Can CTCSS deviation reliably reach
  near-zero/intermediate levels? Does it
  affect REG_70 modulation when both are active?
  Select 4–6 fixed gain values, compare RF
  deviation under a constant PA.
- **TX-16D**: CTCSS oscillator phase continuity
  under word change and enable/disable,
  with predeclared pilot, SDR-relative
  signed RF phase change and phase-reset
  negative controls. Can this become a
  second controllable phase *basis*?
- **TX-16E**: DCS data path REG_08 (Golay
  encoded 134.4 bits/s) with polarity
  inversion REG_51[13]. Determine if
  arbitrary bitstream updates (not only
  fixed standard DCS) can be transmitted
  without restart and recovered from raw RF IQ.
- **TX-15V**: independent work on REG_70
  oscillator enable/gain gating, plus
  requested phase-state selection.
- **TX-17D**: carrier synth REG_38 readback
  was not enough to move the RF during
  keyed TX on B; test RXON/TXON relatch
  separately but expect phase loss.
- **TX-20/TX-21**: APC amplitude envelope
  or joint APC+FM physical test remains
  an independent hard problem. Two
  FM sources are not an RF-IQ DAC.

## Offline reanalysis

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
python3 tools/k6_tx16c_combined_rf_analyze.py \
 --iq ~/flux-bench/tx-injection-20261122/tone-oscillator/tx16c-combined-run01.npy \
 --out /tmp/tx16c-new-unique-report.json

PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
 tests/test_k6_tx16a_subaudio_probe.py \
 tests/test_k6_tx16a_subaudio_rf_analyze.py \
 tests/test_k6_tx16c_combined_fm.py
```
