# UV-21 receive acquisition — evidence before exposing a sample service

**Checkpoint: December 9, 2026. Emulator verified; NOT radio tested.**

The goal is real audio/timed IF acquisition usable by **all** Flux
decoders (CW, APRS, SAME, digital modes), not to extend SURF again.
This checkpoint adds a **diagnostic**. It does **not** implement PCM
sample capture or add a U2M timed-audio capability.

## Pin and chip facts from the pinned UV-21 firmware

| Observation | Provenance | Consequence |
|---|---|---|
| PA0 = ADC channel 0, VOX analogue input | `radios/uv21/base/FACTS.md` + board pin census, Rust stock-port boot sequence | May carry the **mic/VOX envelope**. Not known to carry RX demodulated AF. Earlier stock-hardware boot readings were only **2–13 raw counts**, but were not compared under modulated RF. |
| PA1 = ADC channel 1, battery divider | Same source and `base/adc.c` | Never use as an audio capture input. |
| PB2 is speaker amplifier enable, FM AF from BK4829 REG47 | `base/bk.c` + Flux native RX monitor | Speaker sound does not imply MCU-accessible digital AF. |
| BK4829 REG6F and REG0B | Chipset-status register reads | Uncalibrated raw diagnostics; without detector setup, REG0B is **not** proven to signal CW keying. |
| K6 PB1 GP0 1-bit IF acquisition | Separate K6 DMA probe and recorded over-air decoder tests | Does not establish that UV-21 has the same physical board wiring. |
| UV-21 MCU ADC conversion | Existing initialized `base/adc.c` code, no new GPIO or timer setup | Useful for **low-rate voltage evidence only**, not audio-band PCM. |

## New bounded `rxp` UART diagnostic

`radios/uv21-reference/flux_rx_probe_uart.h` is included only in the
transient pinned UV-21 firmware overlay. It hooks the **existing**
160-byte console line parser used by U2M and Designer, without
modifying any signed U2M ABI, signing keys or firmware calibration.

Two commands:

- `rxp ?` — shows `rxp status adc0=vox adc1=battery` and
  `rxp no_pcm=1 no_if=1 no_tone=1`.
- `rxp snap` — during idle Flux home/SURF ownership only, checks
  that both ADC input pins are **already analogue** and that the
  device reports BK4829 RF ID. Samples **32 polls** with a nominal
  2 ms interpoll delay, recording **actual elapsed host-poll time**
  in 100-us tick units and returning raw min/max/change counts for:
  `adc0_vox`, `reg6f_raw`, `reg0b_raw`, `rssi_raw`.
  All results are explicitly `NOT_AUDIO`.

The command does not retune, transmit, arm a tone detector, change
speaker amp, reassign GPIO, use DMA, create arbitrary ADC streams, or
write NOR. It saves and restores the ADC's prior sample-time/channel
selection. The serial handler refuses other commands and a module
upload in progress.

The four channels represent **observations**, not synchronized or
disciplined samples. Their interleaved read times differ, and the
2 ms wait is nominal; do not compute a coherent spectrum, estimate
symbol phase or decode CW directly from this result.

The common `c/common/flux_acquisition_evidence.h` retains bounded
statistics with no heap. The new UART code uses no persistent
global framebuffer or module arena space. Current linked image:
**38,352 flash bytes** (23,088 free of 61,440);
**14,208 static RAM bytes** (2,176 left before ISR/stack).
Both pass the explicit `<39,000 B` development image and
`>=2,048 B` static-RAM headroom checks.

## Dry-run host probe

The host script is **non-sending by default**:

```bash
python3 tools/flux_uv21_rx_probe.py --snap
# DRY RUN: rxp ?, rxp snap, no device opened
```

After independently verifying that the *actual* UV-21 is running
this new firmware, is on a permitted receive channel and connected
to the specified cable:

```bash
python3 tools/flux_uv21_rx_probe.py --apply \
  --port /dev/serial/by-id/<verified-UV21-cable> \
  --snap --label quiet --output /tmp/uv21-quiet.json
```

Repeat with a **known receiver-side RF carrier/modulated signal** and
a meaningful label, writing a new JSON file. No transmitting device
is controlled by this script. The serial tool requires an explicit
`--apply` and an exact stable `/dev/serial/by-id/` filename,
deasserts DTR/RTS before opening, identifies the safe firmware
command from `rxp ?`, and refuses malformed/incomplete results,
unexpected sample counts and existing output files.

**The current workstation's Prolific cable has not been independently
associated with the UV-21.** Other connected devices include AIOC
K6 cables and the IC-7300. No serial port was opened, and no actual
radio was flashed or keyed during this change.

## What constitutes real sample acquisition

We can enable `af-pcm-s16`, `if-onebit` or `tone-gate-poll`
for UV-21 only after proving all of:

1. Actual radio identity and MCU/board pin ownership without opening
   the radio or changing calibration.
2. An RX-dependent signal that changes with known external modulation
   rather than mic input, loose GPIO coupling or chipset internal noise.
   Quiet, strong carrier, tone on carrier, modulation-off and antenna
   changes should be independently observed.
3. Actual sample rate, measurable jitter/gaps, channel/filter
   width and clock provenance. An amplitude counter does not satisfy
   the PCM or IF service contract.
4. Start/stop, bounded buffering, overrun reporting, cancellation,
   full receiver/ADC state restoration and RF no-TX proof.
5. Cortex-M4 linked-emulator and physical tests, without regressions
   to module ABI, backlight/volume, VFO, RX service or flash budgets.

If PA0 follows microphone VOX instead of received audio, rule it out
as an RX source; investigate the accessible BK4829 GPIO/IF outputs
separately (no unverified GPIO drive or transmit commands). The
portable code and module-capability gate must remain intact whether
a physical sample source proves possible or not.
