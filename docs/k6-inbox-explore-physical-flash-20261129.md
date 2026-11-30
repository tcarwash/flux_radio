# EXPLORE-style Flux K6 native Inbox: physical flash and UI smoke (2026-11-29)

## Authorization and candidate

The user explicitly authorized flashing the radio. The USB programming cable at
`/dev/ttyUSB0` answered Flux live protocol, with preflash 7.98 V battery,
standby_idle=true, transmitting=false, VFO A 446.000 MHz USB (narrow) and
VFO B 446.000 MHz FM (wide). No other serial owner was present. Held
`~/.cache/flux/bench.lock` throughout the preflight, flashing and postflight
verification.

- Source commit: `f41892a9` in `fix/module-hotkeys-20261129`.
- Exact production candidate:
  `.local/inbox-base-cost/inbox-explore-ui-text/flux-inbox-base-inbox-explore-ui-text.bin`
- SHA-256: `0b59cd48f22414734223bf8eb7b7288b21a27524b8ca3c8c9ae499df489ee208`
- Embedded build ID: **`e744f5b7918d84f3`**.
- Image used: **122,180 / 122,880 bytes**, with **700 B spare**, below the
  previous 1.5 KiB release reserve. This is an explicitly user-approved
  **experimental physical flash**, not Base-default/field release qualification.
- No key placeholder: flasher sent unchanged audited image.

## Physical flash: PASS

```sh
python3 tools/k6_install.py --port /dev/ttyUSB0 flash \
  .local/inbox-base-cost/inbox-explore-ui-text/flux-inbox-base-inbox-explore-ui-text.bin
```

The existing Flux cable protocol responded `K6 CABLE on`, restarted into
the stock UPDATE bootloader, and wrote **120/120 KiB** successfully (tool exit
code 0). The radio rebooted automatically. No manual power cycling was
necessary. A postflash `k6_install.py status` succeeded on its first attempt
and reported precisely **build ID `e744f5b7918d84f3`**, storage protocol 5.

## Physical smoke test: PASS

- Live serial status after reboot: **7.98 V**, `standby_idle=true`,
  `transmitting=false`; both VFOs remain at 446.000 MHz with the same
  USB/FM modes, bandwidth and focus.
- KUL2 library usage and the entire reported directory matched before and
  after flashing: **20 objects**, 253,952 allocated bytes, 262,144 free,
  233,080 payload bytes, 20,872 padding bytes. These are **inventory-level
  equality checks**, not a byte-for-byte SPI dump.
- Serial virtual-key navigation on the physical radio:
  `MENU → DOWN → DOWN → MENU` opened the native Inbox; the actual 128×64
  LCD snapshot showed the new inverted **INBOX** header,
  **0/0**, **NEW0**, `NO NOTIFICATIONS`,
  `SYSTEM + RADIO MESSAGES`, and inverted local-key footer.
- Two `EXIT` events returned to the VFO. Pixel-for-pixel LCD snapshots
  before and after navigation had identical SHA-256
  `2d768add47881fd6f573ff3b5f834fc016ec974fc102ffe26bc144b984184fb9`.
- No RF TX/PTT, SPI module mutation/erase, battery operation or remote Inbox
  ACK/dismiss was performed. All serial and bench locks were released.

Evidence, all private/local and gitignored:
- `.local/inbox-base-cost/inbox-explore-ui-text/physical-flash.log`
- `.local/inbox-base-cost/inbox-explore-ui-text/physical-{preflash,postflash}-live.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/physical-{preflash,postflash}-inventory.txt`
- `.local/inbox-base-cost/inbox-explore-ui-text/physical-inbox-ui-smoke.json`
- `.local/inbox-base-cost/inbox-explore-ui-text/physical-{vfo-before,launcher,inbox,vfo-after}.png`

## Remaining physical and integration work

This confirms the empty Inbox UI on hardware, not a live decoded message.
Physical display of a received radio message with actual callsign, preview,
and modem mode has **not** been tested, because ordinary installed modes do
not yet universally publish those decoded messages to the shared Inbox.
The proper modem RX bridge, real RF decode, live message ACK/delete,
physical LED manual takeover, full Scan/Designer/Data behavior, PTT/watchdog
and power-cycle recovery still require separate checks. The tighter flash
headroom remains a known experimental tradeoff; recover at least 836 bytes to
restore the 1.5 KiB margin before making this standard Base.
