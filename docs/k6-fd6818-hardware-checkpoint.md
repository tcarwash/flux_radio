# Orange-backlit K6 V0.22 — physical original FD6818 hardware

**Date:** 2026-12-08. **Status:** actual read-only diagnostic code
executed; not a production Flux target, no transmit authorization assumed.

Device: orange backlit, factory V0.22 K6; second All-In-One-Cable
`usb-AIOC_All-In-One-Cable_2bbaa2ec-if04` currently ttyACM2, separate
from the first FD6818B Flux K6. No opening of either radio.

## Evidence and reproduction

* Stock CPS ident `PROGRAMBF-K6PROU`, factory V0.22. Two identical
  reads of all 64 KiB accessible through CPS, calibration unmodified.
  Private snapshot `~/radio-backups/k6-orange-v022/cps-full-20261208-183057`.
* KDH bootloader returns `AA 01 06 00 00 C4 14 EF`: valid
  CRC-16/XMODEM handshake ACK. K6 application begins at 0x08002000,
  not the UV-21's 0x08001000. On the spare AIOC, unpaced 1032-byte
  package frame returned E1 even when the declared count was increased
  from 1 to 113. Correct K6 package ACK was obtained by writing 32-byte
  chunks with 500 μs spacing. The cause of this timing sensitivity has
  not been characterized at the electrical/USB level. Keep pacing in
  any future K6 AIOC flasher rather than calling E1 a chip mismatch.
* Compiled one-page diagnostic `radios/k6/dumper` 911 bytes, SHA256
  `ce036b7fb5f1baf400eebd60a17498037d2143e171d4f5d40ed6aebce4998a7e`.
  It runs physically and prints banner `flux k6 dumper 1`.
  An opt-in, SHA-gated and port-locked paced research flasher lives
  in `tools/k6_boot_paced.py`; dry-run by default.
* **RF register 0x00 reads 0x4819**, three times, confirming FD6818.
  Jeff's upstream Blowfang K6 also read 0x4819, whereas our main Flux
  K6 reads 0x4829 (FD6818B).
* External NOR JEDEC `20 40 15` (2 MiB), same as Jeff's reference.
  Its 95-glyph CRC-32s reproduce Jeff's documented values:
  8×16 98F0C02B; 5×7 07ACB73C; 6×12 AFF16628.
  These are direct physical readings; the screen controller itself
  has not been independently identified. The SC5260 profile remains
  a conservative preview assumption.
* The first full SPI image is populated with stock fonts in
  0x010000-0x08FFFF, a 1024-byte boot image at 0x0C0000, and
  nonblank factory content/voice prompts through 0x14FFFF.
  Sectors 0x150000-0x1FFFFF are blank. Do **not** assume the
  Flux module-store area starting at 0x0F0000 is expendable:
  on this original stock image it overlaps populated vendor
  resources. A future conversion needs an explicit migration
  and retention plan, not a silent first-boot format.
* The 128 KiB MCU flash's first read contains the original 8 KiB
  bootloader; page 0 of the application reads back as the 911-byte
  diagnostic plus padding. Stock code remains in subsequent pages
  (74 of the 120 app pages are nonblank, including our page).
  The original **first application page is irrevocably missing from
  this readback**, until reconstructed from a matching stock source
  or independently recovered. Do not call this an exact V0.22 backup
  or claim a factory restore path.
* The NOR and MCU read tool is `tools/k6_orange_dump.py`. It sends
  only T/I/F/S, validates every CRC and monotonically increasing
  address, writes backups to private files, and compares two complete
  passes. No RF register writes, RF TX, NOR writes or MCU writes.
  **Completed:** two independent 128 KiB MCU reads and two independent
  2 MiB SPI reads are byte-for-byte identical with all frame CRCs and
  sequence addresses checked. MCU SHA-256:
  `e1ba842d5a0ef53018651821dee01ffd656827518e91905742fc63d5c39c02fe`.
  SPI SHA-256:
  `6ee83d2152ba028a646d2dc9e1837476447217b4d978b2d31aeffeeea89639de`.
  See private `~/radio-backups/k6-orange-v022/firmware-full-20261208-1852`.

## Candidate original-chip firmware baseline (no physical flash)

