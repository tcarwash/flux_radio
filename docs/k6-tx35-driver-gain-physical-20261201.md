# TX-35 FD6818B internal RF-driver one-code step: physical result

2026-12-01, owner-confirmed dummy-load bench, air-coupled desktop RTL-SDR, **real RF**.
This is qualitative comparative RF, **not** calibrated watts, harmonic certification, or evidence of audio-rate AM.

## What we changed and measured

The on-radio build at the start was 60eda3e2ee518cca (Base+Scan+Designer+Data).
An isolated, temporary cable-only Base+Data firmware build 1f9e93b4f4a90649
(SHA256 `9be924e67f390b0c904f34bf33fcdc3736ebea1e80083587f9f6dd404888bdf5`)
added only the bench opt-in for changing REG36's **stage-one internal driver gain**.

The already available API3 TX watchdog limited each run to **650 ms**.
The temporary module made a **single** 446 MHz low-power FM carrier:
PA off 20 ms, PA on 75 ms at stock driver, 75 ms at reduced driver,
75 ms at restored driver, then PA off/RX. REG36 lower byte went from
`0xA2` to `0x9A` to `0xA2`, preserving the high byte calibrated APC
setpoint (`0xB4` from the previous physical census) and PA enable.
REG19 bias was never changed; normal builds still deny generic REG36 writes.

The live module returned result **63**, `driver step completed`, and the
temporary module was removed. The desk RTL-SDR captured 9.088 seconds,
1.024 MS/s, 446.250 MHz LO, fixed manual gain 0 dB, centered around the
carrier observed near LO -281.355 kHz. Carrier duration ~226.7 ms, no ADC
clipping. The 32 ksps complex-demodulated IQ envelope gave:

| Stage (relative to detected RF onset) | Mean relative RF amplitude | Mean ADC amplitude | Residual phase |
|---|---:|---:|---:|
| Original, 14–60 ms | 0 dB | 2.98790 | reference |
| Driver reduced, 90–135 ms | **+0.00833 dB** | 2.99077 | +7.66 degrees |
| Restored, 166–211 ms | +0.01911 dB | 2.99448 | +12.26 degrees |

At 1 ms resolution, bins near the nominal step-down transition
(65–90 ms) ranged -0.207 to +0.054 dB; near restore
(140–166 ms) -0.084 to +0.099 dB. A single small excursion may include
receiver noise/timing and is not a usable fast AM result. Phase offset
shows drift across the entire keyed interval; it cannot be uniquely
attributed to the driver step.

**Result: no sustained useful RF amplitude change from this one driver
decrement while the external APC loop is operating.** Likely APC
compensation, but this does not distinguish compensation from weak
driver-stage sensitivity. It does not disprove our previous genuine,
physically demonstrated amplitude control through the **APC setpoint**;
see `docs/k6-apc-fine-hysteresis-bandwidth.md`.

No second/third harmonic capture was made during this run; do not
imply a clean spectral mask from the lack of clipping.

## Restoration and evidence

The module was removed, all 22 original user library objects matched the
pre-test 2 MiB SPI backup, and calibration matched byte-for-byte.
The original four-pack firmware was reflashed and separately verified:
build ID **60eda3e2ee518cca**, both VFOs 446 MHz FM, standby idle,
transmitter OFF, calibration unchanged, all 22 slots exact.
Bench lock released. No persistent change was left on the radio.

Local ignored evidence:
- `~/flux-bench/tx35-driver-20261201/run.json`
- `~/flux-bench/tx35-driver-20261201/desk.raw`
  SHA256 `4b99b2f084d25767a71788919637e01174525a28b30b7dd33dc9f23b88ef2d8e`
- `~/flux-bench/tx35-driver-20261201/analysis.json`
- `~/flux-bench/tx35-driver-20261201/postflight.json`
- `~/flux-bench/tx35-driver-20261201/flash-lab.log`,
  `flash-original.log`

Next discriminating experiment: **short (1–5 ms) driver pulses**, then
a separate low-power driver-only (PACTL-off) configuration to isolate
the external APC response if these demonstrate insufficient contrast.
Do not redo slow APC proof: two prior physical 80/100% envelope captures
established 24–91 Hz behavior with a severe low-end hysteresis knee.
