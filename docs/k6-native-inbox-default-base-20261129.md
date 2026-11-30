# Native Inbox becomes the default Flux Base screen (2026-11-29)

## Intent and build profiles

The EXPLORE-style **system / radio Inbox**, VFO unread badge and autonomous TIM17
notification flashlight are standard in Flux Base. No `K6_NATIVE_INBOX=1`
environment opt-in is necessary for normal firmware or feature-pack builds.

The default firmware build defines `K6_NATIVE_INBOX=1` and, unless an explicit
configuration overrides them, enables the validated API26 mode registry, API27
C-owned packet mailbox, protected RAM0 stack profile, Inbox key-dispatch
headroom, ASCII glyph subset, glyph/text sharing optimizations, C LTO, and
TIM17. Where raster boot is selected, page rendering and PackBits remain on.
It does not disable Scan, Designer, Data, FSK, native broadcast FM in Scan,
watchdog, KUL2, live serial or other existing services to make the Inbox fit.

```sh
# Native Inbox on automatically (no Inbox-specific flags):
python3 tools/k6.py build base
python3 tools/k6_pack_build.py base designer scan data --no-iq

# Only special-purpose compatibility builds omit it:
python3 tools/k6.py build base --no-inbox
python3 tools/k6_pack_build.py sotto --no-inbox
K6_NATIVE_INBOX=0 sh firmware/k6-aura/build-fd6818b.sh
```

The pack build offers `--no-inbox` rather than silently omitting the Inbox
from incompatible profiles. Currently the experimental Sotto, OTA, and serial
IQ combinations require this opt-out. They have **not** been qualified
together with the native resident and its protected-RAM / flash budget.
The clean Base `--no-inbox` escape hatch was also built and verified:
**95,832 bytes**, `native_inbox: false` in its lock, `K6_NATIVE_INBOX=0`
in its receipt, and no native Inbox symbols linked; offline artifact
verification passed without opening a radio.
A direct build with incompatible service settings fails early, before
rewriting generated firmware.

This is a *native local screen*, **not** a separately attested radio module
API capability. The module API `capabilities` list is unchanged, avoiding
false claims from the physical cable's capability report. Fresh pack lock
files record the boolean `native_inbox` profile, and the host build receipt
records the corresponding `K6_NATIVE_INBOX` build gate. Verification rejects
non-boolean lock profiles and mismatched receipts. Unverified prebuilt
firmware does not automatically claim Inbox support.

## Linked flash and memory

The pinned FD6818B image must fit within 122,880 bytes, with the strict
native-Inbox link gate requiring **at least 512 bytes free**. Our earlier
1.5–2 KiB reserve remains a desirable hardening target, **not a false
statement that every combination already meets it**.

Clean, isolated pack builds with default Inbox and TIM17:

| Selected packs | Firmware used | Free flash |
| --- | ---: | ---: |
| Base | 99,720 B | 23,160 B |
| Base + Scan (broadcast FM retained) | 114,244 B | 8,636 B |
| Base + Designer | 107,264 B | 15,616 B |
| Base + Data (FSK) | 103,764 B | 19,116 B |
| Base + Designer + Scan + Data | 122,180 B | 700 B |

The full build includes data FSK, raster boot, TIM17 LED and compact
text/glyph optimizations. Its size matches the previously physically flashed
experimental Inbox release. Every profile passed the strict 120 KiB build
limit and native Inbox's additional 512-byte link reserve gate.

The full profile still has only 700 bytes free, **836 bytes below** our
preferred 1.5 KiB reserve. Do not quietly remove TX watchdog, packet
mailbox, key handling, renderer, any requested feature packs, or disable
the notification LED just to increase the number. Preserve visible flash
budget and treat further headroom recovery as a follow-up optimization.

All builds enforce a single C-owned 976-byte resident, fixed API27
callbacks, link-gate symbols and their safety, no duplicate Rust packet bus
and no module ABI change. The LCD and ACK/delete path remain local-key-only.
The final clean combined binary is
`/tmp/flux-default-inbox-final-full/firmware.bin` with SHA-256
`803f51cf1fa92d8e6713228c6df860ab045d7e9e7d3c0f723598a9d66669e098`.
The exact linked build measured **352 bytes RAM0 free**, an
**11,776-byte module arena**, and **5,344 bytes reserved main stack**.

## Offline regression and compiled-emulator acceptance

- **53 focused tests passed** across native Inbox, typed sender/mode
  metadata, Base pack profile, CLI forwarding, packaging and receipt
  verification, module-key patch compatibility, and VFO badge tests.
- **Five compiled Cortex-M0 hotkey scenarios passed**, with no virtual
  SPI mutation.
- **Four synthetic mixed Inbox entries** rendered on the real 128×64
  simulated LCD; selected system/radio previews, sender/mode fallbacks,
  physical-key ACK/delete and no automatic read/flash writes passed.
- **Designer theme unread badge** showed precisely five pixels on
  LOW BATTERY, then cleared after local MENU ACK; virtual SPI unchanged.
- **Exact-image readiness audit** passed native local Inbox actions,
  failed-packet deduplication, all six API27 module scenarios, and
  virtual KUL2 installation/readback/removal. The minimum observed
  main-stack margins were **2,680 B** (modules) and **2,176 B** (cable).
  Audit reports `simulator_qualified=true`,
  `hardware_qualified=false`, `release_ready=false`.
- Final full pack offline `provision_artifacts` validated the lock's
  `native_inbox: true` against the receipt's `K6_NATIVE_INBOX=1`
  without adding an unreportable module API capability.

Exact-image private evidence in
`/tmp/flux-default-inbox-final-readiness.json`,
`/tmp/flux-default-inbox-final-hotkeys.json`,
`/tmp/flux-default-inbox-final-vfo.json`,
`/tmp/flux-default-inbox-final-inbox-screen.json` and its screenshots.
The generated files and tests are **emulator-only**; no RF tests occurred
in this change.

## Compatibility and risks

The older `apply-managed-signal-api.py` accepted only simple 18–23 API
initializer lines. Fresh API27/26-enabled builds already use a combined
`level: if cfg!(k6_packet_mailbox) { 27 } ...` initializer; the patcher
now accepts that known form rather than overwriting a higher-level API.
Unknown/malformed initializers still fail closed.

Normal radio RX audio or raw modem packets do **not** become Inbox messages
automatically. Each decoder must explicitly publish validated sender/mode
metadata and a sanitized preview through the shared host bridge. The
interface displays UNKNOWN caller and numeric mode ID rather than
inventing metadata. Real decoded-RF ingress and physical message ACK/delete
remain separate release tests.

The user-approved physical flash and empty-Inbox navigation test of
build `e744f5b7918d84f3` already passed
(`docs/k6-inbox-explore-physical-flash-20261129.md`).
That is evidence for the design, **not** a physical flash of this newly
default-selected pack image. This change did not flash, erase SPI, transmit
RF, or push to origin.
