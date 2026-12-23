# Sotto versus full-feature Flux: measured feasibility and strict build gates

**2026-12-06 — OFFLINE RESEARCH ONLY.** Worktree
`/storage5/dev/flux-sotto-preservation-20261206`, branch
`research/sotto-full-feature-fit-20261206` based on `bfb49dcc`.

This investigation did not connect to the physical K6, open a serial port,
transmit RF, erase/update SPI, modify the 27 existing packed library objects,
change calibration, flash firmware, or install a module. The research host's
original firmware `e966028bfd0b617e` (12,800B arena) is unchanged.

## Product requirements: no silent capability loss

The requested fielded firmware retains **Base + Designer + Scan + Data**,
native Inbox and its TIM17 white-LED notification, normal Catalog/hotkeys,
existing settings/UI, packed KUL2 library/Designer themes, live serial,
remote LCD/keypad/PTT, FSK and watchdog behavior. A compiled Sotto image
that omits these features is not a drop-in firmware replacement.

Current build guardrails deliberately require native Inbox to use
`K6_RAM0=stack`, `K6_SOTTO_RESOURCES=0`, `K6_SOTTO_MIC=0`, whereas the Sotto
GP0 path requires API28–30, `K6_RAM0=1`, and a 14,976-byte module arena.
Thus combining full Inbox and Sotto is more than merging Cargo feature flags.
Experimental voice-lab overlays explicitly disable native Inbox; the
Catalog-only voice variant additionally excludes normal menus/Scan/Data.
These safeguards were not disabled in this research.

## Real compiled ARM measurements (not estimates)

All builds use the same pinned upstream Aura
`c3aeb17aec0fd09dccf931b52f6c7d5dbf72e7ac` and pinned Sotto submodule
`598f1bce87c22ebada2b9d0d1fcfd89107b33a09`. They were rebuilt from
the *fresh pinned generated source* only in a disposable Git worktree.
Cortex-M0 LLVM-linked `aura` ELFs, rather than hand-estimated BSS, supply
RAM0, module arena and main-stack boundaries. When a raw `.bin` exists,
`llvm-objcopy` of that exact ELF was byte-for-byte identical to it.

| Actual compiler/linker result | Full Base+Designer+Scan+Data+Inbox | Full UI+Sotto, **no Inbox**, unoptimized | Full UI+Sotto, **no Inbox**, lossless UI optimizations | Reduced **voice-only** reference |
| --- | ---: | ---: | ---: | ---: |
| MCU firmware bytes (max 122,880) | **122,676** | **123,084** (link, no binary packaged) | **121,832** | 76,928 |
| Firmware flash available | 204 **fails 512 floor** | −204 **over flash** | **1,048 passes** | 45,952 |
| Module arena | 12,800 | 14,976 | 14,976 | 14,976 |
| Main stack reservation | **4,316** | **3,172** | **3,172** | **4,160** |
| Main stack versus strict Sotto 4,096B | +220 (but cannot fit Sotto) | **−924** | **−924** | +64 |
| Protected RAM0 free (min 256) | 356 | 256 | 256 | 304 |
| Native Inbox | **YES** | **NO** | **NO** | NO |
| Designer, Scan, Data and normal menus | YES | YES | YES | NO: restricted Catalog |
| Status for physical replacement | **BLOCKED** | **BLOCKED** | **BLOCKED** | **BLOCKED** |

A second *full native Inbox* comparison explicitly enabled the same four
lossless display optimizations as the no-Inbox Sotto profile. The full Inbox
**linked image still measured 122,676B**, with only 204B spare, because its
preset already selects the relevant size paths. The normal native Inbox
512-byte headroom gate again refused final firmware packaging. Thus these
flags are **not an additional flash recovery opportunity** for the user
firmware; the 1,252B saving applies only to the differently configured Sotto
candidate. The full combined feature set has not been linked.

Full Inbox build image SHA-256:
`ad891082f1669c0476116ac214b03af59228af6993df9d35962d03c59fd7409a`.
Losslessly optimized full-menu/no-Inbox Sotto image SHA-256:
`ef77ce5c65b5d253d4d9d5cd67093f9d5b2699d0cba14335437b99fd2ebc2ac4`.
Reduced voice lab image SHA-256 (previously qualified under actual ARM GP0,
codec and virtual RF):
`861e57462ccaa6c456afb50ae2bd424ab0a175ada3f44d4cfbec900d19299bc6`.

**The normal full image compiled but was rejected by its native Inbox
flash-reserve link gate.** The first no-Inbox Sotto profile compiled but the
firmware overflowed the 120 KiB application region, so no `.bin` was
packaged. In the third profile, enabling existing reversible lossless
`K6_RASTER_PAGE_RENDER_OPT=1`, `K6_RASTER_PACKBITS=1`,
`K6_GLYPH_PAGE_SHARE_OPT=1`, `K6_TEXT_DRAW_ITER_OPT=1` recovered **1,252B**
and produced a byte-exact matching image. This does not validate Sotto IRQ
latency on that larger image or recover any main-stack reserve.