Original Aura master pinned at
`edf3b98c3528f909b0e0f4dda80142a70c194ff0`, isolated worktree
`/storage5/dev/aura-k6-fd6818-reference-20261208`.
`cargo +stable build --release --target thumbv6m-none-eabi --offline`
successfully produced a 115,236-byte binary, leaving 7,644 bytes
under the nominal 122,880-byte application cap. This is an unmodified
upstream *reference*, not Flux. The local K6 emulator with FD6818
register-zero model and a copy of the radio's SPI flash ran 900,000
instructions without a CPU fault, produced 1,060 LCD SPI operations,
and issued 41 RF register writes **in simulation only**. The
emulator does not validate the real RF/audio pins. Do not flash the
unmodified image to the radio without a separate validation decision.

Next firmware work: port common Flux host code to the pinned original
FD6818 driver, preserve the distinct RF capability/ABI gates, measure
headroom, then validate an RX-only minimal image and physical screen.
Do **not** use an FD6818B build merely because the device says K6.

The original Flux K6 and the UV-21 are intentionally excluded from
this worktree and from all bench calls.

## RX-only Flux integration / safety checkpoint

Branch `research/k6-orange-dumper-20261208`, commit `eb431b39`,
added a separate pinned original Aura source-archive builder, the portable
Flux C receiver scan adapter compiled and linked to native Rust,
a diagnostic emulator CLI and gated Flux target registration. The
result is a 5,300-byte Cortex-M0 application at 0x08002000,
SHA-256 `67630cd626e7b4bf8b164544a5931e924f1a6e4bcc5a312b725c716ae6dcf128`.
Remaining nominal app flash 117,580 bytes. The app has no NOR
module, storage formatting, PTT/TX or display code. It reads ID
0x4819 before init; 0x4829/FFFF refuse RX. Real FD6818 init and
PLL code run through a 136-174MHz-guarded C Flux scan interface
to sample 162.550MHz wideband RSSI, with serial telemetry. The
emulator replays the radio's private NOR image without flash writes,
no REG30 transmitter state or SPI1 operations, and gets expected
synthetic -70dBm from REG67. **RX-only app has NOT been physically
flashed.** The installed hardware still has the 911-byte dumper.

Focused new and shared tests passed (54/54), but broad legacy K6
tests remain partially red: 55 passed / 9 skipped / 6 failed,
including four existing SURF timing/peak cases (one independently
reproduced on pre-change baseline) and two parity import failures
due to missing Python `soundfile`.


## First physical Flux receiver boot

The dedicated FD6818 RX-only image was physically flashed **after
explicit owner authorization** to the orange K6 via the spare AIOC.
The 6, numbered, 1KiB bootloader data packets were CRC-framed,
32-byte paced and all acknowledged. Raw post-END console confirmed
`FLUX K6 FD6818 RX ONLY`, `CHIP 4819`, and
`RX START 162550000` followed by live RSSI (roughly -110dBm).
A subsequent **read-only** serial observation captured 45 RSSI samples
(range -115..-107, median -109) without reprogramming. The new image
has no TX, NOR access, display, keypad or speaker functions.
The live RSSI is a rough estimate and does not yet prove NOAA
reception or actual receiver calibration.

The private UART transcript and receipt are under
`~/radio-backups/k6-orange-v022/firmware-full-20261208-1852/rx-only-first-flash/`.
Sanitized metadata in
`radios/profiles/receipts/k6-fd6818-rx-first-hardware.json`.
The first six original K6 application pages are now overwritten;
stock restoration remains unverified. Physical NOR readback after
flashing is unavailable, but neither compiled firmware nor emulator
exercises an NOR writer. **No UV-21 or FD6818B K6 interaction
occurred** in this thread.


## Second physical boot: LCD + RX

The first RX firmware intentionally left the screen blank. A
screen-enabled 12,760-byte isolated build using original Aura's
SC5260 driver and backlight control was then flashed to **only**
the orange FD6818 via spare AIOC ttyACM2. Thirteen of thirteen
1KiB data frames were CRC-ACKed using 32-byte paced writes;
console printed `FLUX K6 FD6818 RX LCD`, `LCD INIT`,
`LCD DRAW INITIAL`, `CHIP 4819` and continuous
`RX START 162550000` RSSI values. Independent read-only UART
capture produced 38 RSSI samples from -101 to -98 estimated dBm.
Emulator decoded 908 visible pixels with backlight PF7 asserted,
no external SPI NOR requests and no TX state writes. **The user
subsequently confirmed the physical orange K6 screen looks good**;
this closes the LCD visibility check based on owner observation
rather than a remotely captured photo. Keypad, audio and actual
receive demodulation remain untested.
Evidence receipt:
`radios/profiles/receipts/k6-fd6818-rx-lcd-first-hardware.json`.
