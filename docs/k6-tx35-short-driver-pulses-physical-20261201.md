# TX-35 short internal-driver gain pulses — physical RF, December 1, 2026

**Result:** On the physical FD6818B (chip 0x4829), 36 pulse pairs of
REG36 lower byte `0xA2 → 0x9A → 0xA2` at nominal 5 ms, 2 ms, and
1 ms plateaus, with the **calibrated APC upper byte unchanged and
external APC still enabled**, did not produce a clearly resolvable
amplitude-modulated carrier. This is a one-run negative result for one
internal-driver decrement, **not a claim that the radio cannot produce AM**.
Prior TX-20 on-air APC-target changes demonstrated actual dynamic AM
at 24–91 Hz (docs/k6-apc-fine-hysteresis-bandwidth.md).

## Experiment and RF evidence

* Owner-confirmed dummy load, 446 MHz, fixed-gain desktop RTL-SDR at
  446.250 MHz LO, 1.024 MS/s, uncalibrated air coupling. No harmonic
  receiver used in this run. TX time limited to 650 ms by the already
  existing watchdog and module TX lease.
* The temporary module acquired a low-power TX, initialized PA-off,
  keyed PA on, held 50 nominal ms at the original gain, performed
  8 × (5 ms down + 5 ms restored), 12 × (2 ms down + 2 ms restored),
  16 × (1 ms down + 1 ms restored), and held 45 ms at original gain;
  then PA off, RX. No REG19 bias changes, no APC-target changes.
* Compiled-virtual-radio test: 2 relevant tests passed including 36
  down steps and successful restoration.
* **Actual physical radio:** module result `36`, report
  `driver pulses 5/2/1 ms done`, 36 software-verified down/write/restore
  cycles. Observed RF carrier duration **306.97 ms**, longer than the
  nominal 255 ms of holds; loop and register-write overhead contribute.
  This prevents treating requested hold times as exact on-air times.
* All received IQ samples at this fixed gain were unclipped. Direct
  phase/frequency properties and full spectral compliance are not
  established by this experiment.

The analyzer removed the carrier and compared 0.25 ms complex-baseband
amplitude bins. Because actual burst duration was longer than nominal,
the reported sub-windows were inferred from measured RF onset and a
whole-burst hold-time overhead estimate, **not direct timestamps of
register changes**. Free-frequency fitted sine amplitudes may include
receiver noise or drift; they are **not detections** of intentional AM.

| Commanded half-period | Approx. analysis segment (ms from RF on) | Maximum sinusoidal received amplitude fit | Equivalent fitted peak-to-peak | Measured bin-to-bin RMS |
|---|---|---:|---:|---:|
| 5 ms | 68–145 | **0.346%** | 0.060 dB p-p | 0.093 dB |
| 2 ms | 163–206 | **0.232%** | 0.040 dB p-p | 0.094 dB |
| 1 ms | 220–249 | **0.221%** | 0.038 dB p-p | 0.090 dB |

For comparison, a carrier-only reference 12–48 ms after RF onset had
0.095 dB bin RMS and a 0.185% fitted 87 Hz amplitude. The final
carrier-only section likewise had a fitted 0.168% at 87 Hz, 0.353%
at 202 Hz, and 0.212% at 369 Hz. Thus none of the above small
free-frequency fits is compelling evidence for a repeatable RF amplitude
response. At most there may be a very small transient, not useful
broadband amplitude modulation.

## Return to original state

The temporary bench firmware was flashed only to exercise the
already-tested opt-in REG36 driver callback. After the one-shot module
completed, the module was removed; a read-only RX register census
returned REG19=1041, REG30=BFF1, REG36=0022, REG37=9F1F; the original
22 SPI module objects and calibration bytes matched the backup.
The production Base+Scan+Designer+Data firmware was then reflashed and
**independently verified**: build `60eda3e2ee518cca`, all original
22 objects exact, calibration exact, both VFOs 446.000 MHz FM,
TX OFF, standby idle. Bench lock released.

## Source evidence (retained locally, not committed)

Evidence root: `~/flux-bench/tx35-driver-pulses-20261201/`

* `run.json`, `run.log`, `preflight.json`, `postflight.json`
* `desk.raw` SHA256 `0b3c5d7097c39d90fee552da419a9b82f9858e84a34d1ff48108ed416c4cef9a`
* `pulse-analysis-refined.json`, `pulse-analysis.json`,
  `refine_rates.py`, `analyze_pulses.py`
* `flash-lab.log`, `flash-original.log`

Temporary lab firmware reused the previous opt-in Base+Data artifact
`~/flux-bench/tx35-driver-20261201/pack/firmware.bin`, build ID
`1f9e93b4f4a90649`, SHA256
`9be924e67f390b0c904f34bf33fcdc3736ebea1e80083587f9f6dd404888bdf5`.
Original full-pack binary SHA256
`abcdb1b12463fcfe7d15986bf0406b3a4906ff4fdf5ba1e6961a36f02cc50215`.

## Next independent physical experiment

The present regulator may be compensating for the single internal
stage decrement. A **driver-only/PACTL-disabled** experiment could test
this mechanism separately, but is not performed here. It changes a
second RF control (external PA output) and requires its own reviewed
one-shot dummy-load waveform and close-coupled RF receiver setup; do
not interpret a below-noise signal as proof of no internal drive.
Another path is to revisit the proven APC 80–100% envelope and exploit
it for CW and low-rate AM, while pursuing genuinely faster control
for audio-rate modulation.
