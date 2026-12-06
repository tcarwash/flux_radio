# K6 GP0 microphone PGA via AIOC: actual physical RF results (Dec 5, 2026)

**Status:** Experimental single-radio Quansheng K6 B-chip, 446.000 MHz FM
on the user's confirmed dummy load. AIOC USB serial/HID/audio plus an
independent RTL-SDR. All actual TX experiments were bounded, with physical
AIOC PTT GPIO readback OFF after each session. This is not an on-air
release, verified Sotto vocoder, or codec intelligibility test.

## Firmware and rollback

- Original verified K6 MCU build: `d51e645b7196bbc0`
  (`/home/tyler/flux-bench/tx35-pa-apc-points-20261201/original-firmware-d51e645b7196bbc0.bin`).
- Experimental GP0 image: build `e966028bfd0b617e`, **111,024 bytes**,
  SHA256 `be6774aef918b9a8eeb911e685e33f5157f84b2a98af6a3dee363f1cb3bea942`.
- Experimental linked memory audit: protected RAM0 **412B free**, main stack
  **4,604B reserved**, API30 arena **12,800B**. Full linked ARM PGA,
  DMA IRQ service and raw 4096-count popcount tests passed offline
  before flashing. Native 4800bps **FSK TX**, no FSK RX service in
  this temporary firmware.
- Fresh **2 MiB SPI backup** from physical AIOC read, plus four repeated
  4 KiB sector matches, exists privately at
  `/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/spi-current-20261205.bin`;
  SHA256 `e0d6640c81d9933309c0ca2c37a3120a04f1fd2f7d0d4df2d748ddd72d81071f`.
  Factory calibration **matched** the original Dec 1 backup exactly.
- Initial AIOC bootloader flashing with ordinary 1 KiB USB writes failed
  on the first DATA frame (bootloader error response 0x03). Exact stock
  rollback succeeded when each **1,032-byte bootloader frame was split
  into 64B USB writes with 6ms pacing**, all **102/102** MCU blocks
  acknowledged. The radio booted stock firmware and was verified in RX.
  The same paced firmware writer then installed **109/109** experimental
  blocks; new build ID and full KUL2 directory/calibration were verified
  on actual physical K6. The initial direct flasher failure was due to
  the AIOC transport; don't retry unpaced writes.
- All library work used cable-only CPS KUL2 with **single-window
  115200baud** reads (not fast/pipelined). The experimental
  GP0 RAW AIR module was installed in **slot 25**, then replaced
  with PGA9 and PGA12 variants. There were 27 original KUL2 objects,
  28 after slot25 installation; none of the original logical slots
  were intentionally removed or renumbered.
- **Independent post-experiment readback:** 27/27 original KUL2 objects
  were read individually from the physical radio and compared
  byte-for-byte against the previously saved 2MiB SPI backup. All
  27 matched, not just their directory entries. The separate slot25
  PGA12 image readback SHA256 was
  `fc0d3aba8199ccc5d6304b186ee37b67b287201f8fe33ce31ab38cb641bf5cb5`.
  The calibration sector also matched again. At the final read,
  battery was **8.15V**, both VFOs were **446.000MHz** and the radio
  was idle in RX with AIOC HID PTT hardware **released**.
  Private evidence:
  `gp0-pga12-independent-library-preservation-20261205.json`.
- The original firmware and its backup are retained for recovery.
  The device presently has experimental firmware and **PGA12** module
  in slot25, not the original normal host/FSK-RX profile.

## Physical test procedure

1. Open K6 native **Catalog** locally with live virtual UI keys,
   highlight entry **11/12** (GP0 RAW AIR or GP0 PGA RAW), and capture
   the exact LCD bitmap before invoking `MENU`. The actual
   `mic_stream(op3)` GP0 path **refuses the active serial live
   module runner**; no `LiveLink.run()` was used.