For the full native-Inbox target, simply expanding the 12,800B arena by
2,176B would lower the current reserved main stack from 4,316B to **2,140B**
(1,956B under its safety floor). Protected RAM0 has only **100B above the
256B free-space floor**. Even *optimistically* assuming 100B of state can be
relocated without conflicting ownership, at least **1,856B** of main SRAM
recovery remains unaccounted for, *before* the extra code/RAM cost of the
combined native-Inbox/API30 services. The difference between the reduced
voice-only and full firmware image sizes is **not** an additive flash budget
estimate: they contain materially different UI, modem, and resident services.

## Current optimizer control (real compiled modules)

The Sotto GP0 code already requests `#define K6_MODULE_OPT z`: Clang **`-Oz`**
was already selected on the actual 9,872B PGA12 / RAM-micro module. Compiling
an isolated, otherwise identical wrapper at `-Os` produces **10,996B**
(1,124B larger), not a useful saving. Byte-identity to the original
9,872B module was independently checked in the control compilation.

| Module compile mode | Code bytes | Scratch margin at 14,976B arena |
| --- | ---: | ---: |
| Original `-Oz` | **9,872** | **156B** |
| Modified control `-Os` | 10,996 | **−968B (unsafe)** |

The historical 4KiB stack minimum was established by the linked ARM Sotto
callback/foreground test. Changing the compiler optimization flag does **not**
fix the *firmware*'s 924B reserved main-stack shortage; module arena and main
stack are distinct obligations.

## Memory ownership investigation

A separate `tools/k6_sotto_memory_map.py --voice-lab` evaluation of the
optimized full-menu/no-Inbox ELF (including actual DWARF `App` fields) reports
**2,276B of non-arena, non-stack main-RAM statics**, including:

- **1,152B `MODULE_PAGE_BUFFER_STORAGE`**, which is *also the external ARM
  module stack*. Removing the graphics buffer without providing an equally
  safe module callback stack is invalid; arbitrary overlapping lifetimes are
  unproven and are not a valid 1,152B "saving".
- **419B `MENU` cache**, needed to retain full 32-slot Catalog, labels and
  module selection. Moving/deleting it would require verified SPI/name and
  re-entrancy constraints; it is not considered free.
- **2,064B `App`** state (actual linked DWARF), including pager 448B,
  radio 244B, settings 212B, and SSTV 204B. Parts are live features, and
  nothing in the audit proves they may overlap scratch or be silently cut.
- The API27 708B packet mailbox has *already* been moved ABI-identically
  into protected RAM0 by the opt-in voice-RAM overlay. Protected RAM0 is
  now exactly at its 256B free-space floor, so moving another buffer there
  is not an available shortcut.

Main-stack recovery must therefore be designed around real **lifetime,
callback stack and interrupt ownership**, not optimistic static-symbol
subtraction. Runtime stack painting and worst-case GP0 ISR/foreground
interleavings remain necessary after a new linker layout fits.

## Safeguards implemented and tested

1. `tools/k6_sotto_feature_preservation_gate.py` requires byte-matched
   actual ARM ELF/image pairs for the full native-Inbox image and reduced
   voice-only reference, with an optional explicit **no-Inbox** diagnostic
   candidate pair. Reports resource deltas, declares all omitted capabilities,
   and never considers these artifacts flash-authorized. A candidate meeting
   future resource thresholds remains **NOT_QUALIFIED** without full feature
   and real hardware qualification.
2. `tools/k6_ram0_audit.py` adds optional `--min-main-stack N` without
   weakening historic profile checks. When `K6_SOTTO_MIC=1`, the real builder
   `firmware/k6-aura/build-fd6818b.sh` calls the audit with
   **`--min-main-stack 4096`** *before* packaging `.bin`. A completely fresh,
   actual **normal builder rerun** of the optimized full-menu/Sotto candidate
   linked successfully at 121,832B but exited with:

   `AssertionError: main stack headroom 3172 B below 4096 B`

   Critically, **no firmware `.bin` was emitted** by the guarded builder.
   The historical research binary remains separately retained as evidence.
   The actual compact 4,160B voice lab and normal 12,800B native-Inbox
   references pass their corresponding checks. Other non-Sotto firmware
   builds retain their original safety thresholds.
3. New fixture tests model 3,172B versus 4,160B linked stacks and refuse
   invalid or decreasing requested floors. End-to-end offline feasibility
   tests reject the over-flash and missing-Inbox candidate, missing RAM0
   measurements, inconsistent ELF/image, and any false claims of authorization.

Private (not committed) machine-readable, read-only evidence:

`/storage5/dev/flux-sotto-preservation-20261206/firmware/k6-aura/out-preserve-full-inbox-20261206/full-feature-sotto-feasibility-with-candidate.json`

