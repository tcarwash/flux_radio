# UV-21 Pro V4 — physical RX Flux bring-up

Tested 2026-12-08 around 20:34–20:39 PST, on the operator's UV-21 Pro
V4 (HW V01; stock identification V0.06) via its Prolific K-plug USB
serial cable, not the K6 AIOCs. The radio was on its charging setup.
No PTT, on-air transmission, external NOR writes or factory edits
were requested or performed.

## Verified firmware installation

The signed-module key was selected by matching the checksum of the
previous successful physical theme-image installation; the key bytes
were never saved in the test artifacts. The KDH bootloader was entered
with the already-implemented serial command 42 and acknowledged the
handshake. All 34 of 34 pages completed successfully.

- Firmware build: flux-c71902a8
- Unkeyed image SHA-256:
  761143ecb5419155980a91f458fa0628823d5e31e939afe93a39c6b626d4a2a8
- Boot banner: rx_only=1 nor_read_only=1, RF ID=4829,
  calibration applied=1, boot done, flux home.
- Battery observed at boot: ADC 2561, factory threshold bars=2/4,
  valid=1. Raw values are not calibrated volts or charge percentage.
- Audio state after boot: mon=0 mode=0 (muted, OFF).
- Last previously proven rollback image: flux-theme-candidate-20261208,
  SHA-256 774ddb571123d405c28c6526e7dac6e4f821f3d6a5192eb7b9a33730a933e847.
- Hardware proof logs: private
  /home/tyler/radio-backups/uv21-pro-v4/flux-auto-rx-firstboot-hpJzR7B8

## Signed U2M RAM module validation

Live serial command um ? answered:
  um abi=2 room=3000 stk=0850

The signed rssimon module was built under the pinned upstream U2M
Cortex-M4 source, uploaded to the radio's module RAM and completed
successfully. No signing key was disclosed to the logs. The module
retuned receive only, read the BK4829 RSSI register, then returned
to the SURF session. Each 2-second run returned 20 lines and
um end 00000014; shorter runs returned 10 lines. Stack spare after
these modules was 0x0800. This verifies physical module execution,
but not full end-user catalog installation or persistent modules.

### Observed radio RSSI, not necessarily environmental noise floor

| MHz | Median dBm | Samples |
| --- | ---: | ---: |
| 146.520 | -81.75 | 10 |
| 160.550 | -79.0 | 10 |
| 162.450 | -78.0 | 20 |
| 162.550 | -72.5 | 20 |
| 162.650 | -77.75 | 20 |
| 163.550 | -77.75 | 10 |
| 433.500 | -118.0 | 10 |
| 439.500 | -119.0 | 20 |

162.450 is itself an NOAA weather channel; it must not be labeled a
quiet off-channel reference. The VHF floor-like readings remain elevated
over a broad range, while UHF reads about -118 to -120 dBm. The test
does not establish what antenna was connected, whether local RFI is
present, or the BK RSSI calibration error. The strong 162.550 signal
is only 5–10 dB above some neighboring VHF readings. Do not conclude
that the receiver's hardware noise floor is -79 dBm from these samples.

At the present AUTO squelch presets (-110/-100/-90 dBm), these VHF
readings would exceed every opening threshold. The current software
cannot reliably distinguish a useful VHF signal from the elevated
background using RSSI alone. Keep AUTO experimental and default OFF.

## Four-mode receive front-end comparison (physical U2M module)

A new read-only bench front-end probe exercised the exact upstream
front_end(mode step) callback, selecting each of the four documented
receive paths before retuning and sampling. No RF PA writes were made.
Its 16 observations, and final output restored=1 rows=16,
confirm the radio was returned to its original mode 1.

| Mode | 146.520 MHz | 162.550 MHz | 163.550 MHz | 439.500 MHz |
| --- | ---: | ---: | ---: | ---: |
| 0 | -144.0 | -136.5 | -141.5 | -148.5 |
| 1 (default) | -82.5 | -72.5 | -79.0 | -120.0 |
| 2 | -129.0 | -128.0 | -127.5 | -96.0 |
| 3 | -84.0 | -72.5 | -78.5 | -118.5 |

Modes 1 and 3 maintain VHF response and are consistent with the
upstream default front-end configuration. Mode 2 dramatically
attenuates VHF while bringing up UHF background, and mode 0
attenuates both. These readings show that the switch changes the
front-end signal path and that restoring mode 1 matters. They
do not isolate why VHF mode-1 RSSI is so elevated.

The experiment is reproducible using:
  radios/uv21-reference/bench_front_end_probe.c
and its emulator test:
  tests/test_flux_uv21_front_end_probe.py

## What remains unverified