2. Close serial before asserting AIOC GPIO PTT. AIOC HID has been
   physically qualified for this cable (source 0x0404). Verify
   hardware GPIO OFF, assert PTT for a bounded **19s**, then
   verify hardware GPIO OFF even on error (host SIGALRM watchdog
   **22s**; module TX lease **25s**). Independent SDR runs **29s**
   and provides CRC-validated measurements.
3. Play the **identical** 25s WAV tone at **500Hz, 48kHz, 16-bit mono,
   −12dBFS**, through the AIOC DAC/mic connection:
   SHA256 `a195c3674b9faf8fc64d8023d1d578be118159f2bb1dd6aa215effbbca76c146`.
   Source level is digital DAC full scale, **not a calibrated
   millivolt microphone-input level**. No calibrated analog signal
   generator was connected in this new test series.
4. Capture physical native 4800bps FSK in the RTL-SDR at
   **446.000 MHz**, 1,024,000 samples/sec raw, with −31,300Hz
   fine offset, decimated to 128,000 complex samples/sec.
   The module collects **4,096 popcounts of 64 PDM bits** from GP0
   over ~44ms, then transmits **86 packets** carrying 48 counts
   each (last packet shorter). **19 seconds of radio TX
   does NOT mean 19 seconds of microphone sampling**. The source
   window is ~44ms; a single 500Hz tone is not representative of
   connected speech or a long continuous voice session.
5. Strict decoder uses original RF packet CRC, token/session/ticks,
   group-count range 0..64, and sequence numbers 0..85. A local
   search over 21 baud-rate multipliers × 16 sampling phases
   recovered one additional genuine CRC-valid baseline frame,
   **not** interpolated data. Never count CRC-invalid payloads.

## Physical RF source and recovered counts

| Gain code | Raw capture CRC packets | Actual accepted raw groups | Absent packet sequences |
|---:|---:|---:|---|
| 0 baseline | **84/86** (83 first pass + seq42 recovered) | 4,000 / 4,096 | 28, 45 |
| 9 | **85/86** | 4,048 / 4,096 | 35 |
| 12 | **86/86** | **4,096 / 4,096** | none |

The strictly complete **PGA12** raw binary is privately stored as
`gp0-pga12-500hz-full-20261205-01-strict-raw-popcounts.bin`.
SHA256 `6940b627590c59a53890e1cbb086b6634419675bdc78233e0eeca0098ea81c4e`.
Original complex64 IQ recordings for all three runs remain private
and unchanged. Source index gaps in PGA0 and PGA9 were never reconstructed.

### Correcting the capture timer bias

The RF packets include a coarse firmware **100µs elapsed timer**.
PGA0 reported 440 ticks, PGA9 448, PGA12 447; naïvely interpreting
those as group-sample durations implies **93.09, 91.43, and 91.63
kgroup/s**. The software measurement is visibly sensitive to
producer start/stop/foreground latency. Fitting a known **500Hz
physical DAC tone directly in the raw group index domain** yields
much more consistent rates near **93 kgroup/s**. No raw packet
timestamps were overwritten, and these rate estimates assume the
AIOC DAC actually outputs its nominal 500Hz.

To compare PGA without giving different packet losses different
statistical weights, measure only the **3,952 original raw source
indices** present as CRC-valid groups in *all three captures*.
The tone frequency and sine/cosine phase are fitted in group-index
space (not a fixed incorrect wall-clock derived frequency).

| Metric, identical source indices | PGA0 | PGA9 | PGA12 |
|---|---:|---:|---:|
| Estimated group clock (Hz) | 92,799.98 | 92,929.15 | 93,042.13 |
| 500Hz peak amplitude (raw counts) | 0.42357 | 0.47633 | **0.58562** |
| Residual RMS (raw counts) | 1.25041 | 1.23389 | 1.25283 |
| Tone RMS / residual SNR (dB) | −12.4128 | −11.2777 | **−9.6158** |
| Tone amplitude gain vs PGA0 | — | +1.02 dB | **+2.81 dB** |
| SNR gain vs PGA0 | — | **+1.14 dB** | **+2.80 dB** |

