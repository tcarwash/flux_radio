# Flux K6 / FD6818B — modulation-vector inventory and decision register

**Research checkpoint:** November 22, 2026 Pacific (UTC Nov 23).
**Radio:** tested K6 FD6818B / BK4829-class B-chip, device ID 0x4829.
**Firmware:** controlled RAM module API (build 95d6b260d4122287).
**Purpose:** a continuously maintained, falsifiable inventory of paths
toward programmable RF modulation and ultimately arbitrary complex
RF waveforms. **This is not a claim that the list is literally every
undocumented silicon capability.** Hardware pinout and chip internals
remain only partly reverse-engineered.

This inventory should be read with
[the complete next-experiments register](k6-tx-next-experiments.md),
[arbitrary-waveform architecture](k6-arbitrary-rf-waveform-engine.md),
and [TX-15U complex-RF physical evidence](k6-tx15u-independent-phase-steering-physical-20261122.md).
Every promising route is separated into **demonstrated**, **negative**,
**unverified**, or **requires new hardware**, with real RF evidence
distinguished from synthetic/software results.

## What the hardware has actually demonstrated

| Actuator | B-chip evidence grade | Actual physical result | What it *doesn't* establish |
|---|---|---|---|
| Internal ordinary 2-FSK FIFO | **B physical positive** | Source-programmed binary RF frequency changes; known bits received ([physical IQ holdout](k6-fsk-physical-iq-holdout-20261122.md)) | Arbitrary phase accuracy or transparent unframed multilevel source |
| REG71 audio tone frequency, REG70 enable | **B physical positive** | Programmable tones through FM RF; [TX15S](k6-tx15s-distributed-pilot-carrier-physical-20261122.md) 114/114 heldout tones; [TX15U](k6-tx15u-independent-phase-steering-physical-20261122.md) deliberately chosen 6-write tone excursions generate pilot-predicted *retained complex-RF carrier-phase displacement* (four prospectively passed A/B controls/pulses) | Direct carrier phase DAC, absolute open-loop phase reset, QAM/OFDM |
| REG70 tone output enable / disable | **B physical positive** | [TX15V](k6-tx15v-gate-phase-physical-20261122.md) 2 captures: internal 1091-Hz oscillator **appears free-running** while its FM contribution is gated off; heldout recovered AUDIO-phase RMS 0.246°/0.022° | Oscillator reset, arbitrary phase state, calibrated carrier IQ EVM |
| REG70 tone gain | **B physical positive** | [TX15W](k6-tx15w-gain-physical-20261122.md): monotonic 0.714–3.428× FM-discriminator deviation versus gain24, seven gain codes, two independent captures, negligible recovered tone-phase disturbance at 85-ms dwell | RF power control, 150-symbol/s gain bandwidth, linear gain-code curve over all codes |
| Native hardware FSK deviation/gain | **B physical positive** | [archived independent RF study](k6-tx-injection-live-evidence-20261122.md): six RF capture gain codes 16–48 yield two physical mark/space peaks, separation 2.1–4.2 kHz | Coherent arbitrary phase or four-level encoding |
| REG36 APC / PA amplitude control | **B physical positive but limited** | [TX20 followups](k6-apc-fine-hysteresis-bandwidth.md): useful 80–100% RF amplitude states, severe 70–80% hysteresis/dropouts, contrast ~94–95% at 48 Hz and ~39–40% at 91 Hz | Linear arbitrary envelope DAC, high-rate quadrature amplitude control |
| TX-17C / REG38 synthesizer LO-frequency low word | **B physical negative for immediate change** | [TX17C](k6-tx17c-direct-synth-physical-20261122.md) accepted and read back +50/−50/+100 steps during constant TXON but measured only ~±5 Hz on RF instead of ±500/1000 Hz, twice | The negative applies to live writes without RXON/TXON; a re-latch or another offset register is untested |

**Direct received complex RF carrier phase** was measured for TX-15U;
**recovered FM discriminator AUDIO phase** for TX-15V and TX-15W.
These are different observables. None of the three uses an
independently programmable direct I/Q DAC.

## Independent avenues still needing tests

