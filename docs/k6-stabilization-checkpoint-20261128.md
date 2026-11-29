# Flux K6 stabilization checkpoint — prioritize a usable radio

**Date:** 2026-11-28. **Target:** K6 FD6818B / Flux host.
**Scope:** Base + Designer + Scan + Data, live cable/Catalog, modular
library, native local inbox (opt-in). No new modem PHY/duplex, Sotto
codec or API28–31 changes, experimental Designer leases, on-air claims,
RF or physical bench operations in this checkpoint.

## Release posture

This is a **release-preparation checkpoint**, not a field-qualified
firmware release. The existing linked experimental native-inbox image
from the pinned Aura FD6818B builder is **121,864 of 122,880 bytes**,
leaving **1,016 bytes flash**, with **356 bytes RAM0 free** and a
**5,240-byte main stack reservation**. The C-owned API27 resident
occupies exactly **976 bytes** and all six ABI callbacks are linked.
The virtual module workload sampled 2,624 bytes of stack margin; the
additional virtual install/removal sequence sampled **2,072 bytes**.
Neither proves worst-case physical ISR/stack usage. The existing image was compiled
without a private module signing key; it is a cable-only CRC32 lab image.

**Do not infer that any image already flashed by an operator is this
exact binary** without comparing its build ID/behavior and build records.
The firmware image is not modified by the Catalog-only managed inventory
fix described below. No firmware was flashed or hardware touched during
this checkpoint. Sotto remains excluded from the selected image but its
source and API28–31 implementation were not changed.

## Direct core usability fix: Catalog's shared serial ownership

Previously, **Radio Control** could share a persistent LiveLink with its
loopback-only Hamlib bridge, but **My radio → Read library** still ran an
independent installer subprocess, colliding with the bridge's serial
port OS lock.

The read-only **normal (non-legacy)** My Radio inventory now:

- If Catalog-owned Hamlib is already **running**, serializes a
  `LiveLink.status()` and the exact existing `report_library`
  inventory routine through `ManagedRigctld.with_link`, sharing its
  established mutex/USB connection; no competing subprocess is spawned.
- If the bridge is **starting or stopping**, rejects immediately through
  the manager's existing transition guard. There is no automatic stop,
  retry, take-over, or bypass of the hardware port lock.
- If the bridge is active, an explicit `--legacy` inventory is refused
  with an instruction to stop Hamlib first rather than opening a competing
  cable process. When the bridge is **stopped**, the original CLI path,
  including explicit legacy mode, is preserved.
- If the in-session managed read fails, discards partial inventory,
  displays the error, and never offers deletion for unverified slots.
- Leaves removal, theme installation, library cleanup and flashing as
  separately authorized and serialized operations. A foreground native
  module or another *process's* Hamlib remains a legitimate serial
  owner; users should not delete lock files or force the port open.

Targeted simulated web/lock tests verify no second process, no stale
inventory, safe transition errors, and unchanged legacy path. Real
programming cables are not accessed in these tests.

## Repeatable exact-image release-candidate lab audit

`tools/k6_firmware_readiness.py` takes the *exact* linked ELF and
binary plus a previously recorded expected SHA256 and:

1. Rejects stale or mismatched SHA, invalid image size, unaligned/absent
   firmware build ID or a binary differing from `llvm-objcopy` of ELF.
2. Reruns the actual linked native-inbox ELF/linker gate: one
   976-byte C resident, six API27 callbacks, 11,776-byte arena,
   RAM0 free >= 256, reserved stack >= 4,096 and flash free >= 512.
3. Reruns compiled Cortex-M0 simulator checks (not cached JSON):
   actual local keypad INBOX ACK/dismiss and SPI-unchanged evidence;
   trusted failed-TX event de-duplication; six compiled HOST/KISS/API27/
   AFSK/serial-stress/AFSK-burst cases with observed main stack >= 512;
   and virtual five-chunk KUL2 module install/readback **and separately
   authenticated logical module removal**, with the directory proving
   that the removed slot is absent, plus Designer capability.
4. Outputs a source-independent JSON artifact report marked
   `simulator_qualified=true`, but unconditionally
   `release_ready=false` and `hardware_qualified=false`.

The latest exact-image rerun passed all four cases, including
the signed-format virtual KUL2 install/remove round trip. It recorded
the linked firmware build ID `85acc94adb6f4614` and exact binary
SHA256 `1fd70ad259827bc42edcecdcb16b92cc66f5016a4687a849bc70942d0f16fa59`.
Reproducible results are checked into
`docs/evidence/k6-stabilization-inbox-lab-20261128.json`. The
combined firmware/serial/pack/library regression sweep passed
**269 tests, 20 skipped**.

The audit performs **no actual USB, RF, SPI or transmitter operations**.
A successful script exit means a reproducible *lab verification*, not
permission to market the image as field qualified.

An example invocation (with the previous lab image and its known SHA):

```sh
uv run --no-project --offline --with unicorn --with numpy --with scipy --with pyserial \
  python tools/k6_firmware_readiness.py \
    --image /storage5/dev/flux-inbox-builder-20261128/.local/inbox-build/flux-native-inbox-sim.bin \
    --elf /storage5/dev/aura-inbox-builder-clean-v3-20261128/target/thumbv6m-none-eabi/release/aura \
    --expected-sha256 1fd70ad259827bc42edcecdcb16b92cc66f5016a4687a849bc70942d0f16fa59 \
    --out .local/rc/stabilization-audit.json
```

That example is for the currently recorded *experimental* image.
After a new build, use its actual SHA; the tool refuses old fingerprints.

## Hardware acceptance gates still open

A radio is not fully accepted just because the simulated build passes:

- Confirm the **actual flashed build ID** and recovery path.
- Boot, LCD, keypad, both VFOs, Designer, Scan, Data, memory changes,
  settings persistence and low-battery/unread behavior.
- RX audio, squelch, volume and tuning across useful bands.
- Cable status/capabilities and SPI inventory; installed modules
  should be safely removable/installed with a verified readback.
- Hardware module foreground/return, and safe behavior when serial
  or audio access is unavailable/contended.
- Controlled dummy-load local PTT, independent TX watchdog, PA
  release and interrupt/stack safety; no unattended TX qualification.
- Power-cycle, USB-disconnect and ambiguous operation recovery.
- Signed module and key identity validation for a keyed release.

Native inbox currently has only **trusted battery and API27 failed-TX**
notice sources, its local VFO/menu interactions and an in-RAM four-entry
shelf. It does not have a complete directed-message receive path,
SPI persistence, private Catalog access or one physically accepted LED
arbiter. These are optional expansion gates, **not** silently declared
as implemented by calling the existing firmware usable.

## Defer until the paired-radio bench

Do not require full bidirectional CardLink/KISS/Arcade chat, simultaneous
audio+serial transport, screenshot-over-RF, Sotto MIC/RX or multi-radio
FSK packet timings for this *current single-radio* usability milestone.
Those have separate acceptance gates when two Flux radios and their
simultaneous connections are available.

The immediate goal is **stable ordinary radio operation with the
capabilities compiled into the selected image**. A failed hardware
test should be fixed and the exact image rebuilt/requalified before
any broader feature expansion.