- Actual sound output, loudness, hiss, pops and the physical volume pot.
- Keypad-driven VFO A/B, tuning and direct-entry operation on hardware.
- Audible MON and automatic squelch gate transitions; these passed only
  emulator tests, not a human hearing test on the physical radio.
- VHF signal/noise baseline with antenna disconnected and alternative
  antenna, or compared against a colocated reference SDR.
- Battery voltage and end-of-charge condition.
- Radiated output power/spectrum measurements; the receiver PA-off
  register was verified by readback, but no TX test was performed.
- Power-switch shutdown and a physical SURF -> Flux long-0 return.
- A complete persistent module-installation and catalog experience.

Recommended next scientific test: compare 146.520, 162.550 and 163.550
with antenna attached versus disconnected, using the same mode 1.
If the VHF readings remain -80 dBm disconnected, investigate gain,
local digital noise, and BK RSSI behavior rather than adjusting squelch
to a presumed external RF baseline. Do not require more live RF tests
during low battery; this session showed only 2/4 bars.

## Checkpoint

- The actual radio was flashed and booted successfully with Flux
  build flux-c71902a8, key preserved.
- Short signed U2M receive modules ran successfully, restoring mode 1.
- The live module tool returns control to SURF. Holding 0 (the
  existing firmware shortcut) returns to Flux home.
- Remaining manual validations should precede normal-use release.

## Additional physical receiver-register snapshot

A signed read-only U2M module (bench_rx_registers.c) reported these
values from the physical BK4829 after the RF front-end test:

- Chip ID REG_00: 0x4829.
- PA control REG_36: 0x0022, the expected PA OFF value.
- AF output REG_47: 0x6040, muted.
- Audio-gain REG_48: 0xB3FF.
- Receiver control REG_30: 0xBFF1.
- Front-end mode: 1 (restored).
- Receiver home: 439.500 MHz.
- Module return: 0, stack spare: 0x0800.

This is a hardware register readback, not a radiated RF measurement.
No software audio-gain adjustment or transmitted-signal test occurred.

## Antenna-disconnected follow-up (20:48 PST)

Operator confirmed antenna removed. Same signed rssimon module, mode 1,
20 peak-of-10 RSSI samples per frequency over two seconds; no TX or flash.
Comparison uses the earlier measurements (antenna state not explicitly
recorded then); it is not a simultaneous or calibrated RF comparison.

| MHz | Earlier median dBm | Disconnected median dBm | Reduction dB |
| --- | ---: | ---: | ---: |
| 146.520 | -81.75 | -126.0 | 44.25 |
| 160.550 | -79.0 | -113.75 | 34.75 |
| 162.550 | -72.5 | -114.5 | 42.0 |
| 163.550 | -77.75 | -118.5 | 40.75 |
| 439.500 | -119.0 | -142.0 | 23.0 |

All five modules returned 20 samples and stack spare 0x0800. Final
register probe confirmed RF=4829, PA=0022, AF=6040, gain=B3FF,
mode=1, REG30=BFF1 and home 439.500 MHz. Raw logs are private at
`~/radio-backups/uv21-pro-v4/antenna-off-vzXDaBLG`.

The substantial reduction argues against a fixed RSSI offset or wholly
internal noise as the sole explanation. Antenna-coupled interference,
strong-signal overload, and direct RF remain candidates. Open antenna
port is not a calibrated 50-ohm noise measurement. Repeat with antenna
reattached under the same conditions and use a reference receiver if
possible; do not change the front-end or squelch defaults yet.

## Antenna reattached (20:51 PST): controlled A/B

Operator confirmed antenna reattached. Same five frequencies, 20 samples
per frequency, same signed module, no firmware or calibration changes.

| MHz | Off median dBm | On median dBm | Increase dB |
| --- | ---: | ---: | ---: |
| 146.520 | -126.0 | -81.0 | 45.0 |
| 160.550 | -113.75 | -79.0 | 34.75 |
| 162.550 | -114.5 | -73.5 | 41.0 |
| 163.550 | -118.5 | -78.0 | 40.5 |
| 439.500 | -142.0 | -117.5 | 24.5 |

All five runs completed; final register diagnostic confirms PA=0022,
AF=6040, mode=1, home 439.500 MHz and stack spare 0x0800. Raw evidence:
`~/radio-backups/uv21-pro-v4/antenna-on-UMb06TZo`.

VHF values returned within 1 dB of the initial survey. The elevated RSSI
is reproducibly antenna-dependent, not a fixed offset. This does not
rule out receiver overload, gain misconfiguration or antenna-coupled
local digital noise. Keep mode 1 and AUTO experimental until a reference
receiver or controlled attenuation test distinguishes these mechanisms.
