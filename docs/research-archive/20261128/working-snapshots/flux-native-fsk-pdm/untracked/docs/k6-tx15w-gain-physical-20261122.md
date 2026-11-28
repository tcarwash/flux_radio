# Flux TX-15W — B-chip REG70 gain is a repeatable, phase-preserving FM deviation actuator

**Physical measurement:** 2026-11-22 Pacific / 2026-11-23 UTC.
**Prospective source+scorer frozen in `05c71e9` BEFORE RF.**
**Hardware:** K6 FD6818B ID 0x4829, firmware `95d6b260d4122287`,
433.500-MHz operator-confirmed dummy load, air-coupled RTL-SDR
1.024 MS/s U8 complex RF IQ. No main firmware flash.

This is a separate control dimension from TX-15U
tone-frequency pulse/retained RF-carrier phase and TX-15V
REG70 tone enable gating. **Changing REG70 gain changes
the amplitude of the FM frequency deviation, not
the RF transmitter power envelope.**

## Physical stimulus and findings

13 fixed 85-ms gain plateaus at a **single constant
1091-Hz audio oscillator REG71=11264**; only REG70
changed according to the predeclared ladder:

```text
 24, 8, 24, 16, 24, 32, 24, 48, 24, 64, 24, 80, 24
```

PA remained keyed continuously on the dummy-loaded
bench through all plateaus. Gain word is
`0x8000 | (gain<<8)`, with no PLL, APC, RF power,
I2S or MICIN register intervention.

One PA-off readback transaction (result
`tx15w n=13 tone=11264 pa=0`) and two independently
recorded PA-on transactions (result
`tx15w n=13 tone=11264 pa=1` each)
completed with full verified original module/VFO restoration.

Offline RF-discriminator amplitude and tone-phase
analysis used the fixed **only first two gain-24
references at indices 0/2** as training and
heldout slots thereafter. It detected actual RF
onset, discarded 14ms from each plateau
boundary, learned a common oscillator phase/rate
from those first two reference slots, then
measured six different gain codes and five
further 24 references independently.

### Two independently replicated gain-deviation curves

The table gives **FM-discriminator audio sine
amplitude** (units Hz of received instantaneous
frequency deviation), not RF power amplitude.

| REG70 gain code | Run 01 deviation (Hz) | Run 02 deviation (Hz) | Ratio to gain24 reference |
|---:|---:|---:|---:|
| 8 | 848.3 | 848.2 | **0.714** |
| 16 | 1017.8 | 1018.6 | **0.857–0.858** |
| 24 | 1187.4 | 1187.5 | **1.000** |
| 32 | 1356.7 | 1355.9 | **1.142–1.143** |
| 48 | 2034.0 | 2035.2 | **1.713–1.714** |
| 64 | 2713.0 | 2713.2 | **2.285–2.286** |
| 80 | 4069.5 | 4070.4 | **3.427–3.429** |

The response is strongly monotonic and repeatable,
but clearly **not a globally linear gain-code law**
over 8–80. This suggests either a hardware
range/scale transition or nonlinear internal
mapping; the specific bit-field interpretation
should be verified before claiming general
linear control for intermediate or extreme
codes. The physical curve itself can provide
a lookup table for these seven measured codes.

| Independent holdout result | Run 01 | Run 02 |
|---|---:|---:|
| Pilot audio oscillator frequency | 1090.92634 Hz | 1090.92565 Hz |
| Repeated gain24 max-min amplitude spread | **0.148%** | **0.314%** |
| Heldout gain24 audio-phase RMS | **0.0376°** | **0.1652°** |
| All heldout gain values audio-phase RMS | **0.0325°** | **0.1556°** |
| Monotonic adjacent gain separation | Pass | Pass |
| Stable repeated gain24 references | Pass | Pass |
| Phase-preserving gain qualified | **Pass** | **Pass** |

