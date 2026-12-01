# TX-35 exploratory physical REG19 PA-bias step, FD6818B

2026-12-01, owner-approved qualitative dummy-load experiment; not a conducted
power calibration or spectral compliance measurement. No firmware flash.
Radio build ID 60eda3e2ee518cca, FD6818B chip 0x4829, 446.000 MHz, native
low-power TX. Both receivers were air-coupled RTL-SDRs, fixed gain.
This result is a negative feasibility result for one specific bias step
with stock APC active, not proof that every amplitude-control path fails.

## Physical runs

First temporary API3 module returned -8 because its expected PA-on REG36
word FFA2 differed from hardware. Bias not changed. Exact postflight passed.
Second temporary module read the calibrated PA-on word B4A2 (APC target
180, fixed UHF driver low byte A2), preserved it, and executed one REG19
1041 -> 1040 -> 1041 sequence (nominal 75 ms per stage, TX lease 650 ms).
Module returned 63 and reported the actual word B4A2. Measured RF duration
approximately 221 ms. No automatic retry of an ambiguous run.

Both runs removed temporary slot 30 and verified all 22 original SPI library
objects, calibration, unchanged build ID, VFOs and standby TX off.
Post-run read-only register census: chip 4829, REG19 1041, REG30 BFF1,
REG36 0022, REG37 9F1F. Bench lock released.

## Fundamental and second harmonic

Desktop raw IQ at 1.024 MS/s, LO 446.250 MHz, nominal manual gain 0 dB.
Raw SHA256 676d2f51605682fcadc6a6f668dfb1fa4eeaa68d125fd023330282086f6ec1dc.
Carrier peak near -281.375 kHz relative to receiver LO (uncalibrated).
No ADC clipping. Narrowband complex envelope from 32 ksps resampled IQ,
baseline carrier frequency fitted to phase, plateau windows inferred from
RF onset and nominal stage lengths rather than independently timestamped
register edges:

| State | RF-on-relative window | Mean amplitude (ADC units) | Relative dB | Residual phase |
|---|---|---:|---:|---:|
| Original | 14–60 ms | 2.90204 | 0 | reference |
| Reduced bias | 90–135 ms | 2.90174 | -0.00089 | +6.30 deg |
| Restored | 166–211 ms | 2.91363 | +0.03462 | +2.35 deg |

The small phase residual could include transmitter and receiver drift. The
mean amplitude difference is far smaller than receiver/ordinary carrier
variation. At 1 ms coherent-bin resolution baseline fluctuation spans
-0.123 to +0.118 dB (SD 0.052 dB); first transition search (55–90 ms)
-0.069 to +0.115 dB; second (130–170 ms) -0.083 to +0.133 dB.
Half-ms analysis similarly shows no resolvable distinctive excursion.
No meaningful envelope step or ms-scale transient. Sub-ms effects are not
excluded.

Surface receiver near 892 MHz (LO 892.200 MHz), gain 20.7 dB readback,
1.024 MS/s. Raw SHA256 aa4f0ec9a1cdad23e3343819955875665f1cd1347fb825953c47ecebf21a8b17.
In +/-120 kHz around the expected harmonic, 8 ms FFT windows during a
roughly +/-1 s search around the launch had no peak exceeding 18 dB above
the local median. Maximum 13.21 dB, comparable with noise maxima.
No clipping. Second harmonic not resolved by this receiver; no relative
harmonic-to-carrier dBc claim and no proof of harmonic absence. Third
harmonic was not captured for this run.

## Interpretation and next experiment

With factory-Low APC active, one downward bias code is ineffective for
envelope modulation. APC compensation or inherently weak bias-to-amplitude
coupling may account for this. Earlier physical APC-target experiments
reported approximately 48–91 Hz bandwidth and a severe instability knee,
so returning to broad APC target sweeps is not a priority for audio AM.

The next distinct actuator is the internal RF driver gain, REG36 low
six bits, preserving the calibrated upper byte. The current installed
module API denies direct REG36 writes, including the existing optional
REG19 guard path; it cannot be honestly tested with the unchanged module
interface. Do not reuse legacy upward-bias sweeps or claim a simulated
driver waveform is RF. This result adds no new firmware guardrail code.

## Evidence (local, not committed raw captures)

Desktop:
~/flux-bench/tx35-relative-step-20261201/run.json (first aborted step)
~/flux-bench/tx35-relative-step2-20261201/{run.json,pa_step2.c,desk.raw,relative-analysis.json}

Surface:
~/dev/rtl-lab/.local/flux-dual-rf-20261201/tx35-qualitative-step2-h2.{raw,json,analysis.json}

Related: docs/k6-tx35-rx-preflight-and-pilot-20261201.md,
docs/k6-tx-waveform-and-cw-research-20261123.md.