**Interpretation:** These B-chip REG18[15:11] PGA controls are physical
and produce an audible-band measurable improvement, but PGA12 at
−12dBFS digital mic injection is **only ~2.8dB better than PGA0**,
not a high-gain cure for Sotto's noisy microphone path. Earlier
fixed-frequency fits based on the variable module timer incorrectly
suggested PGA9 was worse: that result is superseded by the calibrated
common-index table above. No statistically independent long
recordings or speech intelligibility evidence are claimed.

The module itself bounds allowed PGA codes and restores the prior
REG18 value on stop; linked ARM simulator checks verified exact
register restoration for codes 9/11/12. Physical on-air results
prove the modules completed and RF packets survived, **not**
that an independent probe of analog PGA hardware was performed.

## Replaying actual firmware Rust into 8kHz PCM (offline, no radio mutation)

The complete, CRC-verified PGA12 raw groups were replayed through
the same extracted firmware Rust `Decimator` / `dec_push` code
compiled for the host, with the previously researched fractional
weight `7500/87260`. With the experimentally estimated
~93,042 group/s input, it produces ~**7,996.97 PCM samples/s**;
352 actual signed i16 samples from 4096 groups. All paths had **zero
clipped PCM samples**.

| Rust variant | 500Hz PCM tone peak (full scale) | PCM residual RMS | Tone SNR | SNR gain |
|---|---:|---:|---:|---:|
| Original boxcar | 0.070581 | 0.039480 | 2.036 dB | — |
| FIR11 | 0.070776 | 0.030343 | 4.346 dB | **+2.310 dB** |
| FIR11-LATE | 0.070998 | 0.030421 | 4.351 dB | **+2.315 dB** |
| AA3 | 0.069942 | 0.025264 | 5.835 dB | **+3.799 dB** |

AA3 reduces measured residual noise most at **500Hz**, but older
physical AA3 runs reported a PCM queue-full failure and its response
suppresses high-frequency speech/consonant energy. Do not enable
AA3+clock correction on this K6 as a combined on-radio firmware option
without fresh ARM execution, interrupt/queue profiling and
speech-band passband tests. The Rust filter variants here are
**offline-only**, not installed. A 44ms tonal window does not validate
ongoing vocoder/codec quality or receive-side AFSK.

## Reproduce / review

- Read-only RF reanalysis:
  `tools/k6_gp0_pga_aioc_compare.py --capture 0:BASELINE.c64
  --capture 9:PGA9.c64 --capture 12:PGA12.c64 --json-out NEW.json`.
  Rescues only fully CRC-valid matching packets. No IQ synthesizing.
- Additional RF sample and clock evidence is preserved privately in
  `gp0-pga-physical-500hz-clock-calibrated-comparison-20261205.json`.
- Actual Rust filter replay summary is privately stored in
  `gp0-pga12-actual-rust-decimator-offline-20261205.json`.
- The original exact recovery images, MCU/HID install logs, SDR IQ,
  audio stimulus and library snapshot are **not committed**.
- Isolated source branch: `research/gp0-pga-compact-arena-20261205`.
  No production/main or original `research/tx35-driver-only-20261201`
  changes or push from this experiment.

## Recommended next experimental sequence

Use this PGA12 result to qualify a second physical tone at 1kHz and
2.8kHz, both at the same calibrated DAC level, checking actual voice
passband loss versus AA3/FIR11 before choosing an on-MCU filter.
Then test real spoken audio into Sotto GP0, exact 8kHz PCM clock,
producer queue/IRQ budget, and full coded FDV1 voice link with the
second K6/AIOC when available. Preserve the current 2MiB KUL2
snapshot and matching original MCU rollback before any further flash.
