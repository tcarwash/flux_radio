# Flux K6 standard/InBox release-profile qualification — 2026-11-29

**Source:** Flux `0be416cd` plus the release-gate improvements in this worktree.
Pinned upstream Aura: `c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac`.
Target: FD6818B, Base + Designer + Scan + Data, optional native Inbox.
**No hardware/serial/SDR access, flash operation, or Sotto modifications.**

## Why two audits?

The normal host and native Inbox image have **different linked API27 bus
owners**, so one shared-resident gate cannot safely validate both:

- **standard** (`K6_NATIVE_INBOX=0`): one 708-byte Rust `K6MB_BUS`, no
  C native Inbox symbols or 976-byte shared-resident object.
- **native-inbox** (`K6_NATIVE_INBOX=1`): one 976-byte C
  `K6_SHARED_RESIDENT`, no duplicate Rust-owned bus, with the seven
  required native Inbox symbols.

The standalone `tools/k6_api27_profile_gate.py` verifies the actual
linked symbols, owner, size, callbacks, arena, RAM and stack rather than
trusting a build flag. The native audit still invokes the original strict
Inbox linker gate. A 512-byte flash reserve and 256-byte RAM0 reserve are
minimum **lab gates**, not a hardware safety margin.

`tools/k6_stable_release.py --profile standard|native-inbox` additionally
demands the expected image SHA256, byte-for-byte matching `llvm-objcopy`
of the ELF, a detectable firmware build ID, and new emulator runs:

| Emulator case | standard | native-inbox |
|---|---|---|
| Six API27/KISS/AFSK/serial-stress workloads | yes | yes |
| Virtual cable API27, Designer, KUL2 install/readback/removal | yes | yes |
| Default BAND→SURF, BAND reassigned→SCAN, SIDE1, MENU→CATALOG | yes | yes |
| Local Inbox ACK/dismiss/no unsolicited SPI writes | no | yes |
| Trusted completed-TX failure notice/deduplication | no | yes |

The hotkey harness chooses CATALOG's menu index from the *linked* native
Inbox symbol: two DOWN taps for standard or three for native Inbox.
The module workload harness checks the common 708-byte API27 packet ring
in both profiles but requires the C-native battery shelf only when that
976-byte owner exists.

## Reproduction: standard lab image

The build from an isolated generated Aura checkout used:

```sh
export CARGO_NET_OFFLINE=true K6_AURA_RESET_GENERATED=1
export K6_LIVE_SERIAL=1 K6_REMOTE_UI=1
export K6_USER_STORE=1 K6_MEMORY_BANK=1 K6_RAM0=stack
export K6_CONFIG_FSK=1 K6_FSK_RX_SERVICE=1 K6_LEAN_TXDOG=1
export K6_NATIVE_FM=0 K6_FONT_SUBSET=1 K6_RASTER_BOOT=1
export K6_SERIAL_TRANSPORT=1 K6_MODE_REGISTRY=1 K6_PACKET_MAILBOX=1
export K6_DESIGNER_SERVICE=1 K6_INBOX_HEADROOM=1
export K6_NATIVE_INBOX=0 K6_SOTTO_SERVICE=0
export K6_SOTTO_RESOURCES=0 K6_SOTTO_MIC=0
export K6_OUT="$PWD/.local/standard-build" K6_IMAGE_NAME=flux-standard-rc
sh firmware/k6-aura/build-fd6818b.sh
```

The reset flag applies only to the **generated, detached** Aura checkout
under this isolated Flux worktree. Do not use it in an unrelated source
checkout with work to preserve. The built binary and ELF are paired
locally; no signing key was used.

- Binary: `.local/standard-build/flux-standard-rc.bin`
- ELF: `firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura`
- SHA256: `f66c58c64583cc91f4ba9099555d66de7d75361c37b87259b972ff88793e1fa4`
- Build ID: `5b635b72abb0dbd9`.
- Exact-image emulator audit: **PASS**, including the six module scenarios,
  virtual KUL2 install/readback/removal and all four hotkey/menu cases.
  Minimum sampled module-workload main stack margin: **2,912 bytes**;
  virtual cable margin: **2,352 bytes**.
- Size: **120,060 / 122,880 bytes**; **2,820 bytes flash free**.
- RAM0 free: **356 bytes**; reserved main stack: **5,520 bytes**.
- Module arena: **11,776 bytes**.
- Audit JSON: `.local/standard-build/standard-audit.json`.

## Reproduction: experimental native Inbox lab image

Image: `.local/hotkey-build/flux-hotkey-rc.bin` with preserved ELF
`.local/hotkey-build/native-inbox-rc.elf`.

- SHA256: `84487f673720aa95ef5f5d1419f41cb46433e12f452fffbf559ffeb117684231`
- Build ID: `a840346698307375` (this hotkey-corrected image;
  the earlier pre-fix image used a different ID).
- Size: **121,996 / 122,880 bytes**; **884 bytes flash free**.
- RAM0 free: **356 bytes**; reserved main stack: **5,240 bytes**.
- Module arena: **11,776 bytes**.
- Emulator audit: **PASS** (both Inbox-specific cases plus six workloads,
  virtual KUL2 and four programmable hotkey scenarios).
- Audit JSON: `.local/hotkey-build/dual-inbox-audit.json`.

Rerun either profile (from this Flux worktree with the local cached
Unicorn/numpy/scipy/pyserial dependencies):

```sh
uv run --no-project --offline --with unicorn --with numpy \
  --with scipy --with pyserial python tools/k6_stable_release.py \
  --profile standard \
  --image .local/standard-build/flux-standard-rc.bin \
  --elf firmware/k6-aura/build/aura-fd6818b-port/target/thumbv6m-none-eabi/release/aura \
  --expected-sha256 f66c58c64583cc91f4ba9099555d66de7d75361c37b87259b972ff88793e1fa4
```

## Release classification and remaining gates

These are **CRC-only cable-loader emulator images**, not signed field images.
The tool unconditionally returns `hardware_qualified=false`,
`module_signing_qualified=false`, `release_ready=false` after passing the
offline checks. A physical firmware release still needs a separately keyed
build, authenticated module install/load/removal verification, actual K6
power/boot/VFO/menus/Scan/Designer/audio tests, persistence and cable
contention tests, and safe dummy-load PTT/watchdog/IRQ/stack testing.

The open physical tasks in the local `plan.md` remain open. Dual-radio RF,
CardLink/KISS chat, Sotto and new modem work are explicitly deferred.
