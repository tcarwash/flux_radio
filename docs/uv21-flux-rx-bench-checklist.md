# UV-21 Pro V4 — Flux RX-only physical smoke-test checklist

Current status: **offline candidate**, not yet tested on the physical UV-21.
Keep the radio charging; do not flash this image until the operator
chooses to conduct a physical RX test.

## Identity and safety preflight

- Board under test is the UV-21 Pro V4 hardware V01 (stock V0.06),
  AT32F421 MCU ID 50020100, RF readback 4829; other UV-21 boards
  may be different.
- Verify that the old Prolific programming lead is the UV-21 cable,
  not either K6/AIOC. Resolve the USB by-id link and confirm ttyUSB.
- Confirm charging is complete before entering bootloader mode.
- Keep factory MCU and NOR backups, earlier known-good custom Flux
  image, and recovery commands. Factory first-page recovery is unverified.
- Verify candidate receipt, SHA256, ELF, build ID, RAM/flash limits,
  RX-only flag. Bundle must not expose private signing key bytes.
- Do not transmit, write NOR, change calibration, or flash K6 firmware.

## Receive-only smoke-test sequence

1. Check boot banner includes build=flux-... rx_only=1 nor_read_only=1,
   RF ID 4829, boot done, flux home. Check screen, backlight default
   60 s, and themes; boot alone does not prove speaker functionality.
2. Check serial flux health adc=N bars=B valid=V mon=0 mode=0;
   verify battery bar label with real factory thresholds. Do not
   infer actual battery voltage from ADC counts.
3. VFO: A/B, VFO/MR to TUNE, UP/DOWN in 5/10/25 kHz increments,
   six-digit direct entry (e.g. 162550), MENU save, # backspace,
   EXIT cancel; verify the same frequency after entering SURF.
4. On a quiet antenna receive channel, log RSSI floor. RX AUDIO
   starts OFF; amp must be muted. Select MON for manual open-squelch
   FM receiver audio. Note any pops, hiss, level surprises or resets.
5. Cycle RX AUDIO to AUTO; starting threshold is estimated -100 dBm,
   6 dB hysteresis, 2 RSSI samples to open and 3 to close. Compare
   known receive signals, log flux rx squelch open=... transitions.
   In AUTO, # cycles -110/-100/-90 dBm thresholds. If it stays open
   on noise, select a stricter threshold or OFF.
6. With MON or AUTO active, open WATERFALL. Flux must release audio
   during scanning and rearm afterward. Switching VFO with AUTO
   must close before retune and debounce the new receive frequency.
7. EXIT to SURF and verify the existing SURF functionality. Flux
   must relinquish monitor control; SURF may open its own speaker.
8. Check normal power switch behavior, serial diagnostics and absence
   of PA activation. Do not use PTT/on-air tests in this phase.

## Result template

Board / radio serial:
Boot build ID:
Firmware SHA256:
Battery raw ADC / bars / valid:
Quiet channel frequency + observed RSSI dBm:
Strong RX frequency + observed RSSI dBm:
MON audio quality (hiss, pop, volume, distortion):
AUTO threshold / open / close behavior:
VFO and SURF handoff result:
Audio while scanning / restoration afterward:
Display/backlight behavior:
Resets or RF anomalies:

## Failure criteria and fallback

Treat the candidate as emulator-only until the checks are observed.
Stop on repeated reset, stuck audio, lost VFO/keyboard events, bad
power-off, PA register change or unexpected amplification. Return to
the earlier verified Flux theme image using the proven KDH method
only after validating image identity and cable/port. This does not
promise byte-identical factory firmware recovery.

The software checks include a full real-firmware emulator test,
K6 regression suite, no NOR/TX path, shared squelch unit tests, and
a deterministic synthetic RSSI laboratory simulation.