| Research path | Interface / opportunity | Evidence status and blocker | Next discriminating physical test |
|---|---|---|---|
| **TX-15X fast gain/deviation dynamics** | REG70 gain updated on a fixed REG71 oscillator at 50 to 150 symbols/s | TX15W proves steady 85-ms gain amplitudes and phase fidelity, **NOT update bandwidth** | Predeclare alternating gain levels with rapid write timing, independently SDR-score amplitude contrast, settling, phase and occupied spectrum, with guarded source and pilot/holdout |
| **TX-15Y source phase initialization** | Toggle independent tone generator, oscillator register write patterns, disable/enable edge, or controlled phase pilot | TX15V shows **REG70 output gating does NOT reset** oscillator; TX15U is pilot-conditional | Determine reset behavior of REG72 secondary oscillator, changes to REG71 while disabled, and whether hardware reset can leave a predictable phase without losing TX |
| **TX-15Z differential phase alphabet** | Joint REG71 frequency excursion + REG70 gain/enable for commanded phase increments | TX15U two pulse results (93.8→90.1°, 69.3→74.5°) demonstrate a particular pilot-conditioned source-predicted shift, not arbitrary target selection | Commit a lookup-based 0/90/180/270° *differential* phase target on totally new recordings with predeclared independence and spectral checks |
| **TX-16 low-frequency CTCSS/DCS** | REG07/51/related subaudio clock and deviation | Control registers documented; separate B-chip TX spectral behavior not established | Determine whether signed low-frequency / nearly-DC FM offset is programmable and gain/bypass effects, no interference with active tone source |
| **TX-17D synthesizer re-latch** | REG38/39 with explicit RXON or TXON state transitions | TX17C conclusively negative *without* re-latch | Test pre/post re-latch effect on carrier frequency and **phase reset/PLL settle time**. A retune that drops RF or unlocks PLL is not usable for coherent FM |
| **TX-19 crystal/reference trim** | REG3B/3C, frequency correction word | Older 0x4819 latch evidence; B behavior not established | Qualified RX-only reference and reversible trim, then conducted TX; don't infer rate from NOAA/noise |
| **REG40 FM deviation scalar** | General deviation setting, distinct from REG70 tone amplitude | B driver exposes REG40 role, dynamic/live effect not isolated | Fixed-tone gain/phase sweep with exact register backup and bounded synthetic/physical phase tests |
| **TX-11 native multilevel / DMR / dPMR** | Potential native 4-FSK/transparent FIFO | [B source audit](k6-tx11-multilevel-source-audit-20261122.md) identifies RX DMR features but no proven B native 4-level TX FIFO | Find writable B-chip 4-level TX source, test four actual RF frequency states, not just decoder flags |
| **TX-12 actual MICIN baseband injection** | Analog microphone path, pre-emphasis / bypass and modulation summing | [MICIN physical work](k6-micin-physical-fixture-preflight-20261122.md) and [API26 acceptance](k6-micin-api26-emulator-acceptance-20261122.md) not sufficient for independent physical source. With the shared mic/serial cable, transmitting through mic would sacrifice serial control | Electrical map MICIN bias/impedance and implement separated reversible drive with serial retained or autonomous timing; conduct strict spectral RF test |
| **TX-13 MCU PWM/external DAC to MICIN** | Use MCU PWM / external analog source | PA11 known speaker PWM path, **not proven connected to mic input**; no stock internal loopback path | Board-level continuity and reversible analog isolation. Do not count speaker audio playback as transmitted audio |
| **TX-14 TCXO or two-point reference modulation** | Modulate reference oscillator/varactor/external modem control line | External two-point-FM hardware architecture exists, not proved on K6 | Inspect actual B-chip RF board nets, oscillator and test pads with photos/continuity, then safe conducted injection |
| **TX-18 I2S/PCM/digital baseband** | Some FD-family chip modes expose digital RX audio or IF ports; possible TX route | K6 GP0/PB1 RX sampling evidence and register map; no verified B-chip TX digital baseband port or MCU-to-RF signal trace | Audit B-specific data direction, route/scope pads and prove a non-analog TX sample interface before implementing DMA |
| **TX-20B finer APC shaping** | Mixed PA gain and low-power RF levels | 80–100% amplitude contrast measured; instability/hysteresis below 80%, limited switching bandwidth | Calibrate segmented attack/release, phase kick, power and spectrum on a **new** independent conducted waveform |
| **TX-21 simultaneous polar source** | Joint native FSK / REG70 / APC with source-synchronized phase + envelope | [Offline combined workbench](k6-polar-combined-iq-offline-20261122.md) and [target verifier](k6-polar-iq-heldout-verifier-20261122.md) are **NOT physical simultaneous TX**; APC alone perturbs phase. Previous remote safety check blocked staging a joint module | Only after isolation, source hash and firmware watchdog test: real simultaneous RF IQ capture with precommitted target/pilot, independent heldout **complex EVM**, spectrum and recovery |
| **TX-22 backend API** | Fully modular mapping from target IQ to constraints of several hardware actuators | Software architecture; no direct arbitrary-IQ hardware | Keep a capability-based backend interface and separate compile-time / runtime gates; never map synthetic waveform fidelity to unsupported RF claims |
| **TX-23 external IQ daughterboard / SDR transverter** | Real analog baseband I/Q, IQ modulator, or RF transverter output | **Requires hardware**; likely best option if true arbitrary QAM/SSB/OFDM is mandatory | Map safe board interface, reference/sync, filtering and power levels; design independent spectrum and phase-calibrated I/Q tests |

