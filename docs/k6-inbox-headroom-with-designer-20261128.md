# Recovering MCU flash for the shared inbox without removing Designer

**Date:** 2026-11-28. This is a conservative *opt-in* build experiment.
The full interactive VFO inbox and Catalog read/ACK/privacy controls are
**not yet implemented**. The goal was to recover flash before designing
them, without moving any Designer code to SPI, disabling features, or
touching Sotto/API28–31.

## Result

On the same linked M0/FD6818B `lean + blowfang-host` image as
`519e5b83`, including native Designer, the 976-byte C-owned API27
packet/notification service, unread VFO marker, live serial, virtual
cable and KUL2 user storage:

| Metric | Before | Tuned |
|---|---:|---:|
| Firmware bytes (of 122,880) | **122,132** | **119,996** |
| Free MCU flash | **748 B** | **2,884 B** |
| Flash saved | — | **2,136 B** |
| RAM0 free | 356 B | 356 B |
| C-owned shared resident | 976 B | 976 B |
| Module arena | 11,776 B | 11,776 B |
| Stack reservation | 5,244 B | 5,244 B |
| API27 callbacks | 6 | 6 |

No Designer UI components, packet bus, mode registry, native radio UI,
serial/CPS operations, KISS/AFSK, menus or key handlers were deleted.
Neither the initial Designer SPI validator nor its experimental lease is
enabled by this optimization. Native Designer rendering remains in place.

The flash delta comes from code generation rather than a feature switch:

- `-C llvm-args=-inline-threshold=12` (the pinned LLVM 21 / rustc 1.100
  builds only). Compared with original `-Oz`, this alone produces a
  **120,424 B** image, saving **1,708 B**.
- Four explicit `#[inline(never)]` boundaries on the high-level
  key-dispatch, Standby, App Menu and Settings handlers in generated
  `src/app/keys.rs`. With the above compiler flag, this reduces the
  image by another **428 B**, to **119,996 B**.

This is a speed/flash tradeoff: less inlining can add call overhead.
It must be evaluated for worst-case response, serial ISR and PTT
safety before field release. LLVM internal options are not guaranteed
stable across compiler versions.

## Reversible build option

`firmware/k6-aura/build-fd6818b.sh` now accepts the **opt-in**
`K6_INBOX_HEADROOM=1`. It is rejected unless both
`K6_DESIGNER_SERVICE=1` and `K6_PACKET_MAILBOX=1` are requested.
With the option enabled, it runs
`firmware/k6-aura/apply-inbox-headroom.py` on the generated
`src/app/keys.rs` and applies the LLVM inline heuristic during **both**
the first build and each flash-size metadata relink.

The default remains `K6_INBOX_HEADROOM=0`. With the option disabled,
the script removes only its own four uniquely marked attributes, if
present. It does not rewrite unmarked generated keys at all. Normal
key dispatch, side-key assignments, settings and flash format are
unchanged.

The builder's normal three-pass flash-metadata stabilization and
flash-size gate remain active. The precise tuned number was measured
using the isolated linked emulator image, not by running the entire
default production builder; a different combination may measure
differently and is not automatically qualified.

An isolated reproduction of the relevant build steps:

```sh
ROOT=/storage5/dev/flux-inbox-headroom-20261128
COPY=/storage5/dev/aura-inbox-headroom-copy-20261128
python3 "$ROOT/firmware/k6-aura/apply-inbox-headroom.py" "$COPY/src/app/keys.rs" 1
# The base RUSTFLAGS are the exact selected opt-in API27 + native Designer
# profile, recorded in /tmp/flux-headroom-flags-20261128 on tyler-ldesktop.
(
  cd "$COPY"
  RUSTFLAGS="$(cat /tmp/flux-headroom-flags-20261128) -C llvm-args=-inline-threshold=12" \
    CARGO_NET_OFFLINE=true cargo build --offline --release \
    --target thumbv6m-none-eabi \
    --features blowfang-host,fd6818b,lean,spilib,txdog-quiet
)
# Disable without affecting ordinary generated sources:
python3 "$ROOT/firmware/k6-aura/apply-inbox-headroom.py" "$COPY/src/app/keys.rs" 0
```

## Test evidence

The actual linked optimized ELF and binary passed the API27 and memory
link gate (one 976 B resident, all six callbacks, 356 B RAM0 margin,
5,244 B stack reservation), plus:

- Factory VFO LCD simulation: no marker when healthy, five marker
  pixels after a true C-owned low-battery event, without modifying SPI.
- **Six real native module scenarios** (HOST, KISS, API27, AFSK,
  serial-stress, AFSK-burst) passed with a sampled **2,628 B**
  main-stack margin, no faults and original mailbox ownership.
- Virtual V5 cable: Designer capability retained, API ceiling 27,
  successful 252-byte five-chunk KUL2 module install and exact readback.
  Sampled main stack margin: **2,956 B**.
- **199 related tests passed, 5 skipped**, covering shared messages,
  packet bus, notification hardening, themes and new reversible build
  switch tests.
- With the four boundaries removed and the LLVM flag disabled, the
  copied image rebuilds to **122,132 B**, the exact original size.
  A binary comparison finds only the eight bytes in the GNU build-ID
  note differ from the guarded baseline; the original generated
  `src/app/keys.rs` is **byte-identical** after opt-out.

These are **offline/emulator qualification results only**. We did not
flash hardware, key RF, acquire a serial port or modify the production
user library. The baseline had unrelated pre-existing dirty files,
which were left intact. Sotto and API28–31 were not modified.

## Explored and rejected options

The LLVM inliner thresholds were swept at 8, 12, 16, 18, 20, 22,
24, 26, 30, 35, 40, 45, 50, 55, 60, 70, 100, 250 and 500.
Above roughly 55, size worsens substantially; 12 was the best measured
value. A noinline split of just Settings, just Standby, a whole
settings-value formatter, or multiple settings helpers gave less
recovery. Adding a fifth noinline on settings `adjust` saved another
80 B but was not adopted: complexity and timing risk were not justified.

No aggressive `--icf=all` (function-pointer identity risk), no
unsafe linker flags, no feature removals, and no Designer SPI move
were made.

## What remains

**2,884 bytes free is a useful improvement, not a large budget.**
The next concrete task is a compact, properly authorized on-radio
inbox view and ACK/dismiss controls with host-owned notification
snapshots, serial/Catalog privacy gates and exact replay-resistant
generation checks. The native module security model and actual LED,
standby and SPI-persistence ownership still need analysis. No live
inbox has been shipped. The opt-in build should remain experimental
until these features and real hardware timing are qualified.

Structured measurements:
`docs/evidence/k6-inbox-headroom-with-designer-20261128.json`.
