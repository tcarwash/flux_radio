# TH-D74 → Flux K6 PA11 AFSK receive test

Date: 2026-11-21. Worktree `/storage5/dev/flux-pa11-digital-audio`,
branch `research/pa11-digital-audio`. This is receive-only Flux
work, separate from CW, GP0 and MICIN TX experiments.

## Aim

A Kenwood TH-D74A transmits a *manual* APRS beacon on its data band,
at 1200 baud Bell 202 (1200 Hz mark / 2200 Hz space), normally 144.390
MHz in North America. A Baofeng K6 with FD6818B (0x4829) receives FM
at 144.390 MHz and samples its PA11 post-chip analog AF.

The short `pa11pcm` sample burst is only 1,024 samples (~58.5 ms)
at approximately 17.5 kSa/s. It can show real received tone content
but **cannot decode a full AX.25/APRS packet**. Concurrent RTL-SDR
full RF IQ capture is independently triggered by spectral channel
energy and can later be used for full packet demodulation.

## On the TH-D74

1. Set the APRS data band to **144.390 MHz**, 1200 bps, Manual
   transmit method (Menu 510). Verify the correct callsign/SSID,
   position/privacy and other APRS settings first: a beacon is
   transmitted over the air and may be digipeated.
2. Set the TH-D74 to **low transmit power** and keep its antenna
   away from the nearby RTL SDR input.
3. Once both scripts report ARMED, press **BCN (6)** once for a
   manually sent APRS position packet. The Kenwood TH-D74 user
   manual documents pressing BCN to send in Manual mode.

## On the development machine

The K6 is already using a compatible **live serial, cable-only RAM**
host firmware. This trial **must not flash firmware** or modify
SPI user/calibration data. K6 PA11 RX sampler is the existing
`c/k6/mod/pa11pcm.c` API-2 temporary native module. It preserves
PA11 GPIO and speaker-amplifier states after each run.

```sh
cd /storage5/dev/flux-pa11-digital-audio

# Confirm the K6 is receiving on VFO A, 144.390 MHz, FM, idle.
python3 tools/k6_live.py --port /dev/ttyUSB0 status
python3 tools/k6_live.py --port /dev/ttyUSB0 caps

# Terminal 1: short K6 PA11 PCM burst on squelch-open edge.
python3 tools/k6_pa11_d74_trigger.py \
  --port /dev/ttyUSB0 --expected-hz 144390000 \
  --timeout 90 --captures 1 \
  --out-dir ~/flux-bench/pa11-d74-afsk-20261121/new-pa11-trial

# Terminal 2: optional full RF capture with independent RTL-SDR.
# SDR is centered 250 kHz above APRS to avoid zero-IF artifacts.
python3 tools/k6_d74_rtl_watch.py \
  --timeout 90 --threshold-db 11 \
  --out-dir ~/flux-bench/pa11-d74-afsk-20261121/new-iq-trial
```

Start the two terminals before pressing BCN. Each script is bounded,
captures no more than one event, and refuses to overwrite old files.
The K6 trigger checks its channel, checks the module API/cable-only
capability, and refuses any TX state. It does not key the K6.

Outputs:
- `pa11-d74-01.json` raw validated RAM module report
- `pa11-d74-01.npz` full-precision 1024 samples
- `pa11-d74-01.wav` native-rate normalized listening WAV
- `pa11-d74-01.meta.json` timebase / amplitude / AF routing
- `pa11-d74-01-tones.json` 1200/2200 Hz spectral levels, no BER claim
- `th-d74-144390-rf.npy` 8-bit interleaved RTL SDR IQ, full RF sample
- `th-d74-144390-rf.json` center frequency, rate, clipping, trigger

If there is other APRS traffic on the channel, either trigger could
capture a different station. Do not attribute a burst to the TH-D74
without checking its time and decoding the source callsign. Do not
claim complete packet decoding, BER, sensitivity or compliant spectrum
from a short PA11 tone slice.

## Bench checkpoint

Current radio left at **144.390 MHz FM, RX idle**, no K6 TX.
Original VFO A was 146.560 MHz, B 147.180 MHz.

Before on-air stimulation, on this radio:
- Quiet at 146.560: 1,024 samples, 17,534 samples/s, **5.15**
  detrended RMS counts
- Quiet at 144.390: 1,024 samples, 17,504 samples/s, **5.26**
  detrended RMS counts; REG_47 0x6040, 0x48 0x82df
- Post-capture RX state verified; no firmware flash.

Bench files: `~/flux-bench/pa11-d74-afsk-20261121/`.
The 35 PA11/AFSK software checks passed. Synthetic RTL-SDR
trigger test distinguished noise (~0 dB relative) from a -250 kHz
tone (~33.5 dB relative), with an 11 dB threshold. This tests the
event detector, not on-air APRS decoding.

## Initial listening attempt (no on-air packet yet)

An attended, bounded squelch-trigger monitor was started for 150 s and
an independent SDR RF-energy monitor for 120 s. Neither saw a qualifying
transmission during its capture window. Both timed out without modifying
radio firmware or writing false-positive on-air files. The SDR kernel
driver was reattached and the serial port released normally. This is a
**negative/absent stimulation**, not a Bell 202 failure.

After the first run, the SDR detector was hardened against off-channel
false positives using both local spectral excess and normalized channel
energy concentration. Synthetic tests confirm off-channel tones no
longer cross the trigger threshold; no real APRS burst was captured.

## Next step

With physical TH-D74 beacon captures:
1. Verify squelch event, PA11 RAW RMS and 1200/2200 Hz spectral peaks.
2. Decode the longer RTL-SDR IQ through FM discriminator plus
   Bell 202/HDLC AX.25 demod and verify the TH-D74 source callsign.
3. Increase RAM recording capacity or implement a bounded streaming
   receive pipeline before claiming full packet recovery from PA11.
