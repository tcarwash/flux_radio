# Flux 70 cm physical RF/receiver checkpoint — 2026-11-21

Branch: `research/70cm-rf-bench`, isolated checkout
`/storage5/dev/flux-70cm-rf-bench`. Parent
`research/mobilinkd-bypass-audit` at `bd4da8d`.

## Scope and safety boundary

- **One** short 433.500 MHz **normal FM** transmit via existing Flux
  token-bound live PTT. Nominal 150-ms host PTT hold with built-in
  800-ms firmware lease; no repeats, no custom modulation.
- Concurrent RTL2838/R820T 1.024 MS/s I/Q at 433.750 MHz, fixed tuner
  gain 0 dB; 4.5-s recording. Avoids SDR DC spur on nominal carrier.
- Active VFO A **simplex** (stored VFO record DTMF freq_dir=0,
  CRC-verified from the existing 2-MiB SPI backup). The same record
  reports **High** power, **not** a low-power lab setting. Active VFO B
  was a memory and intentionally left untouched.
- The existing physical setup previously produced antenna-to-antenna
  SDR captures, but RF load, connector integrity, effective radiated
  power, and SWR **could not be verified remotely**. The test is not
  a substitute for a rated 50-ohm bench fixture and calibrated coupler.
- No firmware flash, SPI change, calibration write, new module install,
  register-bypass experiment, MICIN source connection or 4-FSK transmit.
  The existing API-25 firmware is still active. The experimental API-26
  image remains unflashed.
- The receive-only survey used the preexisting uncommitted script in
  `research/gp0-live` **without modifying that checkout**. These
  experiments and artifacts are separate from its owner’s work.

## Pre-TX SDR and VFO checks

`/tmp/flux-70cm-bench-20261121/rtl-baseline-433750000-g0.npy`
received 3 seconds of background at 433.750 MHz (gain 0). The previously
observed K6 433.500-MHz burst had appeared near -280.375 kHz relative
to that center, and the ±12-kHz neighborhood had only ~0.59–0.72 dB
peak above nearby spectral flanks at this instant.

The VFO wear-levelled record was located by scanning sector 0x8000
in the external SPI backup and verifying CRC16/XMODEM, rather than
assuming a raw sector offset. Last VFO A saved 146.560 MHz simplex,
600-kHz offset field unused, TX power byte 2 (High).
Current live CAT status independently confirmed VFO A 146.560 FM
not memory, power-save disabled, idle RX and battery above 7 V.
The live tune method is volatile and refreshes the simplex TX setting,
but no calibrated RF frequency readback was available.

## One 433.500 MHz FM burst

Stored IQ:
`/tmp/flux-70cm-bench-20261121/rtl-single-ptt-433500000.npy`

Offline-recovered report:
`/tmp/flux-70cm-bench-20261121/rtl-single-ptt-433500000-recovered.json`

| Measurement | Result |
|---|---:|
| Requested PTT hold | 150 ms |
| Received RF burst (above baseline) | ~408 ms, 0.200–0.608 s |
| SDR center | 433.750000 MHz |
| RF peak measured relative to SDR LO | -280,375 Hz |
| Uncalibrated RF frequency indicated | 433.469625 MHz |
| Difference from requested 433.500 MHz | -30,375 Hz |
| Strongest FFT-bin rise vs pre-burst | +54.74 dB |
| Relative integrated signal-band power rise | +45.15 dB |
| RTL-SDR ADC clipping | 0 |
| Returned to original VFO | 146.560 MHz, FM, idle RX |

**Do not interpret the uncalibrated frequency as the radio's absolute
transmission error**, or relative dB as dBm/watts. This is the
radio+SDR measurement-chain offset, not a spectrum-mask measurement.
The reported signal was detected by the same RTL-SDR in previous
Nov 19 UHF FSK tests at a -280.375-kHz offset from a 433.750-MHz
center; that independent historical result strengthens consistency.

The single-shot script initially saved the raw IQ and restored
VFO A, then encountered a NumPy boolean JSON serialization error
while assembling the summary. **No second RF attempt was made**.
The error was fixed (explicit Python bool conversion) and the
saved IQ was decoded offline into the recovered JSON record.
Regression test asserts the synthetic detector output is JSON
serializable, and the script refuses to overwrite raw captures.

## Identified 55.1-Hz FM shutdown tail on 70 cm

The saved I/Q was mixed to the measured RF carrier center,
decimated to 16 kHz and phase-differenced to obtain instantaneous FM
frequency deviation. A short early carrier window (0.235–0.310 s)
had roughly 130 Hz broadband FM deviation RMS, with tiny energy at
55 Hz in the short Welch window. The late window (0.373–0.563 s)
had ~438 Hz RMS and a very strong **~53–58 Hz** peak, consistent
with the FD6818B driver's **55.1-Hz tail-elimination tone**.