Evidence SHA-256:
`536f45619cce322de6f4f55da16e90bc91c347653d61ef90747bd07b92853ddd`.

Other private evidence remains under the three `out-preserve-*` profile
folders in this disposable worktree. No generated binary, original radio
library, signing key, user audio, SPI dump or compiler-generated Aura source
is committed.

## Next valid engineering direction

Preserve full normal behavior and find at least **924B actual linked main SRAM
recovery** within the no-Inbox Sotto candidate *without changing its module
callback, LCD, UART, packet, watchdog or RF ownership*. Then reintroduce the
native Inbox, which may introduce further RAM0/main-RAM/flash shortages;
reassess from a **new linked combined image**. Require >=4,096B main stack,
>=256B RAM0 free, >=48B Sotto module scratch, >=512B MCU flash reserve and
reproduced external object/backup recovery proof, followed by compiled ARM
functional tests and registered attended physical bench tests. Do **not**
flash any image in this report; none is authorized.

## Additional compiled-ARM functional evidence: full menus + Sotto

The full-menu/no-Inbox, losslessly optimized 121,832-byte candidate has now
been tested **as an actual linked ARM image** under the existing Unicorn
virtual K6 host. The original test harness initially refused this image
before module entry because Clang had **inlined** the bounded
`ku_locate_ro` function into `kl_locate`; the compact voice host still
retains a separate call. An inlined function does not have a separate
`ku_locate_ro` symbol for a naïve string matcher to find.

The harness now recognizes two narrowly checked variants:

1. `packed-ro-call`: explicit linked `<ku_locate_ro>` call, requiring
   dynamic SP samples of `kl_locate`, `ku_locate_ro`, and `k6_crc32`.
2. `packed-ro-inline`: the linked `kl_locate` contains CRC validation
   (`<k6_crc32>`), the exact KUL2 directory magic `0x324c554b`, a bounded
   <=512-byte local frame, *no calls to* legacy `ku_open` or `ku_lookup`,
   and the tracked C source delegates `kl_locate` to `ku_locate_ro` exactly
   once. This variant requires post-boot Unicorn translation-cache
   invalidation and runtime SP samples of `kl_locate` and `k6_crc32`.

Both modes enforce a **>=256-byte remaining callback stack margin** and
fail closed on an unknown or old full-directory callback lookup. The
inlined path is not declared safe based on the magic word alone. This is
an offline ARM simulation guard; no claim about actual MCU bus/IRQ timing.

| Genuine RF-derived, repeated PGA12 input | 1 kHz source, 512 IRQ halves | 2.8 kHz source, 32,768 IRQ halves |
| --- | ---: | ---: |
| ARM linked image | Full-menu/no-Inbox 121,832B | Same full-menu/no-Inbox image |
| ARM GP0 ISR count | 512 | **32,768** |
| PCM output count | 352 | **22,531** |
| PCM compared to independent Rust decimator | **byte-exact** | **byte-exact** |
| Codec compared to independent C encoder | **exact** | **exact** |
| Independently decoded virtual FDV1 frames | 3/3, complete | **11/11, complete** |
| DMA error count | 0 | **0** |
| Maximum PCM queue depth | 1 of 4 | 2 of 4 |
| ARM module return | +2 | +71 |
| REG18 PGA12 apply/readback/restore | **PASS** | **PASS** |
| C KUL2 callback stack margin | **616B** | **616B** |
| Clang KUL2 locator form | `packed-ro-inline` | `packed-ro-inline` |

The 1 kHz source is a single original 4,096-group/86-of-86 CRC-valid radio
capture; the 2.8 kHz source is the 2,656 consecutive original groups of an
85-of-86 CRC-valid capture, excluding the missing packet. Both were
**repeated to extend test duration**; neither represents live speech or
proof of any particular receive intelligibility. Virtual RF only, no radio.

Evidence (private and excluded from Git) is under
`firmware/k6-aura/out-preserve-no-inbox-sotto-optimized-20261206/`:

- `full-menu-no-inbox-gp0-512-inline-kul2-diagnostic.json`
- `full-menu-no-inbox-gp0-32768-inline-kul2-diagnostic.json`

**This proves functional ARM module integration for a short and a 2.817s
modeled run. It does not make the candidate safe to flash.** Its linked main
stack is still **3,172B, 924B below the 4,096B minimum**, RAM0 is exactly at
the 256B floor, and native Inbox is absent. The stricter firmware builder
correctly refuses to generate a `.bin` for it even after the virtual test
passes; this remains the correct production outcome.

The unchanged compact normal-builder KUL2 reference was also rerun through
the updated harness: `packed-ro-call`, 352 byte-exact PCM samples, exact
codec, 3/3 complete virtual FDV1 frames, and its original **640-byte**
callback stack margin all passed. The new inlining recognition therefore
did not relax or alter the prior compact voice gate.
