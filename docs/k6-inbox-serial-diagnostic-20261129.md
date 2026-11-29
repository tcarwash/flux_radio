# Flux FD6818B — opt-in serial Inbox diagnostic candidate (2026-11-29)

This is an **offline-built lab image** for exercising the existing native
four-slot RAM Inbox using the real live serial protocol, screenshots, and
physical keypad interactions. **It has NOT been flashed to the radio.**
The currently running, user-tested standard firmware is still build
`676cfb022a3e5b63`.

## Build and ownership

- Source branch: `fix/module-hotkeys-20261129`, containing the
  native Inbox and SURF conditional-hotkey changes.
- Generated Aura source: pinned at
  `c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac`, separate detached
  `firmware/k6-aura/build/aura-fd6818b-port`.
- Selected diagnostic flags: `K6_NATIVE_INBOX=1`,
  `K6_INBOX_SERIAL_TEST=1`, `K6_LIVE_SERIAL=1`,
  `K6_REMOTE_UI=1`, `K6_INBOX_HEADROOM=1`,
  `K6_DESIGNER_SERVICE=1`, `K6_SCAN_SERVICE=1`,
  `K6_FSK_RX_SERVICE=1`, `K6_MODE_REGISTRY=1`,
  `K6_PACKET_MAILBOX=1`, `K6_RAM0=stack`,
  `K6_FONT_SUBSET=1`, and the normal saved user bank/cable services.
  **Diagnostic compromises:** `K6_CONFIG_FSK=0` (omits the optional
  FSK configuration controls, not the FSK receiver service) and
  `K6_RASTER_BOOT=0` (uses the non-raster splash).
  Sotto and OTA are off; no experimental RF modem was added.
- Image:
  `.local/inbox-serial-test/flux-inbox-serial-test.bin`
- ELF:
  `firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura`
- Exact SHA256:
  `c9bf8d8e88290323d6bd56c5743c365b6c68cc765fa50e5a55fb11bf6e05a455`.
- Build ID: **`b13356fe73ae0e4d`**.
- 121,344 bytes used / 122,880 limit; **1,536 bytes free**,
  356 RAM0 bytes free, 5,240 reserved main-stack bytes,
  11,776-byte module arena, one 976-byte C API27/Inbox resident,
  six API27 callbacks.
- The strict native link gate passed, including 512-byte minimum flash reserve.
  The image is a CRC-only lab build, not a signed or hardware-qualified release.
- Offline evidence:
  `.local/inbox-serial-test/native-inbox-link-gate.json`,
  `.local/inbox-serial-test/fullboard-serial.json`, and
  `.local/inbox-serial-test/exact-image-audit.json`.
  **The full exact-image native-Inbox profile passed** all five required
  emulator checks: local Inbox ACK/dismiss, trusted failed-packet dedup,
  six API27 module/AFSK/KISS/serial workloads, virtual KUL2
  install/readback/remove, and five programmable hotkey/menu cases.
  Minimum sampled main stack margin was **2,616 B** in module workloads
  and **2,072 B** in cable workloads. The focused unit sweep passed
  **47 tests**, with **1** optional exact-image test skipped.
- Rebuild (offline, only in the designated detached generated Aura
  checkout): `sh tools/k6_inbox_serial_build.sh`. This script resets
  **only** the generated detached Aura checkout, not Flux's main tree;
  it does not use a radio. Review it before rebuilding from another
  generated source location.

## Test-only serial command

`K6_INBOX_SERIAL_TEST=1` gates a **single v1 live serial command 0x87**
on the *compiled radio firmware*. Without that flag, no publisher symbol
or matching command is present. The normal standard firmware rejects it.

The command accepts only **integers 1–4**, each referring to immutable
`SERIAL TEST 1` through `SERIAL TEST 4` messages. The caller cannot
supply text, callsigns, host system/error types, SPI mutations or RF
transmissions. Each test has a dedicated nonzero untrusted source ID;
the existing Inbox policy controls deduplication, the reserved host slot,
retention and user actions. Repeating a number is idempotent while its
notice remains, including after acknowledgement. The queue reserves
space for genuine host notices, so only **three untrusted unread test
notices** may coexist; the fourth may replace an already-ACKed entry or
be refused when the shelf is full. Messages are RAM-only and vanish on
reboot.

`tools/k6_live.py` adds the corresponding CLI without modifying
standard serial status/capabilities:

```bash
# Run ONLY after flashing the diagnostic image and verifying build ID.
python3 tools/k6_live.py --port /dev/ttyUSB0 status
python3 tools/k6_live.py --port /dev/ttyUSB0 inbox-test --number 1
python3 tools/k6_live.py --port /dev/ttyUSB0 inbox-test --number 1
python3 tools/k6_live.py --port /dev/ttyUSB0 inbox-test --number 2

# Remote navigation is okay:
python3 tools/k6_live.py --port /dev/ttyUSB0 key MENU
python3 tools/k6_live.py --port /dev/ttyUSB0 key DOWN
python3 tools/k6_live.py --port /dev/ttyUSB0 key DOWN
python3 tools/k6_live.py --port /dev/ttyUSB0 key MENU
python3 tools/k6_live.py --port /dev/ttyUSB0 screenshot --out /tmp/flux-inbox-test.png

# Physical MENU marks the selected notice read; physical # dismisses.
# Serial MENU/# inside Inbox are intentionally rejected.
# Physical EXIT returns to the launcher, then another EXIT to VFO.
```

**Important:** Publish while the radio is in standby. The diagnostic
command fails closed when the radio is in an app/menu, TX, CW key-down,
power-off or otherwise not idle. It cannot be used from inside the
Inbox screen: inject, then navigate to inspect.

The virtual-key path now explicitly rejects MENU and POUND while the
native Inbox is open. This prevents the earlier virtual-key path from
silently treating a *serial* key as a trusted local ACK or delete.
The physical keypad keeps the existing Inbox semantics. This is a
narrow UI-source guard, not a sandbox boundary against arbitrary native
module code or hostile users with full firmware access.

## Verification and remaining gates

- Host C unit tests: message length/type/source/nonce, four fixed input
  IDs, dedup even after ACK, preservation of host notification capacity,
  local ACK and dismissal, invalid message identifiers.
- Python serial client unit tests: IDs 1–4, malformed response, duplicate
  response, quota/full response, rejection of invalid input values.
- Full linked Cortex-M0 emulator uses **actual virtual USART1 frames**:
  serial publish succeeds, duplicate suppresses a repeat, navigation
  enters Inbox, virtual MENU/# are denied, physical MENU ACKs, physical #
  dismisses, then EXIT returns to standby. No RF and no virtual SPI changes.
  See `.local/inbox-serial-test/fullboard-serial.json`.
- The broader exact-image native Inbox audit reruns local low-battery
  ACK/dismiss, host failed-packet deduplication, six API27 workloads,
  virtual KUL2 install/readback/removal, and hotkey dispatch. This audit
  can only qualify the *simulator*.
- **Hardware pending:** flash the diagnostic build during a mutually
  agreed test session, verify build ID and empty Inbox, inject each test,
  inspect LCD/unread badge, physically ACK/delete, check reboot clears
  RAM, confirm calibration/KUL2 unchanged and VFO restoration.
  No actual low-battery or failed-TX hardware event was induced.
- **No physical radio flash, SPI write, RF transmission, or module
  installation was performed by this build/test work.**
