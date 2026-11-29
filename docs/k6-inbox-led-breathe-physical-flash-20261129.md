# K6 native Inbox breathing: physical flash and serial smoke test (2026-11-29)

## Result

**New firmware successfully flashed and booted.**
The actual white-flashlight PWM waveform has NOT been optically measured,
so the breathing animation's visible frequency, brightness and manual
override remain to be physically checked. The prior physical VFO unread
badge issue also remains unresolved: screenshots before/after injection
were byte-identical. The native Inbox serial notification itself was
successfully created and deduplicated.

The radio was left in **idle RX with PTT off**, on its VFO screen, with
`SERIAL TEST 1` **unread**. Cooperative bench lock released.

## Exact build

- Source commit: `f6f77412`, `fix/module-hotkeys-20261129`.
- Image: `.local/inbox-led-breathe/flux-inbox-led-breathe.bin`
- SHA256: `01ce4fb1f08741db12a201dd4bf9fc7af1a465df6d88dab5897a57d276914dde`
- Exact linked build ID: **`2c15506345181078`**
- Image size: 121,756 bytes, 1,124 bytes free.
- Previous running build: `b13356fe73ae0e4d`, native Inbox serial
  diagnostic without flashlight breathing.
- Exact-image audit, LED PB7 Unicorn/MMIO test, serial Inbox lifecycle
  emulator and memory gates were verified before flashing.
- White flashlight is **GPIOB PB7**, not the separate LCD backlight
  at GPIOF PF7, nor the radio's TX/RX indicators.

## Procedure and evidence

1. On host `tyler-ldesktop`, preflight serial status reported
   battery 7.81 V, RX standby idle, TX false, VFO A 446.000 MHz USB,
   B 446.000 MHz FM, current build `b13356fe73ae0e4d`,
   20 KUL2 objects.
2. Acquired `~/.cache/flux/bench.lock` nonblocking and held it
   across all radio operations.
3. Captured read-only exact preflash SPI snapshots:
   - Factory calibration 0x0000f000, 4,096 bytes,
     SHA256 `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4`.
   - Packed library 0x00110000, 524,288 bytes,
     SHA256 `b30264cf776ef5f7f8db86896ef31ef134dc898f672f55de669be17997167ead`.
4. Ran
   `python3 tools/k6_install.py --port /dev/ttyUSB0 flash .local/inbox-led-breathe/flux-inbox-led-breathe.bin`.
   Device entered stock UPDATE mode; tool wrote **119/119 KiB**,
   reported restart, exit code 0. No manual power-cycle.
5. Live installer status after reboot confirmed **exact build ID
   `2c15506345181078`**, storage protocol 5, 20 objects with
   identical occupancy.
6. Independently read back calibration and packed library via live
   serial. Both matched the **fresh** preflash snapshot byte-for-byte.
7. Sent `LiveLink.inbox_test(1)`: response
   `{"message":"SERIAL TEST 1","result":"created","ram_only":true,
   "transmits":false,"spi_writes":false}`. Repeated the same command:
   `result="duplicate"`.
8. Captured VFO screenshots before and after the notice; **identical**,
   reinforcing the separate physical unread-badge gap already observed
   on the previous build. The earlier firmware showed Inbox details on
   the LCD, but this session did not enter Inbox or acknowledge it.
9. Final live status: RX idle, transmitting false, battery 7.81 V,
   VFO A 446 MHz USB and B 446 MHz FM; no RF transmission.
   Explicitly released the bench lock; PTY exited cleanly.

## Logs / privacy

All diagnostic outputs are local to the isolated worktree under the
Git-ignored `.local/inbox-led-breathe/` directory:

- `physical-flash.log`
- `physical-preflash-status.json`
- `physical-postflash-status.json`
- `physical-postflash-inventory.log`
- `physical-after-notice-status.json`
- `physical-vfo-before-notice.bin`
- `physical-vfo-after-notice.bin`
- `physical-preflash-calibration.bin` (private)
- `physical-preflash-packed-library.bin` (private)

Do not commit or share the private binary snapshots.

## Hands-on next

Observe the **white flashlight**: a 4-second quadratic inhale/exhale
with max 20%-duty approximately 1kHz PWM is expected while
`SERIAL TEST 1` is unread. Use the actual assigned LIGHT
side-key/action to turn the flashlight steady on, then off;
notification breathing should resume. In the Inbox press physical
MENU to acknowledge; breathing should stop; press # to dismiss.
The TX red indicator and LCD backlight must remain independent.

If brightness appears excessively bright, duty flickers/stutters,
the flashlight is stuck, or the radio becomes unresponsive, don't
qualify the LED; record the symptom and inspect timing/ownership
offline. No hardware PWM, RF/PTT, timer-resource concurrency or
power-cycle clear test is claimed by this report.
