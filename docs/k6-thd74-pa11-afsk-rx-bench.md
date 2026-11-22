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
at approximately 17.5 kSa/s. The triggered bench now uses the bounded
`pa11pcm_fast.c` variant with **3,072** settling samples instead of
4,096; this is the shortest verified warmup yielding approximately
baseline quiet RMS while preserving live NOAA AF separation. It can show real received tone content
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
3. Start the receiver experiments, then wait for the K6 to print
   pa11wait armed before pressing BCN (6). This is a 12-second
   bounded on-device listening window. The Kenwood TH-D74 user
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

# Terminal 1: preloaded K6 RAM module waits on RF RSSI for 12 sec.
# Press BCN immediately after the radio reports pa11wait armed.
python3 tools/k6_pa11_d74_trigger.py \
  --port /dev/ttyUSB0 --expected-hz 144390000 \
  --trigger rf --timeout 90 --captures 1 \
  --out-dir ~/flux-bench/pa11-d74-afsk-20261121/new-pa11-trial

# Terminal 2: optional full RF capture with independent RTL-SDR.
# SDR is centered 250 kHz above APRS to avoid zero-IF artifacts.
python3 tools/k6_d74_rtl_watch.py \
  --timeout 90 --threshold-db 8 --trace \
  --out-dir ~/flux-bench/pa11-d74-afsk-20261121/new-iq-trial