The ordinary FM shutdown takes a 300-ms
`Radio::end_tx()` tail hold (see preceding 2-m checkpoint). The
~408-ms 70-cm active interval for a 150-ms host hold is consistent
with that behavior, allowing for serial timing and FFT windowing.
This is additional measured evidence that **packet/digital send
must bypass voice roger/tail logic** for low-latency turnaround.

## Cross-band frequency-reference lead

| Nominal K6 transmit center | Measured radio+SDR offset | Parts per million |
|---:|---:|---:|
| 146.560 MHz, prior 2-m test | -10,125 Hz | -69.08 ppm |
| 433.500 MHz, this 70-cm test | -30,375 Hz | -70.07 ppm |

A simple two-point fit gives an approximately -70.57-ppm slope with
a +218-Hz intercept. Both measurements used the same USB RTL-SDR
family and radio, so these offsets could come from the SDR clock,
K6 crystal, frequency synthesizer calibration, or a combination.
**No independent calibrated frequency reference has yet been
recorded**, so do not adjust K6 transmit calibration based on this.

## Receive-only 70 cm surveys

### RTL-SDR survey of 446 MHz

Ran the existing RX-only
`/storage5/dev/flux-gp0-live/tools/k6_70cm_survey.py` unmodified:
24 snapshots, 0.128 s each, 0.2-s spacing, 446.200-MHz SDR center.
Output:
`/tmp/flux-70cm-bench-20261121/446mhz-survey.json`

| Observed RF channel | Median relative channel energy | Max |
|---|---:|---:|
| 446.075 MHz | -0.05 dB | +0.36 dB |
| 446.125 MHz | +0.10 dB | +0.32 dB |
| 446.150 MHz | +0.15 dB | +0.43 dB |
| 446.175 MHz | +0.15 dB | +0.47 dB |

The RTL driver emitted **one "PLL not locked!" warning**
while retuning to 446.200 MHz. The survey is only indicative; it
does not establish stable tuning, calibrated sensitivity, or vacant
channels for TX. Separate 433.5/433.75-MHz receive-only baselines
showed no strong local-carrier activity at their capture instants.

### K6 CAT receiver survey

`tools/k6_70cm_live_rx_survey.py` uses only `status()`
and `tune()` from the existing live API; no TX/flash/low-level RF
writes. Original VFO is always restored even on a scan error.

File:
`/tmp/flux-70cm-bench-20261121/radio-70cm-rx-survey.json`

| Frequency | Three reported RSSI readings | Squelch |
|---|---|---|
| 433.500 MHz | -97, -98, -96 dBm | closed |
| 440.850 MHz | -95, -97, -94 dBm | closed |
| 446.075 MHz | -96, -91, -99 dBm | closed |
| 446.125 MHz | -90, -99, -98 dBm | closed |
| 446.150 MHz | -95, -100, -100 dBm | closed |
| 446.175 MHz | -100, -98, -93 dBm | closed |

Three short samples per frequency are neither a spectral noise
floor measurement nor an occupancy guarantee; RSSI and squelch
are those of the K6 in the active FM receive configuration.

## What is proven / what is not

**Proven on physical radio:** non-rebooting high-level serial tune
between bands; one short native FM UHF PTT; normal 300-ms tail
observed on 70 cm; RTL-SDR receive of matching carrier and tail
FM; independent live RX/no-TX check and restoration; 70-cm
receive-only K6 and RTL surveys.

**Not proven:** proper low-power conducted UHF hardware fixture,
absolute deviation, actual oscillator error source, spectral
purity, sensitivity/occupancy compliance, M17/4FSK MICIN path,
voice-filter bypass TX, BER, or fastest possible hardware de-key.

Recommended next step is a dedicated fast digital TX-off path,
tested in emulator first with 70-cm capture after an isolated
firmware validation. A calibrated 50-ohm load/coupler and
microphone isolation fixture remain required before direct 4-FSK
bench work. Avoid chasing K6 frequency calibration until a known
external frequency reference is available.

## Source and tests

- `tools/k6_sdr_ptt_70cm.py`: one-shot, guarded normal UHF FM PTT,
  concurrent IQ collection and guaranteed best-effort VFO restore
- `tools/k6_70cm_live_rx_survey.py`: receive-only six-frequency
  CAT status sweep, with restoration on errors
- `tests/test_k6_70cm_rf_bench.py`: offline synthetic carrier and
  noise detection; JSON encoder regression; normal and failed
  RX survey restoration
- `tests/test_k6_sdr_burst_analyze.py`: previously existing
  synthetic detection tests

Final on-radio status: VFO A 146.560 MHz FM, VFO B 147.180
MHz memory, standby RX, transmitting false, about 7.39 V.