## Practical priorities and falsification gates

**Priority 1 — unlock useful constant-envelope modulation:** TX-15X
fast REG70 gain update; TX-15Z differential phase target;
investigate the secondary REG72 oscillator and gain/state combination.
A true 4-phase differential alphabet with controlled occupied spectrum
would be an exciting capability even without direct IQ DAC.

**Priority 2 — independent hardware routes:** TX-17D re-latch
(non-continuous behavior likely), REG40, TX-16 CTCSS,
TX-11 B-chip native 4-level transmit. These should have bounded
single-register hypotheses, positive and negative controls,
and *RF IQ measurement*, not readback-only conclusions.

**Priority 3 — analog/polar alternatives:** TX-20 measured APC
with spectral qualification, TX-21 simultaneous polar RF,
TX-12/13 isolated analog MICIN coupling. This is higher risk and
needs electrical proof first. **Preserve serial control**:
a mic connector sharing serial cannot be treated as a simultaneous
serial and microphone input without demonstrated isolation.

**Priority 4 — true I/Q endpoint:** TX-18 real B-chip digital TX
port or TX-23 external coherent daughterboard. Firmware-only
arbitrary QAM/OFDM should remain **unproven and low confidence** until
a credible physical sample path is found.

### Evidence protocol for every additional experiment

1. Commit source, exact compiled hashes, fixed RF source program,
   control or matched negative, deterministic SDR scorer and
   stop/restore test **before** first related physical emission.
2. Keep a rated operator-confirmed dummy load, idle channel/SDR
   preflight, short independent firmware TX lease, exact B-chip
   ID/firmware identity, source register snapshot and signed
   SPI slot backup. Any flash reset is a **separate recovery
   operation** with verified pristine baseline.
3. Test PA-off or RX-only first where meaningful; PA-off is
   *not* equivalent to zero RF emission. Never invent an RF
   spectrum or timing measurement based solely on SPI readback.
4. Save original complex IQ, metadata, SHA256, per-register
   schedule, TX completion/error, RX oscillator calibration
   limits, restoration receipt and exact automated scorer version.
5. Declare training-only pilot sets and heldout regions before
   the test; report failures/inconclusive outcomes and
   post-hoc model changes separately. No discarding terminal
   PA dekeying artifacts unless a guard was predeclared.
6. For any claim of **arbitrary RF-IQ**, require target complex
   signal sourced independently from hardware RF IQ,
   calibrated complex EVM with a truly untouched holdout,
   occupied spectrum, duty/power envelope, carrier
   phase tracking and modulation/clock bandwidth.
   Source audio-phase fidelity alone does not qualify.

## Current finding and limitation

**Strong positive:** the tested K6's B chip has at least
three serial-accessible constant-envelope FM tone actuators:
**frequency (REG71), output enable (REG70), and
deviation magnitude (REG70 gain)**, all with measured
phase-related properties. TX-15U has gone beyond tones
and demonstrated prospective pilot-conditional *actual
carrier phase steering*.

**Strong negative:** direct active-TX REG38 low-word
frequency writes, with no state re-latch, have no
corresponding RF shift even though readback succeeds.

**Still unproven:** an absolute open-loop source phase
reset, symbol-rate gain control beyond 85-ms plateaus,
simultaneous polar emission, unrestricted direct I/Q DAC,
and general arbitrary high-fidelity RF waveform synthesis.

The physical test bench is not a production transmitter:
spectrum, RF power measurement, regulatory suitability
and interoperability are all separate acceptance tasks.
