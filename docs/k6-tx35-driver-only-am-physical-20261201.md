# TX-35: physical FD6818B driver-only amplitude modulation

**December 1, 2026 | FD6818B ID 0x4829 | 446.000 MHz | real RF dummy-load bench**

The normal external PA power-control path (`REG36[7]`, PACTL) was
**disabled** while the BK4829/FD6818B internal RF driver stage-one
gain alternated between register low-byte codes `0x22` and `0x1A`.
The chip remained in TX state during the steps. **The actual received
carrier changed in amplitude on command.** This is a separate, physically
proven actuator from our existing TX-20 **closed-loop APC-setpoint**
modulation. Earlier PACTL-on driver-gain experiments had essentially no
measurable sustained amplitude response.

The work establishes an RFIC-only/carrier-leakage *amplitude actuator*,
not a useful-power, spectrally qualified open-loop AM transmitter or a
full polar-SSB transmitter. With PACTL=0, the external PA's control
output is off, but the observable weak carrier could couple through
leakage paths. An air-coupled receiver cannot identify its physical path.

## Hardware, controls, and signal quality

One Quansheng K6 FD6818B, the existing dummy load and desktop RTL-SDR
R820T, 1.024 MS/s, LO 446.250 MHz, fixed 20.7 dB requested tuner gain.
No hardware changes, no production RF features enabled. One 650 ms
independently watchdog-limited TX lease per physical run. Host opt-in
`K6_PA_BIAS_BENCH=1` on isolated temporary Base+Data firmware
`f9d1a15786be045c` allowed only a single downward internal driver
step, either in the already tested closed-loop pair or **with PACTL
fully off** `REG36=0x0022 ↔ 0x001A` (low-byte change; no bias or APC
target changes). The normal four-pack host denies REG36 writes.

The C module first commanded PA off, then briefly PA on to create a
strong reference carrier, then PA off again for *every* internal
driver-gain step. All writes and readbacks passed. At 20.7 dB tuner
gain, unkeyed-channel spectral candidates near expected carrier were
roughly 8 dB above local median noise. PA-on reference peak was ~77 dB
and PACTL-off peaks were ~36–40 dB above that noise, so the RFIC-only
signal was clearly visible in the narrow spectral band. At the fixed
SDR gain, matched carrier amplitude was 64.516 reference and ~0.418
PA-off, a **-43.78 dB received amplitude difference**, not a
calibrated transmitter output-power or radiated leakage measurement.
ADC extreme sample fraction was zero in both runs.

## Physical test 1: four 30-ms down/restore pairs

C source: `c/k6/mod/tx35_driver_only_bench.c`.
Physical result code **44** (`driver only 4x30ms complete`).
With the external PA output disabled, each gain reduction showed a
repeatable drop in received carrier amplitude. Before/after plateaus
were compared in stable windows inside each nominal 30-ms stage.

| Pair | Coherent RF amplitude reduction | Independently noise-subtracted RF power reduction |
|---:|---:|---:|
| 1 | -0.644 dB | -0.587 dB |
| 2 | -0.734 dB | -0.718 dB |
| 3 | -0.970 dB | -0.874 dB |
| 4 | -0.939 dB | -0.916 dB |

Mean coherent reduction **-0.822 dB**, across one TX burst. Because
there was a gradual received amplitude trend, these adjacent-pair
values should be treated as relative comparisons, not a calibrated
transfer function. The RF reduction consistently reversed after
returning to `0x22`, even though the overall carrier amplitude drifted
downward through the burst. This corroborates genuine RF amplitude
rather than a purely narrowband demodulation artifact.

Evidence (locally retained, ignored by Git):
`~/flux-bench/tx35-driver-only-20261201/{run.json,desk.raw,matched-analysis-initial.json,matched.log,postflight.json}`.
Raw IQ SHA256:
`2d07ed8d759c11457e13b472b0f070263c507ef5661360eed91b66583f4fe2a6`.

## Physical test 2: 5/2/1 ms driver-only pulse-rate experiment

