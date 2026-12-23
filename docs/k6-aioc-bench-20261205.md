# K6 AIOC USB/ALSA receive-only bench — 2026-12-05

This documents the connected AIOC without keying the transmitter or opening its serial port.

## Verified hardware on `tyler-ldesktop`

- VID:PID: `1209:7388` (AIOC All-In-One-Cable).
- Current USB topology: `1-9.4` (Bus 001 Device 025; this device number changes on reconnect).
- USB serial number: `e6af84bd`.
- Stable programming/serial/PTT device: `/dev/serial/by-id/usb-AIOC_All-In-One-Cable_e6af84bd-if04` (currently `/dev/ttyACM1`).
- Audio: currently ALSA card 4 `AllInOneCable`, mono, 16-bit PCM at up to 48 kHz, RX `hw:4,0` / `plughw:CARD=AllInOneCable,DEV=0`, and matching playback device.
- HID endpoint: currently `/dev/hidraw8`; the default permissions were `crw------- root:root`, so user `tyler` cannot currently use HID PTT without a scoped udev permissions rule.
- USB serial can key PTT via DTR/RTS; **do not open serial casually**. Per the AIOC project's Getting Started wiki, on current firmware PTT is DTR=1 and RTS=0. Older AIOC firmware ignored RTS and keyed with DTR=1 alone.
- No AIOC-specific integration existed in the inspected Flux bench tools. Existing K6 serial benches assume a programming cable; their serial-open defaults must be audited before trying through an AIOC.

## Capture evidence

- `2026-12-05 14:00 PST`: 4-second capture `/tmp/aioc_rx_probe_20261205_140003.wav` at 48 kHz, mono S16_LE: succeeded; first second included a brief high-level signal; this is not yet identified as K6 reception.
- Second 7-second capture `/tmp/aioc_rx_probe_second_20261205_140033.wav` succeeded: AC-corrected RMS approximately **-71.6 dBFS**, mean about -90 16-bit LSB, only 7 distinct codes. **No clear active RX audio was observed**; likely quiet/squelched source or unverified physical radio path.
- Neither capture sent audio, opened the serial interface, set PTT, or wrote firmware.
- PipeWire/PulseAudio via `pactl` was unavailable in the remote command session, but direct ALSA worked.

## Repeat test with K6 squelch open — 14:02 PST

The operator confirmed the squelch was open. An additional 8-second capture, `/tmp/aioc_rx_e6af84bd_20261205_140253.wav`, completed successfully at 48 kHz, 16-bit mono. AC-corrected RMS was **-70.02 dBFS**, with a strong DC bias around -87 LSB; this is essentially silent, not the broad noise typically expected from an open FM squelch. The AIOC ALSA input capture switch was on and its capture volume was at the maximum setting (0 dB). This rules out host-side muting as the obvious issue, but does not prove whether the source is physically attached or correctly configured.

Next non-destructive physical checks: ensure both 2.5/3.5 mm radio jacks are fully seated; increase K6 hardware volume moderately while receiving open-squelch hiss; confirm the squelch noise is audible on the accessory speaker path, not just the internal speaker. The AIOC maker specifically identifies intermittent jack seating as a common audio problem. The AIOC hardware/firmware also has adjustable input gain; determine device configuration before treating a low RX level as definitive evidence of a hardware defect. Do not key PTT while troubleshooting this RX-only gate.

## Repeatable safe checks

```bash
cd /storage5/dev/flux-tx35-driver-20261201
python3 tools/k6_aioc_probe.py
python3 tools/k6_aioc_probe.py --serial e6af84bd --capture-seconds 5
python3 tools/k6_aioc_probe.py --json
```

The probe resolves the ALSA card by USB physical device and serial number on every run. It supports multiple connected AIOCs by selecting `--serial`. It **never** touches USB serial, HID, PTT, audio output, or the radio firmware.

## Next gate

With the K6 physically connected and in RECEIVE with the squelch opened (or on a known audible local signal), record another 5–10 seconds and verify nontrivial AC audio. Before any TX test, verify the radio is on a dummy load, check AIOC firmware/PTT polarity, scope audio output level, and only then enable PTT via controlled explicit instructions. Do not use generic serial-open operations to test the port until the AIOC DTR/RTS initial state is constrained.

Reference: https://github.com/skuep/AIOC/wiki/Getting-Started
