# AIOC-fed physical GP0 microphone sweep (December 5, 2026)

**Scope:** Research branch only, K6 B-chip on user's previously confirmed dummy load,
446.000 MHz, experimental MCU build `e966028bfd0b617e`, slot25 module
`GP0 PGA RAW` code 12, AIOC serial `e6af84bd`, separate RTL-SDR. All RF runs
used native FSK for **raw microphone measurement data**, not Sotto voice.
No firmware or module swap occurred during this sweep. AIOC HID physical PTT
was verified off after each run and again after the final run. No production
Sotto DSP change or on-air voice qualification is claimed.

## Improvement in test machinery

- `tools/k6_aioc_gp0_sweep.py` generates immutable deterministic 48kHz,
  signed 16-bit mono AIOC stimulus WAVs with 20ms fade; accepts 100..3500Hz,
  -48..-3dBFS, or silence. `--execute --dummy-load-confirmed` is necessary
  for *each* bounded PTT run. The dry-run WAV can be reused only if its bytes
  match exactly. Refuses reused RF tag/evidence markers. Results stay private.
- `k6_gp0_pga_one_radio_smoke.py` now binds playback to the ALSA card of the
  *same physical USB device* as the exact AIOC CDC serial port. A second AIOC
  or ALSA card renumbering cannot silently redirect audio. The established
  19s PTT, 22s watchdog, boot build, module readback, catalog pixel, SDR
  receiver, SPI backup and GPIO OFF checks remain active.
- Offline global raw-domain sinusoidal clock estimation replaces a local-only
  frequency optimizer. The residual-vs-clock fit has multiple local minima
  at 2.8kHz over ~44ms. The old fit falsely returned a 91.1kHz group clock
  and -23.5dB raw SNR; a 601-point global search with local refinement
  correctly finds ~92.887kHz and -8.42dB. Old error evidence is retained,
  corrected evidence is in `*-global-fit.json` (private). No missing packets
  are interpolated or filled.
- The new RF energy timeline is separate from CRC validation, and marks an
  early end of carrier instead of blaming packet decoding.

## Physical raw PGA12 measurements

All digital levels are relative to the **AIOC DAC full scale**, not calibrated
volts at the radio microphone pin. ALSA `AIOC Audio Out Volume` was already
at 0dB/max. Original complex64 IQ, deterministic audio WAVs, full logs, and
JSON reports are kept under private
`/home/tyler/flux-bench/sotto-aioc-20261205/backup-before-pga/`.

| Audio injected | CRC frames | Genuine popcount groups | Tone peak (counts) | Residual RMS (counts) | Raw sine SNR | RF window |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 500Hz, -12dBFS | 86/86 | 4096 | 0.5825 | 1.2550 | -9.68dB | Earlier physical baseline |
| 1000Hz, -12dBFS | **86/86** | 4096 | **0.675344** | **1.257325** | **-8.4088dB** | Normal, through second 17 |
| 2800Hz, -12dBFS | 85/86 | 4048 | **0.672321** | **1.253809** | **-8.4234dB** | Normal, through second 16 |
| 1000Hz, -6dBFS | 85/86 | 4048 | **1.293673** | **1.263943** | **-2.8084dB** | Normal, through second 17 |
| 1000Hz, -3dBFS | **46/86** | **2208** | 1.851215 | 1.308510 | +0.0033dB | **Early RF termination, second 10** |

The -12dBFS 500Hz entry is the earlier full PGA12 result using all 4096
indices (not the separate common-index PGA comparison). Other results are
new December 5 physical RF recordings. Only CRC-valid bytes are analyzed;
rows do not pretend gaps were transmitted or received. The incomplete -3dBFS
run still carries a valid **2208-sample** early-capture measurement, but is
not a qualified 86-packet run. The original SDR IQ shows its carrier stopped
around 10 seconds even though the host maintained a 19-second HID PTT hold;
it is NOT a decoder-only failure. Root cause of the early module exit is not
known and must be diagnosed separately before another full-duration sweep.
The radio and AIOC were both verified no longer transmitting afterward.

From -12 to -6dBFS at 1kHz, fitted tone grows by ~5.65dB for 6dB more
input, with nearly unchanged noise. At -3dBFS the early **valid portion**
has ~8.76dB more tone than -12dBFS, close to the 9dB commanded gain.
This suggests substantial remaining input headroom for the AIOC stimulus.
No 0/64 raw-group endpoint saturation was seen, but absence of endpoint hits
alone does **not** prove the whole analog path is free of compression or
harmonic distortion. The ADC's absolute voltage/linearity is uncalibrated.

