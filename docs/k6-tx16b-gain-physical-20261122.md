# Flux TX-16B — physically verified dynamic subaudio FM gain control

**Physical date:** 2026-11-22 Pacific / 2026-11-23 UTC.
**Radio:** K6 B-chip FD6818B/BK4829 (ID 0x4829),
firmware `95d6b260d4122287`, 433.500-MHz
conducted dummy-load TX, air-coupled RTL-SDR
1,024,000 complex IQ samples/s.

**Verdict: confirmed on two independent physical emissions.**
The exact RF source and original acceptance criteria
were frozen in commit **`d94fef7` BEFORE either
physical capture**, with an inert default binary
and mandatory RF watchdog/load compile gates.

## New capability proven

On the B-chip, **REG_51[6:0] dynamically controls
the FM deviation produced by the REG_07
subaudio oscillator while the transmitter stays
continuously keyed**. The PA supply/power state
does not change across the eight slots. The
100-Hz CTCSS frequency word `REG_07=2064`
is unchanged throughout the modulation-gain ladder.
This is a genuine independent *FM deviation
amplitude* actuator, **not** an RF amplitude DAC.

### Exact RF observations (100-Hz CTCSS source)

| Source gain | Run 01 FM deviation | Run 02 FM deviation |
|---:|---:|---:|
| 0, CTCSS disabled | 0.43 Hz residual | 0.29 Hz residual |
| 8 | **224.59 Hz** | **224.37 Hz** |
| 16 | **269.59 Hz** | **269.97 Hz** |
| 32 | **359.47 Hz** | **359.56 Hz** |
| 50 | **561.86 Hz** | **561.43 Hz** |
| 64 | **718.49 Hz** | **718.51 Hz** |
| 32, repeated | **359.61 Hz** | **359.50 Hz** |
| 0, CTCSS disabled | 0.06 Hz residual | 0.19 Hz residual |

All six enabled windows in each conducted
RF capture contain **100.0-Hz** subaudio
within the frozen ±4-Hz threshold.

The gain64/gain8 FM-deviation amplitude
ratio is **3.199×** and **3.202×**.
The two gain32 levels within each capture
differ by **0.0393%** / **0.0169%**.
All four gain increases between
8→16→32→50→64 exceed the frozen
10% minimum. The disabled controls
are more than 20× quieter than gain64,
and the response is monotonically increasing
over these tested gain words.

**Not all FM deviation scales linearly
with gain:** gain8 already produces
~224 Hz (not 1/8 of gain64); this
could reflect RFIC internal gains,
filter biases or source behavior.
No calibration of RF output amplitude
or spectral occupancy has yet been made.
The high levels at this low audio frequency
are not automatic evidence of compliant
on-air CTCSS deviation.

## Hardware integrity and frozen criteria

Single-shot procedure (two independently
restarted runs; no automatic retry):
the B-chip's original signed slot 30
executable was verified and backed up,
one exact code SHA256 image installed,
the PA keyed once with an 1800-ms watchdog,
eight 185-ms source gain changes made,
then the original slot 30 and two
144.390-MHz VFOs restored and verified
by readback, both RX idle.

- Code: `c/k6/mod/tx16b_ctcss_gain.c`
- Exact RF-armed module size: **705 bytes**
- Exact code SHA256:
  `9d8600fa6e58efa1736e0c7844d14e6509e4754f5bd72aa636107af4a9708b1a`
- Frozen protocol:
  [TX-16B gain ladder](k6-tx16b-gain-physical-protocol-20261122.md)
- Original trusted slot 30 executable SHA256:
  `6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`
- Offline analyzer:
  `tools/k6_tx16b_gain_rf_analyze.py`;
  the only post-capture code change was
  fixing serialization of a `numpy.int64`
  into JSON, **not changing thresholds,
  fitting, or verdict**.
- Emulation/synthetic and physical
  regression tests:
  `tests/test_k6_tx16b_gain.py`.
- No native firmware, radio calibration,
  TX synth PLL words, REG_70/71
  main audio source or SPI user table
  sectors touched.

All original RF IQ files and signed
hardware receipts are outside Git:

`/home/tyler/flux-bench/tx-injection-20261122/tone-oscillator/`

| File | SHA256 / evidence |
|---|---|
| `tx16b-gain-run01.npy` | `21efc738fdef4c9483b829f5c2f2a51116561a6a8021853e98d363d92f31be6` |
| `tx16b-gain-run02.npy` | `ed9bda3dbf2d2e7140c581994fb67fecb98ec1c4ffbc020a80f54a4dbf034d00` |
| `tx16b-gain-runNN.json` | Verified complete RF/program/restore receipt |
| `slot30-before-tx16b-gain-runNN.k6m` | Each pre-replacement full signed module |
| `tx16b-gain-runNN-analysis-v1.json` | Frozen FM discriminator eight-window gain analysis + SHA |

## Implication for arbitrary waveforms

We now have three actual useful
serial-controlled B-chip FM degrees
of freedom in physical experiments:

1. Higher-frequency tone oscillator
   `REG_70/71`: arbitrary scheduled
   audio-tone frequency/gain and
   pilot-conditioned retained RF-carrier
   phase steering (TX15T/U).
2. Lower-frequency independent subaudio
   oscillator `REG_51/07`:
   scheduled 67–203.5-Hz tone
   frequency and one continuous
   FM-deviation gain actuator (TX16A/B).
3. Simultaneous composition:
   both sources physically coexist
   under one RF key with no significant
   suppression for the tested
   100Hz/1100Hz gains (TX16C).

However all three are still
**FM-domain controls**. Independent
RF-carrier envelope/AM and
true arbitrary IQ remain unproved.
The next interesting task is to
measure a **phase-aware composite**
using both generators and to
explore **TX-16D** subaudio
phase continuity through gain/enable
changes and **TX-16E** DCS
Golay/bitstream data entry.

### Reproduce offline without a radio

```sh
cd /storage5/dev/flux-tx16-subaudio-modulation
python3 tools/k6_tx16b_gain_rf_analyze.py \
 --iq ~/flux-bench/tx-injection-20261122/tone-oscillator/tx16b-gain-run01.npy \
 --out /tmp/tx16b-new-unique.json

PYTHONPATH=/tmp/flux-fsklab-unicorn-deps python3 -m pytest -q \
 tests/test_k6_tx16b_gain.py \
 tests/test_k6_tx16c_combined_fm.py
```
