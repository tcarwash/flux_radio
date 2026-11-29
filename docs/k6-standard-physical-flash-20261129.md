# Flux K6 standard baseline: physical flash and RX-only smoke test

**Date:** 2026-11-29, approx. 13:54–13:59 PST
**Host:** `tyler-ldesktop` | **Port:** `/dev/ttyUSB0` (Prolific USB serial)
**Source:** `fix/module-hotkeys-20261129` at `bc78cdc0`
**Radio:** existing FD6818B Flux test radio.
**Scope:** attended firmware-only flash, read-only/non-transmitting tests. No PTT, no RF tests,
no module runs/installs/removal, no SPI writes, no Sotto changes.

## Before flashing

- Acquired cooperative `~/.cache/flux/bench.lock` nonblocking and held it for
  this entire operation. Queried the K6 experiment result inbox (14 days);
  no relevant completed physical firmware acceptance result was found.
- Existing physical firmware build ID: `22f3f90cc504565b`.
- Live status: `standby_idle=true`, `transmitting=false`, battery
  **7.79 V**; VFO A **446.000 MHz USB**, VFO B **446.000 MHz FM**,
  focus A. Serial protocol and 20-entry KUL2 inventory worked.
- Acquired new preflash, verified 2 MiB SPI backup:
  `/home/tyler/flux-backups/k6-spiflash-prestandard-20261129T1355PST.bin`.
  SHA256: `59f17442213bdc7a5c936993a7a0f2b26ecfc12a2981cd0f52c7622143c03f5a`.
  The backup command separately reread and confirmed factory calibration sector
  `0xF000..0xFFFF`. **Backup contains private calibration; do not commit.**

## Firmware flash

- Candidate: `.local/standard-build/flux-standard-rc.bin`
- SHA256: `f66c58c64583cc91f4ba9099555d66de7d75361c37b87259b972ff88793e1fa4`
- Size: **120,060 / 122,880 B**, flash reserve **2,820 B**.
  Linked RAM0 free **356 B**, main stack reservation **5,520 B**.
- Expected exact-image build ID: **`5b635b72abb0dbd9`**.
- `tools/k6_install.py --port /dev/ttyUSB0 flash .local/standard-build/flux-standard-rc.bin`
  successfully negotiated the existing Flux cable protocol, entered stock
  **UPDATE**, wrote **118/118 1-KiB blocks**, and exited code 0.
  No physical power cycle required. The image has **no key placeholder**;
  the flasher wrote its unchanged audited bytes.
- Flash log: `.local/standard-build/radio-flash-20261129.log`.

## Post-flash physical checks: PASS

1. **Boot and build identity:** live protocol answered after restart, and both
   `k6_install.py status` and `LiveLink.module_capabilities()` reported
   build ID **`5b635b72abb0dbd9`**. No reset-loop or hung screen observed
   through the live protocol. This is a build-ID match, **not a cryptographic
   image attestation**.
2. **Serial capabilities:** protocol **5**, **32 slots**, **11,776-byte**
   arena; module API ceiling **27**, `module_loader=true`, `scanner=true`,
   `fsk_rx=true`, `designer=true`, `cable_only=true`, `sotto=false`.
   Live screenshot and virtual-key facilities responded.
3. **Safe RX / VFO preservation:** transmitting stayed **false** and
   `standby_idle=true`, battery **7.79 V**; the A and B VFO frequencies,
   modes and bandwidth were unchanged. Virtual A/B short key changed focus
   `master=0` to `master=1` without changing either VFO. Restored focus
   to A; final status still idle and PTT off.
4. **Real LCD/keys:** live screenshots returned all 1,024 bytes of the
   128×64 LCD. MENU showed **SETTINGS, CHANNELS, CATALOG**. Two DOWN
   presses selected CATALOG, MENU opened **CATALOG 1/4** with a four-row
   list, and EXIT twice returned to VFO. The before/after VFO PNG files
   are **pixel-identical**. No module was launched.
   Captures: `.local/standard-build/hw-{vfo-before,launcher,launcher-catalog-selected,catalog-screen,vfo-after}.png`.
5. **SPI inventory unchanged:** the same **20** KUL2 objects and exact
   allocated/free/padding totals were reported after flash.
6. **Stronger bytewise SPI check:** after the radio booted into the new
   firmware, read back `0xF000..0xFFFF` (4 KiB factory calibration) and
   `0x110000..0x18FFFF` (512 KiB packed user library). **Both regions
   matched the preflash 2 MiB backup byte-for-byte**.
   Report: `.local/standard-build/after-flash-spi-preservation.json`.
   The preexisting unknown catalog slots were not altered.

**End state:** Radio idle on VFO A **446.000 MHz USB**, B **446.000 MHz FM**,
no TX; no installed module executed or removed; saved library unchanged.
The cooperative bench lock may be released after confirming the shell and
serial sessions have ended.

## Still requiring operator/hardware acceptance

- Audible RX, squelch and volume; local membrane keys including BAND and
  SIDE1/SIDE2; physical Scan and Designer operation.
- Actual programmed BAND and SIDE key bindings launching an installed module.
  The current library includes unknown entries and existing module envelopes;
  do not assume compatibility with the **CRC-only** experimental loader.
- Full power-cycle recovery, settings persistence, module install/run/remove
  on physical hardware, and serial reconnect/disconnect under contention.
- Dummy-load manual PTT, independent TX watchdog and worst-case ISR/main-stack
  measurements. **No transmitting test was performed.**
- The built firmware is not signed or authenticated (`cable_only=true`);
  the signed/keyed field-release qualification remains unperformed by choice.
- No other radio was accessed, and no dual-radio or Sotto work was performed.

This is a **successful non-transmitting hardware smoke test**, not full
field qualification of all firmware features.
