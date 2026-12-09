# UV-21 Pro V4 — Flux RX-only physical smoke-test checklist

Current status (2026-12-08): **physically flashed and booted** on UV-21
Pro V4 HW V01 as build flux-c71902a8. Signed RAM modules and RSSI were
measured on the physical radio; actual VFO keys, speaker sound, AUTO
squelch audibility and full shutdown/rollback are still unverified.
See docs/uv21-flux-rx-hardware-20261208.md for all physical readings.
The radio displayed 2/4 battery bars at first boot while charging.
No additional firmware flash is required for the remaining RX tests.

## Identity and safety preflight

- Board under test is the UV-21 Pro V4 hardware V01 (stock V0.06),
  AT32F421 MCU ID 50020100, RF readback 4829; other UV-21 boards
  may be different.
- Verify that the old Prolific programming lead is the UV-21 cable,
  not either K6/AIOC. Resolve the USB by-id link and confirm ttyUSB.
- Observe actual battery status before prolonged physical tests.
  The first flash is complete; do not re-enter the bootloader for
  ordinary listening tests.
- Keep factory MCU and NOR backups, earlier known-good custom Flux
  image, and recovery commands. Factory first-page recovery is unverified.
- Verify candidate receipt, SHA256, ELF, build ID, RAM/flash limits,
  RX-only flag. Bundle must not expose private signing key bytes.
- Do not transmit, write NOR, change calibration, or flash K6 firmware.

## Receive-only smoke-test sequence

1. VERIFIED by serial: build flux-c71902a8, rx_only=1,
   nor_read_only=1, RF ID 4829, calibration applied=1, boot done,
   flux home. MANUAL PENDING: display appearance, backlight
   60-second default and theme switching.
2. VERIFIED by UART: flux health adc=2561 bars=2 valid=1
   mon=0 mode=0 on first boot. MANUAL PENDING: visible battery
   label. Raw ADC is not calibrated voltage.
3. VFO: A/B, VFO/MR to TUNE, UP/DOWN in 5/10/25 kHz increments,
   six-digit direct entry (e.g. 162550), MENU save, # backspace,
   EXIT cancel; verify the same frequency after entering SURF.
4. VERIFIED: short RSSI samples via signed RAM modules; 162.550 MHz
   at -72.5 dBm median and 439.500 MHz at -119.0 dBm median.
   Front-end modes compared and mode 1 restored. BK PA control read
   back 0x0022 (OFF), with audio output muted at 0x6040.
   Important: wide
   VHF frequencies around 146–163 MHz read about -80 dBm,
   so they cannot yet be assumed to be the true noise floor.
   NEXT: compare antenna connected vs disconnected. RX AUDIO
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