Crucially, measured 1kHz and 2.8kHz tones have essentially identical raw
amplitude and SNR when the *correct group clock* is fitted, confirming
there is no strong upper-voice-band loss in this physical GP0 input capture.

## Replaying physical captures through actual firmware Rust

`tools/k6_aioc_gp0_rust_replay.py` compiles the extracted firmware Rust
`Decimator` and `dec_push` into temporary host binaries. It uses the **2656
consecutive CRC-valid raw source indices 1440..4095 common to both** the
1kHz and 2.8kHz capture. The absent seq29 in 2.8kHz was neither reconstructed
nor crossed with decoder state. It compares legacy, AA3, FIR11 and smaller
experimental FIRs at the tone-derived group rate with the 7500/87260 rate
weight. This is **offline-only**; source never flashed and no ISR or audio
queue was run on physical K6.

| Filter | 1kHz PCM SNR | Delta vs legacy | 2.8kHz PCM SNR | 2.8kHz tone loss vs legacy |
| --- | ---: | ---: | ---: | ---: |
| Legacy decimator | 2.30dB | — | **1.89dB** | — |
| AA3 | **4.77dB** | +2.47dB | **-0.46dB** | **-4.88dB** |
| FIR11 | 3.95dB | +1.65dB | 1.17dB | -1.98dB |
| FIR3 triangle | 2.67dB | +0.37dB | 1.66dB | **-0.38dB** |
| FIR5 box | 3.00dB | +0.70dB | 1.29dB | -0.85dB |
| FIR7 box, late | 3.32dB | +1.02dB | 1.16dB | -1.19dB |

The apparent 1kHz benefit of AA3 is **not** a speech-quality win. AA3 loses
nearly 5dB at 2.8kHz and previously had a live PCM queue-full regression;
FIR11 also trades away upper voice-band detail. No filter is enabled in
production based on this offline snapshot. Speech recordings, active codec
and RF intelligibility are still needed.

## Suggested next iteration

1. **Keep PGA12 as the best hardware-measured gain candidate**, but treat
   -6dBFS as a demonstrated, less aggressive *AIOC synthetic test level*;
   these are not calibrated settings for a human microphone.
2. Diagnose why the final -3dBFS module run dropped RF midway: capture
   module error cause and continuously verify HID source/press state. Avoid
   calling the 46-frame test a complete RF transmission.
3. Preserve 2.8kHz consonant-band response. Test real speech on a **continuous
   GP0 8kHz PCM** path and then native Sotto encoding/decoding with the second
   AIOC/K6. Do not enable AA3 plus the group-clock correction on physical
   hardware without linked ARM ISR/queue timing and speech-band verification.
4. Consider short, *summary-only* RF measurement module (rather than sending
   all 4096 raw groups) for much faster level sweeps. A serial-return mailbox
   after mic-route teardown would be even faster if separately qualified.

## Regression gates

`pytest -q tests/test_k6_aioc_gp0_sweep.py tests/test_k6_gp0_pga_aioc_compare.py tests/test_k6_gp0_pga_vfo446.py`

21 passing host-only tests before document commit. Radio calibration, stock
firmware recovery image, original 27 packed library objects and raw IQ files
are preserved independently; this commit contains only source/tests/docs.

## Staged live Sotto PGA experiment (compiled, NOT flashed)

The live C module `c/k6/mod/sotto_gp0_irq_tx.c` now offers
`SOTTO_GP0_PGA_CODE=12` as a **build-time opt-in**, defaulting to 0 (the
unchanged `mic_stream(7,0,0)` path). A nonzero code requires host capability
`mic_stream(11,0,0)==0x4750` before touching the RFIC route, and uses the
existing host's exact `REG18` save/readback/restore on stop/error. Codes above
12 or outside 8..12 are compile-time rejected.

`tools/k6_sotto_module.py --host-resources --gp0-irq-tx --gp0-pga-code 12`
**fails closed** due to memory headroom. Real compiled module sizes:

| Module build | Bytes | Scratch available (14976B arena) | Required | Margin |
| --- | ---: | ---: | ---: | ---: |
| Normal GP0 TX, original gain | 9784 | 4128 | 4080 | +48 |
| GP0 TX, PGA12 without memory optimization | 9860 | 4052 | 4080 | **-28, rejected** |
| GP0 TX, PGA12 + previously verified 196B RAM micro reduction | **9836** | **4076** | **3884** | **+192** |

The size-qualified research bundle requires **14976 bytes** of module arena;
the currently installed physical test firmware has **12800 bytes**, so
**it must not be installed on this K6 yet**. The true continuous GP0 queue,
interrupt, module host and on-air decode paths have NOT been qualified with
this combination. No firmware/image/library mutation occurred. Additional
host-only source/build tests enforce the default-off and scratch constraints.