```

Start the two terminals before pressing BCN, and wait for the
device-originated pa11wait armed line (NOT the initial host preparation
message). The preloaded RAM module monitors the FD6818B RSSI register,
rather than waiting for software squelch or uploading after the beacon.
It triggers on a 10 dB RSSI increase and then records audio after a
3,072-sample settling period. The 12-second wait is bounded and
physical-key abortable. On timeout, there is no PCM recording.
The resulting RF trigger report also includes raw 0x0C squelch status;
strong RSSI does not guarantee unmuted PA11 AF. Each script is bounded,
captures at most one event, and refuses to overwrite files.
The K6 checks the channel and guards against TX. It never keys the K6.
The legacy --trigger squelch remains available for comparison.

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

## First TH-D74 BCN attempt and fast-capture qualification

On the first manual beacon attempt, the K6 host did observe a squelch-open
edge and completed a 1,024-sample RAM capture at **17,534.25 samples/s**.
However, its capture reported `REG_47=0x6040` (the muted configuration),
only **5.64 RMS counts** vs **5.26** counts for the quiet 144.390 baseline,
and its 1200/2200-Hz bin energies were virtually indistinguishable from
quiet controls. **No Bell 202 audio or AX.25 packet was verified.** The
independent 0-dB-gain RTL-SDR detector did not cross its then-11-dB trigger
threshold, so no full RF IQ file exists for that attempt. A squelch edge
alone is not proof that it came from the TH-D74.

A 512-sample warmup reduced latency but failed the *quiet* control (60.9 RMS
counts of settling noise), so it is **not** used for BER/tone analysis.
Warmup lengths of 1,536/2,048/3,072/4,096 samples yielded quiet-channel
RMS about 11.5/7.29/5.06/5.26 counts, respectively. The 3,072-sample
variant was tested on physical NOAA AF at 162.550 MHz, giving **223.24 RMS
counts** and essentially zero linear drift, with `REG_47=0x6140`, then the
K6 was restored to 144.390 FM RX. The SDR monitor was also hardened against
off-channel false positives and retuned to an 8-dB concentration threshold;
with `--trace`, it reports the observed peak every two seconds. Still
**no confirmed packet capture** until a controlled, identifiable beacon is
received.

## RSSI trigger redesign and safety check

After the operator reported a substantial S-meter jump, the firmware
was inspected: S-meter displays app.rssi_dbm() but live-status squelch
uses a separately debounced app.rssi_open(). Thus a real carrier may
move the meter without ever reaching the old host-side trigger.
Additionally the host was uploading a RAM module after hearing
the beacon; that can take longer than an APRS burst.

New receive-only module: c/k6/mod/pa11pcm_rf.c. It is uploaded before
transmission and uses read-only 0x67 RSSI samples. It establishes a
16-sample quiet baseline, reports pa11wait armed, and polls locally
at about 2 ms cadence for two consecutive readings at least 10 dB
stronger. It waits at most 12 seconds, aborts if any key is held,
does not write RF registers, and never keys or flashes the radio.
On a trigger it records the existing 1,024-sample PA11 waveform
and reports 0x0C status to diagnose an RF rise with a muted audio path.

On actual FD6818B hardware, a quiet-channel check at 144.390 MHz
reported pa11wait armed floor=89 rise_db=10 and then pa11wait timeout,
returning -5 normally after 12 seconds. Following the run, the radio
was still in idle FM RX on 144.390 MHz, not transmitting. This only
validates safe arming/timeout, not actual AFSK or carrier triggering.

## Verified RF trigger and monitor-audio workaround

During the TH-D74 beacon the K6 RAM trigger reported floor=90 and
a hit at RSSI=108 with squelch-status 0201. It captured 1,024 samples
at 17,504 samples/sec, but REG_47=0x6040 selected muted AF, yielding
only 5.25 RMS counts (quiet baseline). RF detection works; Bell 202
audio and AX.25 remain unverified.

A separate receive-only physical probe temporarily opened the
FD6818B monitor AF routing (REG_47=0x6140), plus its four squelch
registers, using the existing SURF recipe. PA11 quiet-channel
hiss was 462.59 counts RMS while monitoring, up from 5.25 counts
when muted. The module restored all five register values and
GPIO on exit. A subsequent ordinary capture verified REG_47=0x6040
and 5.38 counts RMS, with K6 still idle in RX.

The new combined RAM module, pa11pcm_rf_monitor.c, triggers from
RSSI, temporarily opens receiver FM monitor audio, captures PA11,
reports end-of-capture RSSI/status, and restores all registers/GPIO.
The TH-D74 trigger CLI defaults to this combined module in RF mode.
42 host tests passed. The combined on-air path has not yet been
tested with a second beacon.

Note: this monitor variant temporarily WRITES five *receive-audio*
and squelch registers; unlike the original passive sampler, it is
not register read-only. It never touches PTT, TX, tune, flash or
base firmware. Start only when the operator can transmit immediately
after the module says pa11wait armed: its window is 12 seconds.

## Real TH-D74 beacon successfully recorded in parallel

At 144.390 MHz, the physical K6 and RTL-SDR both recorded the same
attended beacon. The on-device combined monitor capture reported
RSSI floor 89, trigger 120, and postcapture 150. The chip's raw
squelch status changed from 0x0201 at trigger to 0x0203 afterward.
PA11 produced 1,024 audio samples at ~17,534 samples/s with 558.16
detrended counts RMS: no longer the previous muted 5-count signal.
Its 1,200 and 2,200 Hz regions were strongly above audio noise.
The K6 returned to idle RX and normal muted audio afterward.

The RTL-SDR independently detected the RF burst at 9.0 dB above
its channel-energy reference (10.2 dB max) and saved 3.584 s of
1,024,000 sample/s unsigned 8-bit complex IQ, zero ADC clipping.
The original nominal-frequency FM demodulator recovered no
CRC-valid AX.25 frame.

Offline spectrum inspection showed the RF emission near a
-260 kHz SDR baseband offset, not the -250 kHz assumed from the
programmed 144.640 MHz center and 144.390 MHz target. A new offline
tool, tools/k6_d74_iq_decode.py, chooses the strongest channel
window, estimates the offset, rotates the RF baseband before
decimation, **filters complex FM before phase discrimination**, and
runs both the established PLL APRS decoder and independent Bell 202
matched correlators (testing symbol timing near 1200 baud).

On this captured burst, it estimated an offset of -260045.8 Hz,
i.e. a **-10,045.8 Hz relative tuning correction**, and 12.05 dB
peak channel contrast. This is *NOT* a calibrated measurement of
the TH-D74 transmit frequency: oscillator or SDR configuration
error could contribute. The improved recovered audio contains
up to 62 HDLC-flag matches and convincing 1200/2200-Hz activity,
but **ZERO CRC-valid AX.25 frames**. Do not attribute a callsign
or claim successful packet decoding. Original IQ spanned only
digital values 125 through 130 (six ADC codes) at 0 dB tuner
gain, consistent with a weak digitized RF signal and potential
hard-decision errors in the payload.

The offline tool was separately validated on a synthetic AX.25
packet with an intentionally shifted FM carrier (-10 kHz offset),
quantized 8-bit IQ, and added noise. It recovered the expected
AG7SU-7 to APRS payload with a CRC-valid frame. That gives a
repeatable reference without uploading recorded user RF data
into the source tree. No live transmission was needed for
the offline work.

Offline reproduction command:

    python3 tools/k6_d74_iq_decode.py       --iq ~/flux-bench/pa11-d74-afsk-20261121/iq-onair-rf-monitor-01/th-d74-144390-rf.npy       --out-prefix ~/flux-bench/pa11-d74-afsk-20261121/new-decode

It writes the cleaned 32 kHz WAV and a JSON diagnostic/CRC report.
The RF IQ is not bundled into Git.

For a future attended beacon, use an explicitly requested modest
RTL-SDR gain, for example --gain-db 10, while keeping transmitter
and receiver antennas well separated and checking zero ADC
clipping. The gain CLI now selects a supported tuner step
and records requested/applied values; its default remains 0 dB.
Do not assume a gain increase alone guarantees AX.25 decoding.

## Second attended TH-D74 test — RTL-SDR gain 8.7 dB

On 2026-11-21 evening local time, repeated the attended test
using exactly the same 144.390 MHz K6 RX setup and the TH-D74
BCN button. The SDR watcher was requested at 10 dB manual gain
and selected the actual tuner-supported 8.7 dB step.

The new K6 PA11 receive-only module recorded:

- RF armed floor=89; RSSI trigger=120; postcapture RSSI=150
- raw 0x0c status changed from 0x0200 to 0x0202
- 1,024 PCM samples at 17,504.27 samples/s; 559.84 counts RMS
- 1200-Hz-band peak 39.7 dB above highband noise; 2200-Hz-band
  peak 36.1 dB above highband noise.

The SDR independently recorded 3.584 s at 1.024 MS/s, 8.7 dB
manual gain with zero ADC clipping. Its trigger was 8.6 dB
and its maximum relative channel-energy contrast 11.9 dB.
The offline decoder on this new IQ file reported:

- frequency offset correction -10,092.8 Hz relative to
  the configured 144.390 MHz target
- maximum windowed RF channel contrast 15.45 dB (vs 12.05 dB
  in the previous 0 dB gain recording)
- 85 HDLC flag detections (vs 62 previously) at nominal 1200 baud
- **zero CRC-valid AX.25 frames**, so no sender identification.

Closer offline inspection of the new IQ shows **two** RF-active
intervals in the same capture: approximately 0.625-1.375 s
and 2.625-3.25 s. Energy-weighted carrier centers for
0.72-1.15 s and 2.72-3.18 s were -260,207.2 Hz and
-260,203.9 Hz relative to the 144.640 MHz SDR center,
respectively. Each showed a run of HDLC-looking flags and a
~378-symbol region between flags. Decoded data bits were NOT
consistent enough to claim the two frames are duplicates.
Possibilities include more than one local transmission, a
digipeat, or receiver/clock errors; **none is established**.

The ~10 kHz offset is especially important: the signal could
be from the 144.380 MHz adjacent channel, OR the SDR's
frequency reference could be miscalibrated, OR the TH-D74
could be set to a different APRS data-band frequency.
The signal cannot be attributed to the TH-D74 simply because
it occurred near the attended beacon time. The offline
decoder now explicitly marks >=5 kHz discrepancies as
unverified channel mismatches rather than silently implying
that they are normal SDR calibration.

**Next experiment**: before generating more RF, verify the
TH-D74's exact APRS data-band frequency, while independently
checking RTL-SDR frequency calibration against a known
stable carrier. For a subsequent attended capture, higher
but measured tuner gain (e.g. request 15-20 dB with safe
antenna separation and strict clipping checks) can improve
the weakly quantized IQ, but gain alone cannot establish
which transmitter produced these bursts. No further
radio transmission or firmware flash was done in this
offline analysis.

Files stay on tyler-ldesktop and are not committed to Git:

    ~/flux-bench/pa11-d74-afsk-20261121/onair-gain10-pa11-01/
    ~/flux-bench/pa11-d74-afsk-20261121/iq-gain10-onair-01/

## Operator-assumed RTL-SDR offset for follow-up APRS trials

After confirming the TH-D74 APRS data band and K6 on 144.390 MHz,
the operator elected to **assume both radios are on frequency** and
treat the RTL-SDR's consistent ~10 kHz error as an empirical receiver
frequency offset for this lab. This is deliberately a *working
assumption*, not a measured oscillator calibration.

- The RTL-SDR is still commanded to center at 144.640 MHz.
- The 144.390-MHz beacon is searched at **-260 kHz raw IQ offset**
  instead of -250 kHz (sdr_offset_hz_assumed=-10000).
- The offline IQ decoder similarly uses nominal -250k minus 10k as
  the center of its RF search, estimates any small *residual* offset,
  and mixes the measured center to audio baseband.
- Capture metadata records the signed assumed offset; the decoder
  reports both raw uncorrected and assumption-corrected RF values.
- The source radios are **not retuned**; raw IQ is **never modified**
  in place; the K6 is **not flashed or keyed**.
- --sdr-offset-hz 0 disables the assumption, and a signed
  alternative can be specified for experimental comparisons.
- It is a *fixed offset in Hz* only for the present APRS SDR
  setup, not a validated PPM calibration applicable at other bands.

Example future RTL watcher:

    python3 tools/k6_d74_rtl_watch.py --gain-db 10       --out-dir ~/flux-bench/APRS_NEXT

Then decode its raw IQ as before. Legacy IQ metadata without the
new offset field defaults to -10000 in the decoder for consistency;
use --sdr-offset-hz 0 to reproduce a fully uncompensated baseline.

The NOAA 162.550 MHz check at 19.7 and 29.7 dB showed no usable
station above noise; a scan across all seven NOAA channels likewise
showed none. It therefore did not calibrate the dongle, and does
not contradict the operator's pragmatic APRS-only correction.

## Burst-aware decoder and baseband quality inspection

The offline IQ decoder now identifies discrete RF-energy bursts using
125-ms windows, at least two adjacent windows over the nearby noise
floor, and the **assumed -10 kHz** RTL-SDR offset. Each burst gets a
separate reset of the Bell 202 symbol-clock search and CRC-verified
frame decoding; metrics distinguish burst count, recovered HDLC flags,
raw ADC amplitude, and CRC-valid AX.25 frames. Two RF bursts are
**not** assumed to be a beacon and digipeat, or even from the same
station.

Real recordings reprocessed with the same decoder:

| SDR gain | RF events | Event duration | RF contrast | IQ RMS/axis | CRC-valid |
| --- | --- | --- | --- | --- | --- |
| 0 dB | 1 | 0.625 s | 14.11 dB | 0.620 counts | 0 |
| 8.7 dB | 2 | 0.750, 0.750 s | 17.06, 17.63 dB | 0.719, 0.746 counts | 0 |

Both bursts from the higher-gain run are in the -260 kHz raw SDR
baseband region and generate correctly spaced HDLC flag patterns,
but **neither can be called a decoded frame**. The burst analysis
does not invent a callsign, repeated path, or source attribution.

The real IQ samples use only a few 8-bit ADC codes even at 8.7 dB
gain. That suggests more RF gain might improve digitizer headroom,
but *is not by itself proof of the failed decode's cause*: synthetic
AX.25 packets with a half-count carrier amplitude, integer 8-bit
quantization, and moderate additive noise **do pass** the same
decoder's CRC check. RF interference, modulation/timing impairments,
strong adjacent signals, or digital decoding errors remain possible.

Next *attended* test can request --gain-db 20 (RTL tuner selects
19.7 dB). Record SDR ADC clipping and power first, and then
the CRC-verified result. Do not key the K6 or flash firmware. No
further transmissions are necessary for this offline analysis.

## New K6 full-packet PA11 RAM capture (compiled and host-tested)

Previously, the K6 RF-triggered PA11 PCM module sampled only 1,024
16-bit values at ~17.5 kHz, about 58 ms. It proves that the analog
path is real but is fundamentally too short for a ~0.6-0.75 second
APRS transmission.

A new, **separate** receive-only module,
c/k6/mod/pa11pcm_rf_monitor_full.c, now configures the same tested
PA11 delta-sigma sampler to use:

- 8,192 samples in scratch RAM (1 byte each, never SPI flash).
- W=180 instead of W=90 (nominal sample rate ~8.75 kHz; sufficient
  for both 1,200 Hz and 2,200 Hz Bell 202 tones).
- A 7-bit right shift of raw 0..32,400 counter samples to 0..253
  quantized 8-bit counts; lossless *byte* transmission of these
  deliberately quantized counts with a new d8 row prefix.
- A shorter 128-sample warmup (~15 ms) after monitor audio opens,
  to preserve packet preamble; RSSI-trigger and automatic monitor
  register/GPIO restoration are inherited unchanged.
- 24 samples per bounded 55-character text line, spaced 8 ms,
  emitted **after** all 8,192 samples have been collected.
- An expected ~0.9-second continuous capture; host accepts rows
  only if indexed, present in full, bounded, and complete.
- An optional **CRC-verified** AX.25 decoder of the K6's own
  recording, using the existing modem.aprs Bell 202 receiver.

The old 58-ms module and 16-bit report framing remain available
and pass their original tests. The long mode is selected by
--full-packet in tools/k6_pa11_d74_trigger.py (requires --trigger rf).
Example for a future *attended* experiment:

    python3 tools/k6_pa11_d74_trigger.py --port /dev/ttyUSB0       --expected-hz 144390000 --trigger rf --full-packet       --captures 1 --out-dir ~/flux-bench/PA11_FULL_PACKET_NEXT

No on-air packet has been captured with the **new** long module yet:
the on-device RX timing and analog quality at W=180 must be tested.
Until the K6 returns a real CRC-valid AX.25 frame, the module's
packet reception is an unverified experiment.

Safety and memory preflight: the long module compiles to 2,160
bytes (+24-byte envelope), within the 4 KB RAM-image bound.
A separate **read-only, no-GPIO, no-RF** RAM module was run on the
physical K6 to check scratch arena availability; it returned
10,656 free bytes for its 56-byte code. Using the same arena,
the longer 2,160-byte module is expected to have approximately
8,552 scratch bytes, enough for 8,192 samples with a 360-byte
margin. This remains an estimate until the full module runs.
After the scratch probe, the K6 was still idle on 144.390 MHz,
not transmitting; there was no firmware flash or RF retune.

The host full-packet decoder was independently tested with a
synthetic CRC-valid AX.25 transmission quantized into an 8-bit
8,192-sample buffer at 8 kHz; it recovered
AG7SU-7>APRS with the correct payload. It is still important to
separate synthetic viability from on-device success.

## First live full-packet attempt: no RF trigger

The first attended full-packet attempt armed both receivers: K6
reported pa11wait armed floor=89 rise_db=10 and the RTL-SDR was
configured for 19.7 dB gain with the assumed -10 kHz correction.
After the operator sent the TH-D74 beacon, the K6 reported
pa11wait timeout and returned result -5: **it did not capture
any PCM**. The SDR reported a maximum channel contrast of only
1.2 dB, well below its 8 dB threshold, and saved no IQ capture.
This does **not** establish a long-capture or decoder defect:
neither receiver confirmed any on-air carrier during its window.
The K6 returned idle RX at 144.390 MHz, no TX.

To reduce manual interaction latency, the *long* RAM module's
on-device RSSI wait was extended from the original short module's
12 s to **60 s**, with a corresponding **90 s** host-side RAM
command timeout. The old 58 ms module retains the original
12 s bounded wait. The longer wait remains RX-only and
checks key-down to abort. No firmware flash was needed.

For the next attended test, confirm the TH-D74 actually shows
TX indication while BCN is pressed. Re-arm only when the operator
is ready; capture integrity and full AX.25 decoding remain
unverified on the physical K6.

## First complete CRC-valid AX.25 frame received on K6 PA11

On the third attended long-capture attempt, the TH-D74 transmitted
while both receivers were armed. K6 reported RSSI hit 120 from
floor 91 and completed **8,192 8-bit samples at 8,904.35 samples/s**,
or 0.920 seconds, with the monitor path and GPIO restored.

The first version of the host capture tool used only the adaptive
Bell 202 PLL; it reported zero valid frames. Offline replay of the
*original PA11 sample counts*, however, found an actual **CRC-valid
AX.25 frame** with the independent fixed-baud symbol-clock/phase
search already used by the SDR IQ tool. It recovered:

- Source **AG7SU-7**; destination **TUSXPP**; path **WIDE1-1,WIDE2-1**
- 48 decoded bytes; trailing FCS bytes 11 17; independently
  recomputed CRC-16/X.25 = 0x1711.
- Payload begins with the APRS Mic-E backtick byte and includes
  arbitrary binary/protocol text. Do not misinterpret this as ASCII
  position text or invent a location.
- Recovered with a 1202-baud candidate and phase 5 samples. Other
  matched HDLC flags alone were not considered frames.

The K6's initial tone measurements were also strong: 1200-Hz-region
peak +46.9 dB and 2200-Hz-region peak +41.7 dB above the
high-frequency noise reference, 15.96 ADC-count detrended RMS.
The 0.92-second capture is the first empirically proven full-packet
PA11 audio stream from the receive-only RAM module.

The simultaneous RTL-SDR recorded 3.584 seconds at 19.7 dB gain
with 0% ADC clipping and two RF bursts, near 33 dB relative
channel contrast. Its default decoder found 81 HDLC flags but
still zero CRC-valid frames; **the confirmed AX.25 frame came from
the K6 audio, not the SDR**.

The regular K6 full-packet capture tool now combines (deduplicated)
CRC-valid frames from both decoder approaches. It reports decoder
method, frame hex, APRS description, and the HDLC flag count
separately so a failed PLL alone can no longer hide a valid packet.
The original capture/telemetry files are preserved untouched.

Archived full-packet recording:

    ~/flux-bench/pa11-d74-afsk-20261121/k6-full-packet-03/
    ~/flux-bench/pa11-d74-afsk-20261121/iq-gain20-full-pa11-03/

No firmware was flashed, no K6 transmission occurred, and no work
was merged into main.

## Replaying the confirmed packet entirely offline

The 2026-11-21 raw capture can now be used as a **local-only**
regression source. The replay command reads the *original unsigned
sample counts* and their measured sample rate, not the separately
normalised WAV. It calls the same two CRC-verified decoder paths
as the live capture, with no serial connection or RF operation.

```sh
python3 tools/k6_pa11_replay.py \
  ~/flux-bench/pa11-d74-afsk-20261121/k6-full-packet-03/pa11-d74-01.npz \
  --expect-source AG7SU-7 \
  --report ~/flux-bench/pa11-d74-afsk-20261121/k6-full-packet-03/replay-01.json
