# Native Inbox diagnostic: physical K6 flash and serial acceptance (2026-11-29)

**Result:** Flashed successfully, normal RX boot and serial notification display verified.
**Open issue:** no visible unread indicator on VFO after creating a notice.
**Still open:** local membrane-key ACK/dismiss and power-cycle volatility test.

## Scope and custody

- Host: `tyler-ldesktop`. Cable: `/dev/ttyUSB0`.
- Session used the nonblocking cooperative `~/.cache/flux/bench.lock` and
  held it through snapshots, flash, injection, screen verification and final
  idle status; lock **released** on successful completion.
- Source commit before flash: `3c291845` on
  `fix/module-hotkeys-20261129`.
- Previous running radio firmware: `676cfb022a3e5b63` (standard, no Inbox).
- Previous preflash state: 7.8 V, idle RX, PTT off, VFO A **446 MHz CW**,
  VFO B **446 MHz FM**, A master. The existing KUL2 directory contained
  20 objects, including unknown legacy entries. No installed modules were
  executed.

## Exact firmware flashed

- Image: `.local/inbox-serial-test/flux-inbox-serial-test.bin`
- SHA256: `c9bf8d8e88290323d6bd56c5743c365b6c68cc765fa50e5a55fb11bf6e05a455`
- Build ID: **`b13356fe73ae0e4d`**
- Size 121,344/122,880 bytes, 1,536 bytes flash free, 356 RAM0 bytes
  free. Opt-in serial diagnostic, native Inbox, Designer, Scan, FSK RX,
  no optional FSK config controls, no raster splash; signed loader not
  required for this CRC-only test image.
- Prior to touching the radio, the exact binary SHA256, file size,
  build ID, 5/5 exact-image native Inbox emulator suites and separate
  true USART1/Inbox serial emulator were reverified.
- Flash command used the existing `k6_install.py flash` workflow,
  seamlessly entered the stock UPDATE bootloader, wrote **119/119 KiB**
  successfully, issued restart and exited code **0**. No physical
  power-cycle needed.
- Log: `.local/inbox-serial-test/physical-flash.log`.

## Storage preservation

Before flashing, the radio was idle/PTT off. Read-only, exact preflash
snapshots are saved under `.local/inbox-serial-test/` (ignored by Git):

| Region | Address | Bytes | SHA256 | After flash |
| --- | --- | ---: | --- | --- |
| Factory calibration | 0x0000f000 | 4096 | `bf770e495c9ef3ad3fd7ef7244dbff16e7180b814b2c4fa948153336326785a4` | Exact byte match |
| Packed user library | 0x00110000 | 524288 | `b30264cf776ef5f7f8db86896ef31ef134dc898f672f55de669be17997167ead` | Exact byte match |

The postflash KUL2 inventory still listed **20 objects** with unchanged
allocated/free/padding/payload statistics. No SPI write, module
installation/removal, module execution or RF transmit command was run.
Do not commit these binary snapshots.

## Radio boot, serial command and LCD

- After reboot, live status was responsive and installer status reported
  exact build ID `b13356fe73ae0e4d` (protocol 5). Battery 7.8 V,
  idle RX, PTT off. Both frequencies remained 446 MHz.
- VFO A restarted into saved **USB**, rather than its immediate
  preflash **CW**. This is consistent with previously observed
  reboot/settings persistence; VFO A mode was not silently changed
  via serial. B remained FM.
- Sent `inbox-test --number 1` via the normal live cable protocol:
  response **created**, RAM-only, no RF/SPI. Sent it a second time:
  response **duplicate** (correct idempotence).
- Navigated via serial virtual keys MENU, DOWN, DOWN, MENU to native
  Inbox. Captured real 128×64 LCD display showed:
  **`INBOX 1/1`**, **`NEW 1`**, **`MESSAGE`** and
  **`SERIAL TEST 1`**, plus key labels `MENU ACK`,
  `# DELETE`, `UP/DN`, `EXIT BACK`. This is actual radio display
  evidence, not an emulator screenshot.
- Remote synthetic MENU and # while Inbox open were explicitly
  rejected with an unsupported-command response, so no notice was
  acknowledged or deleted. Serial EXIT twice returned to normal VFO.
- **Unexpected:** normal VFO screen capture was byte-identical before
  and after publishing a new unread notice, including after 0.7 s.
  This contradicts the expected unread badge on the VFO. The Inbox
  itself displayed NEW 1 correctly. Diagnose badge rendering/refresh
  before marking VFO indication qualified.
- Final live status: idle RX, PTT off, master A at 446 MHz USB,
  B at 446 MHz FM, ~7.8 V. The bench lock was released.

Evidence captured under `.local/inbox-serial-test/`:
`physical-preflash-status.json`, `physical-postflash-status.json`,
`physical-postflash-inventory.log`,
`physical-after-notice-status.json`,
`physical-vfo-before-notice.bin`,
`physical-vfo-notice-delayed.bin`,
`physical-inbox-display.bin`, `physical-final-vfo-screen.bin`
and the private calibration/library snapshots. LCD .bin files are the
page-major 1024-byte 128×64 screenshot format.

## Next hands-on acceptance

**Leave `SERIAL TEST 1` unread until the user tests it.** On the radio,
press MENU, DOWN, DOWN, MENU to open INBOX. Confirm the displayed message.
Press physical MENU once to ACK; it should show zero NEW while retaining
the notice. Press physical # to DELETE, then EXIT twice to VFO.
Afterwards we can inject further test numbers and check queue order,
physical buttons, unread badge fix, and that RAM notices vanish after
a power cycle. None of those remaining physical tests is recorded as
passed by this report.

The radio is on the diagnostic build. This is a successful bounded
hardware flash and serial-display smoke test, **not** a full firmware
or physical Inbox lifecycle qualification.
