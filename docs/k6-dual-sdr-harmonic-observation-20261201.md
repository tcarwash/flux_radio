# Two-SDR harmonic observation: 446 MHz FM reference

**Date:** 2026-12-01. **Physical bench:** K6 at tyler-ldesktop
into the operator-confirmed dummy load; desk RTL-SDR approximately 2 ft away
monitoring the **446 MHz fundamental**, and tyler-surface RTL-SDR
approximately 200 ft away tuned to suspected harmonics. This is a
receiver-based *mode-development diagnostic*, **not** a calibrated RF power,
harmonic suppression, EIRP, antenna leakage or regulatory compliance test.

## Observations

The installed full-feature image was **60eda3e2ee518cca**, retained without
flashing. Three separate ~0.35-second requested, low-power FM PTT reference
pulses were successfully transmitted with automatic dekey; live serial
showed standby idle and TX off afterward. For every harmonic trial the
surface capture was already running when the PTT request was made.
The desk SDR simultaneously captured the fundamental, with no ADC clipping.
The surface gain was manual (AGC off), and raw 8-bit interleaved IQ was
stored with a SHA256 fingerprint. Both receivers were released at the end.

| Surface SDR RF tuning | Gain | Result correlated with FM TX |
| --- | --- | --- |
| 892.200 MHz (2nd harmonic), first 0 dB capture | 0 dB | No clear candidate at this gain |
| 892.200 MHz, repeated | 20.7 dB | **891.951594 MHz**; average narrowband on/off increase **12.39 dB** |
| 892.270 MHz, independent retune (+70 kHz) | 20.7 dB | **891.951406 MHz**; on/off increase **12.96 dB** |
| 1338.200 MHz (3rd harmonic) | 20.7 dB | No repeatable TX-correlated line; largest narrowband on/off candidate **3.87 dB** |

The two second-harmonic candidate frequencies differ by only 188 Hz
despite a **70,000 Hz change in receiver LO tune**. The candidate appeared
in consecutive 100-ms analysis slices during keyed FM TX, but not in the
pre/post baselines. The candidate gain figures compare the *same FFT bin*
against its receiver-off background. They are **not dBc** or absolute
received-power measurements.

A separate synchronized surface SDR recording of the **fundamental**
located the transmitter at an uncalibrated receiver-indicated
**445,975,687 Hz**. Twice that is **891,951,374 Hz**, just **220 Hz** below
the 892.200-MHz-tuning candidate and **32 Hz** below the retuned candidate.
The fundamental and second-harmonic apparent errors imply nearly the
same receiver clock offset, approximately **-54.5 ppm** and **-54.3 ppm**.
This is useful corroboration of a second-harmonic RF-frequency component.

The third-harmonic search covered the predicted surface indication near
**1,337,927,061 Hz** (3 × the observed fundamental), with no identifiable
correlated peak at 20.7-dB manual tuner gain. This negative result is
sensitivity-limited: the surface SDR antenna is not characterized at
892/1338 MHz, and no calibrated conducted power, absolute noise floor or
front-end rejection was measured.

**Important attribution limit:** RF at 446 MHz entering the RTL-SDR's
nonlinear front end can itself create a response at 892 MHz, even when the
radio's conducted output contains less harmonic energy. The independent
LO retune rules out one common *fixed-IF spur* explanation; it does **not**
eliminate receiver-generated intermodulation or harmonics. The next
discriminator is a 446-MHz notch / 892-MHz passband ahead of the SDR, a
different receiver chain, or conducted RF analysis through a verified
coupler/attenuator. Do not infer transmitter spectral compliance from
these captures.

## Reproducibility and stored evidence

Immutable raw captures, SHA256 metadata, synchronized desktop TX
preflights/acks, and analysis reports are retained on tyler-ldesktop under:

    ~/flux-bench/analog-cw-rf-preflight-20261201/harmonics-20261201/

Specific paired files (for example) are
**surface-h2-gain200.raw**, **surface-h2-gain200.json**,
**desktop-fm-h2-gain200-pulse.json**, and
**surface-h2-gain200-narrow.json**; the retuned pair uses
**h2-retune200**, and the third harmonic uses **h3-gain200**.
The associated desk fundamental captures are
**desktop-fm-h2-gain200.npy**, etc.

Original raw surface captures are also retained on tyler-surface under

    ~/dev/rtl-lab/.local/flux-dual-rf-20261201/

The surface capture program is **capture_harmonic.py** in that directory;
the desktop coordination script is **run_harmonic_gain200.py** in the
bench subdirectory. It obtains surface SDR receive arming over SSH
**before** starting the bounded PTT script, checks overlap of both
timestamps, copies data with SHA256 verification, and expects callers to
hold the existing desktop bench and SDR advisory locks. These programs
never touch module SPI or flash. The operator's original SPI contents
were previously backed up at

    ~/flux-bench/analog-cw-rf-preflight-20261201/spi-before.bin

No SPI changes were made during the harmonic measurements.

The checked-in **offline** analyzer can reproduce the more sensitive
fundamental-referenced line detector (requires Python numpy):

~~~sh
B="$HOME/flux-bench/analog-cw-rf-preflight-20261201/harmonics-20261201"
python3 tools/k6_harmonic_rxtx_compare.py \
  --iq "$B/surface-h2-gain200.raw" \
  --meta "$B/surface-h2-gain200.json" \
  --tx "$B/desktop-fm-h2-gain200-pulse.json" \
  --harmonic 2 --observed-fundamental-hz 445975687
~~~

For the retune, use **h2-retune200** in both names; for third-harmonic,
use **h3-gain200**, **--harmonic 3**, and the same observed fundamental
reference. The analyzer verifies the raw capture SHA256 and ensures TX
occurred within the SDR capture window. Its positive flag means a
**time-correlated receive candidate**, *not* proof that the product
originated in the transmitter.

An earlier broad 100-ms spectrum peak detector classified the 892-MHz
candidate as negative because it compared median *maximum peaks across a
170-kHz search band* instead of tracking power at the same narrow RF bin.
The narrower time-gated, same-bin analysis recovers the repeatable signal;
the original broad-search report is retained for auditability rather
than overwritten.

## Relation to Analog Modes

This is a **standard FM carrier reference only**. Neither experimental
AM TX nor genuine USB TX is currently active on the physical K6; this
measurement does not qualify either mode. A previous separate CW
bench test saw PA-keyed carrier dots, but these particular harmonic
captures did not run a CW module. Future mode experiments should
pair the desk receiver's near-carrier occupied-bandwidth / key-click
measurements with the surface receiver's **2f and 3f** sweeps.
AM/USB modulation sidebands and CW key-click splatter primarily occur
**near the fundamental**, whereas nonlinear RF-stage harmonics occur
at integer multiples of the carrier. Both need separate tests.

No firmware was flashed or permanent SPI configuration changed.