```

The original RAM-result `.json` file is also accepted as input;
the replay validates ordered rows, bounds, timing and completeness
before decoding. The report path is create-only, so repeat runs need
a fresh name or can omit `--report`. Exit code 2 means the expected
source was **not** present in a CRC-valid frame; HDLC flags or
payload text containing the callsign do not satisfy the check.

On the archived PA11 audio, replay recovered **1 CRC-valid frame**
from **AG7SU-7**, 35 best HDLC flags and a 48-byte frame matching
the original 2026-11-21 evidence. The decoded frame occupies
roughly 0.172–0.500 s of the 0.920-s PA11 sample window. The
RTL-SDR's simultaneous capture remains without a verified frame. The Mic-E payload may
encode location; raw recordings are deliberately local and are
**not included in the public tests or Git history**. Public unit
tests use independently synthesised AX.25 frames and negative noise
controls instead.

## Flag-acquired adaptive Bell 202 decoder (host-side research)

The fixed-baud symbol sweep demonstrated an important receiver gap:
the older adaptive PLL missed the CRC-valid real K6 packet. A separate
host-only decoder now acquires phase and baud from at least **six HDLC
opening flags** within the first 220 ms of RF-triggered audio. It then
tracks observed mark/space transition edges with bounded phase/rate
corrections through the frame. Neither payload bytes nor a particular
callsign are used for acquisition; AX.25 FCS remains mandatory.

The archived AG7SU-7 packet now decodes via **adaptive-clock** rather
than needing the exhaustive symbol-clock fallback, with a 0.172–0.499 s
frame interval. Synthetic tests cover fixed 1,191–1,208 baud and
linearly drifting 1,190→1,210 baud clocks, plus noise and flag-only
negative controls. The existing PLL and symbol sweep are retained as
independent backup decoders. For IQ recordings, this new path runs on
individual isolated RF-burst audio windows so timestamps can be
corrected to the overall capture. It is still an *offline* prototype,
not an interrupt-driven K6 receiver, a calibrated SNR metric, or an
automatic claim of reliable packet reception on all signals.

For the bounded, sample-indexed queue and the hardware feasibility gate
before any continuous receiver claims, see
[Flux receive PCM pipeline](k6-buffered-pcm-receiver.md).

## Next experiments

1. Use repeated attended TH-D74 beacons, ideally with varying packet
   sizes and known contents, to measure reliable CRC-valid packet
   delivery. One recovered packet is proof of feasibility, **not** a
   measured packet error rate or a production-ready decoder.
2. Characterize symbol-clock variation and improve the lightweight
   adaptive Bell 202 receiver. The fixed-baud search was required
   on this real recording; the existing PLL missed the valid frame.
3. The current 8,192-byte RAM capture is limited to about **0.92 s**
   at the observed 8,904 Hz. A genuine ongoing receiver requires a
   bounded buffered/interrupt-driven producer and consumer with
   explicit overrun accounting and cooperative UI/serial scheduling.
   The blocking foreground RAM sampler is not such a receiver.
4. Independently calibrate the RTL-SDR frequency reference before
   interpreting its assumed ~-10 kHz correction as a hardware fact.
   Continue to treat the transmitting radios as nominally on
   frequency for this bench.

Neither the receive-only replay tool nor these results justify
general firmware integration or unattended RF tests yet.