The engineering criterion was defined
*before* physical RF: adjacent gain codes
must differ by ≥5% of the gain24 FM
deviation; repeated gain24 amplitudes
must vary ≤15%; and repeated reference
phase RMS must be ≤18°. All criteria
passed both recordings by wide margins.
Synthetic positive, gain-insensitive,
and induced-phase-error controls passed
before the physical captures.

**Key limitation:** The results quantify the
steady-state response of 85-ms gain
plateaus, not fast switching bandwidth.
At 150 gain writes/s or faster,
REG70 update settling, radio audio FM filtering,
emitted spectral occupancy, and phase
continuity remain untested. The RF receiver
is not calibrated; results are composite
TX and SDR response, not absolute
transmitter deviation certification.
The phase figures refer to the recovered
**audio tone's phase**, not direct RF
carrier phase EVM.

## Reproducibility and recovery

- Source: `c/k6/mod/tx15w_gain_ladder.c`.
- Safe one-shot transaction:
  `tools/k6_tx15w_rf_bench.py`.
- Read-only analyzer:
  `tools/k6_tx15w_gain_ladder_analyze.py`.
- Tests:
  `tests/test_k6_tx15w_gain_ladder.py`,
  `tests/test_k6_tx15w_gain_ladder_analyze.py`.
- Precommitted protocol:
  [TX-15W freeze](k6-tx15w-gain-prospective-20261122.md).

Physical archive:
`~/flux-bench/tx-injection-20261122/tone-oscillator/`.

| Capture | Raw IQ SHA256 |
|---|---|
| `tx15w-gain-0-run01.npy` (PA off) | archived with independent transaction receipt |
| `tx15w-gain-1-run01.npy` | `9cdd6f449c94b8019589a4fd9a724bf9c974f683dae61abb18aab342f3caf0a4` |
| `tx15w-gain-1-run02.npy` | `1270eba657fe638d64a68b59d0984135017300fe3df4c1ae58b55ef3f04cb20` |

For each trial, its matching `.json` contains
hardware firmware completion, saved original
signed slot-30 envelope and exact radio
restoration receipt. The two PA-on trials
also have corresponding `-gain-v1.json`
frozen-evaluator reports. All readback
checks and source hashes verified;
the latest radio restoration is preserved.

Exact compiled temporary source code SHA256:
- PA off `2b49c6e8d6f05013892d1e6c48c28b7a83790a88d57ea68d33ba00f69b2d2422`
- PA on `1c8e29ae886a1abfefa3800bffa7f5b1d549448ef50ab1799cb42dbc02effe83`

Trusted original slot30 executable SHA256:
`6580529c1ba552dfb9db795ce05d629ad5ac7da95231acab2bda92b349ece522`.

### Interpretation for arbitrary RF waveform research

TX-15U, TX-15V, and TX-15W now give
the firmware three distinct measured serial controls
over **a constant-envelope FM carrier**:
1. **REG71 tone frequency**: changes source instantaneous
   FM audio frequency, with RF-carrier phase steering
   experimentally validated under pilot calibration.
2. **REG70 enable**: suppresses/restores the FM tone
   without restarting its oscillator phase.
3. **REG70 gain**: changes effective FM frequency
   deviation magnitude monotonically, without
   significant recovered tone-phase changes
   at the measured 85ms dwell.

Together they may support **programmable,
phase-preserving frequency trajectories** over
a useful audio bandwidth. But this is **not
arbitrary complex RF I/Q** and no fast
sample-by-sample amplitude/phase control
or compliant spectral mask has been measured.

**Next TX-15X:** test **rapid REG70 gain updates
at 50/150 Hz** with a fixed tone, pilot/holdout
matched waveform and independent raw-IQ phase
and spectrum validation. Then develop source-
programmed *differential phase-state targets*
using the combination of gain and tone-frequency
writes; preserve TX-20 APC, TX-18 digital baseband,
TX-11 2FSK/PDM and TX-14 hardware reference
as alternatives.