C source: `c/k6/mod/tx35_driver_only_rates_bench.c`.
Physical result code **72** (`driver only rates complete`), 36 verified
pulse pairs (8 at 5 ms, 12 at 2 ms, 16 at 1 ms) with PACTL off.
The actual rate was slower than the nominal dwell due to module,
SPI, and callback timing overhead. A 0.25 ms coherent IQ amplitude
trace was fitted to each programmed group's expected repetition band,
with local drift terms and different plausible segment windows.

| Nominal half-period | Observed envelope frequency | Fitted sinusoidal envelope amplitude / carrier mean | Sine-equivalent p-p (not waveform peak-to-peak) |
|---|---:|---:|---:|
| 5 ms | ~85 Hz | 6.59% | ~1.15 dB |
| 2 ms | ~180 Hz | 4.69% | ~0.82 dB |
| 1 ms | ~287 Hz | 5.20% | ~0.90 dB |

Values are first-harmonic sinusoidal fits of the **received envelope
of a square-wave control sequence**. They are not transmitter
modulation indices or calibrated RF modulation bandwidth.
The 5/2/1 ms fit magnitude remained similar under modest changes in
window boundaries. In a later, nominally carrier-only tail, matched
frequency fits were approximately 3.07%, 1.34%, 1.03% respectively;
the larger pulse-group fits represent a measurable synchronized AM
component. Frequency was freely optimized in bounded expected ranges,
which can bias noise amplitudes upward. Real register-edge times were
not directly measured, so these are **approximate effective frequencies**.

Fitted phase components at the same rates were ~0.53°, 0.39°, 1.11°,
against residual phase scatter ~4–5° and comparable spurious tail
fits. **No resolved, independently repeatable AM–PM coupling** was
established. No harmonics or wider adjacent-channel emission-mask
measurement was made. The carrier itself was narrowly visible in the
frequency domain; RF phase noise/spurs remain unqualified.

Evidence (locally retained, ignored by Git):
`~/flux-bench/tx35-driver-only-rates-20261201/{run.json,desk.raw,rate-analysis.json,am-pm-analysis.json,rate-window-scan.log,postflight.json}`.
Raw IQ SHA256:
`84609b50498d4c9ca0515984274cea04da761229935fef225e847086a1bd49a5`.

## Verification and restoration

Both physical sessions completed their own one-shot test and independently
reflashed the original production four-pack firmware, build
`60eda3e2ee518cca`, SHA256
`abcdb1b12463fcfe7d15986bf0406b3a4906ff4fdf5ba1e6961a36f02cc50215`.
After each run: temporary slot 30 removed, original **22 objects** exact,
calibration exact, VFO-A/B 446.000 MHz FM unchanged, standby idle,
TX **OFF**, read-only chip census REG19=1041, REG30=BFF1,
REG36=0022, REG37=9F1F. Bench lock released. Only the isolated
research branch contains changed host logic; ordinary production
firmware is unaffected.

## Implications and next work

- The internal gain-control path is effective when the external PACTL
  output is off, while the same one-step change with PACTL on and
  factory-Low APC showed no useful RF AM response. This favors
  **external PA/APC regulation and/or saturation masking driver gain**,
  not a broken or ignored driver register.
- The observed output is roughly **44 dB below the reference in received
  amplitude** and should not be advertised as usable QRP power. Establish
  actual output vs no-PA leakage path and a controllable intermediate
  operating point before incorporating external PA output.
- The existing firmware module/SPI path only achieved ~287 Hz envelope
  repetition from a nominal 1-ms half-period. The RFIC `fd6818b.rs`
  `write_reg` path **bit-bangs its three-wire bus through GPIO delays**;
  the Sotto `apply-sotto-fast-spi.py` optimization accelerates **NOR
  flash reads only**, not RFIC register writes. TX-28 fast RFIC SPI
  remains a research proposal, not an existing host feature. A distinct
  fast RFIC-write service and bounded firmware-native envelope scheduler
  are needed before claiming ~3-kHz audio AM. The observed rate
  response is not a measured audio-band cutoff.
- Continue with spectral sidebands, RF harmonic and phase quality before
  any on-air or default-enabled analog AM/SSB mode. All experiments were
  performed on the dummy load, not qualified transmit service.
